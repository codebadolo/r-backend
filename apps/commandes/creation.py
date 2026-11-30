"""
Création d'une commande (tunnel CDE).

- Contrôle final (CDE-12) : stock, prix, code promo et activité des vendeurs ; en cas d'écart, rien n'est prélevé.
- Paiement en une seule fois, puis découpage en une sous-commande par vendeur (CDE règles).
- Stock réservé pendant le délai de paiement (30 min Mobile Money, 72 h virement — paramétrables).
- Paiement à la livraison seulement si tous les vendeurs l'acceptent, sous le plafond (CDE règles).
"""
from collections import OrderedDict
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core import montants, parametres
from apps.core.exceptions import RegleMetier
from apps.core.models import DocumentLegal
from apps.core.numerotation import prochain
from apps.notifications.services import notifier

from .cycle import transitionner
from .models import Commande, LigneCommande, SousCommande, StatutSC


def _numero_commande():
    return f"RS{timezone.localdate():%y%m}-{prochain('commande'):06d}"


def documents_cgv_en_vigueur():
    docs = []
    for t in (DocumentLegal.Type.CGV, DocumentLegal.Type.CONFIDENTIALITE):
        d = DocumentLegal.objects.filter(type=t, en_vigueur_le__lte=timezone.now()).order_by("-en_vigueur_le").first()
        if d:
            docs.append({"type": d.type, "version": d.version, "id": d.id})
    return docs


def type_client(acheteur, entreprise):
    return "entreprise" if entreprise else "particulier"


def calculer_lignes(lignes, acheteur, entreprise=None, prix_negocies=None):
    """
    Calcule les prix de chaque ligne (prix dégressif, puis promotion la plus forte, ou prix négocié d'un devis).
    `lignes` : liste de (offre, quantite). Renvoie {vendeur: [dict ligne]} ordonné.
    """
    from apps.finances.services import taux_commission
    from apps.promotions.services import meilleure_promotion, part_operateur

    prix_negocies = prix_negocies or {}
    groupes = OrderedDict()
    tc = type_client(acheteur, entreprise)
    for offre, quantite in lignes:
        prix_public = offre.prix_ht
        promo, remise = None, 0
        if offre.pk in prix_negocies:
            prix = prix_negocies[offre.pk]
        else:
            prix = offre.prix_unitaire_ht(quantite)
            promo, remise = meilleure_promotion(offre, prix, quantite, tc)
            prix -= remise
        total_ht = prix * quantite
        total_ttc = montants.ttc(total_ht, offre.taux_tva)
        remise_ttc = montants.ttc(remise * quantite, offre.taux_tva)
        taux = taux_commission(offre.vendeur, offre.produit.categorie)
        groupes.setdefault(offre.vendeur, []).append({
            "offre": offre, "quantite": quantite, "prix_public_ht": prix_public, "prix_unitaire_ht": prix,
            "total_ht": total_ht, "total_tva": total_ttc - total_ht, "total_ttc": total_ttc, "promotion": promo,
            "remise_operateur_ttc": part_operateur(promo, remise_ttc), "commission_taux": taux,
            "commission_montant": montants.pourcentage(total_ttc, taux),
        })
    return groupes


def controler(lignes, groupes):
    """CDE-12 / PAN-07 : vérification juste avant paiement."""
    if not lignes:
        raise RegleMetier("Votre panier est vide.", "panier_vide")
    if len(lignes) > parametres.get("panier_max_lignes"):
        raise RegleMetier("Trop de lignes dans le panier.", "panier_trop_grand")
    if len(groupes) > parametres.get("panier_max_vendeurs"):
        raise RegleMetier("Trop de vendeurs dans le panier.", "panier_trop_grand")
    for offre, quantite in lignes:
        offre.refresh_from_db()
        if offre.statut not in ("active", "rupture") or offre.produit.statut != "publiee":
            raise RegleMetier(f"« {offre.produit.titre} » n'est plus disponible.", "offre_indisponible")
        if not offre.vendeur.peut_vendre:
            raise RegleMetier(f"Le vendeur {offre.vendeur} ne prend pas de commande actuellement.", "vendeur_indisponible")
        if not offre.quantite_valide(quantite):
            raise RegleMetier(
                f"« {offre.produit.titre} » : quantité minimale {offre.quantite_min}, par multiple de {offre.multiple}.",
                "quantite_invalide")
        dispo = offre.stock_disponible()
        if quantite > dispo and not offre.vente_sur_commande:
            raise RegleMetier(f"« {offre.produit.titre} » : il ne reste que {dispo} unité(s).", "stock_insuffisant")


@transaction.atomic
def creer_commande(acheteur, lignes, adresse_livraison, moyen_paiement, adresse_facturation=None, modes=None,
                   reference_client="", accepte_cgv=False, code_promo="", entreprise=None, prix_negocies=None,
                   devis=None, point_relais=None):
    from apps.livraisons.models import ModeLivraison
    from apps.livraisons.services import options_livraison
    from apps.offres.services import reserver
    from apps.promotions.models import TypeRemise, UtilisationCode
    from apps.promotions.services import valider_code

    if not accepte_cgv:
        raise RegleMetier("Vous devez accepter les conditions générales de vente.", "cgv")
    modes = {int(k): int(v) for k, v in (modes or {}).items()}
    groupes = calculer_lignes(lignes, acheteur, entreprise, prix_negocies)
    controler(lignes, groupes)

    # Code promo (un seul par commande)
    code, remise_code, repartition = None, 0, {}
    if code_promo:
        avec_promo = any(l["promotion"] for ls in groupes.values() for l in ls)
        code, remise_code, repartition = valider_code(
            code_promo, acheteur, {v: [(l["total_ttc"], l["offre"].produit) for l in ls] for v, ls in groupes.items()},
            avec_promo)

    ville = adresse_livraison.ville
    cde = Commande(
        numero=_numero_commande(), acheteur=acheteur, entreprise=entreprise,
        adresse_livraison=adresse_livraison.instantane(),
        adresse_facturation=_facturation(adresse_facturation or adresse_livraison, entreprise),
        reference_client=reference_client, moyen_paiement=moyen_paiement, code_promo=code,
        cgv_documents=documents_cgv_en_vigueur(), cgv_acceptees_le=timezone.now(), devis=devis,
    )
    cde.save()

    a_la_livraison = moyen_paiement == Commande.MoyenPaiement.LIVRAISON
    total = {"ht": 0, "tva": 0, "livraison": 0, "remise": 0, "ttc": 0}
    sous_commandes = []
    for i, (vendeur, ls) in enumerate(groupes.items(), start=1):
        articles_ttc = sum(l["total_ttc"] for l in ls)
        if vendeur.minimum_commande and articles_ttc < vendeur.minimum_commande:
            raise RegleMetier(f"Minimum de commande chez {vendeur} : {montants.format_fcfa(vendeur.minimum_commande)}.",
                              "minimum_vendeur")
        poids = sum(float(l["offre"].poids_kg or l["offre"].produit.poids_kg or 0) * l["quantite"] for l in ls)
        delai_exp = max(l["offre"].delai_expedition_jours for l in ls)
        options = options_livraison(vendeur, ville, articles_ttc, poids, adresse_livraison.quartier, delai_exp)
        if not options:
            raise RegleMetier(f"{vendeur} ne livre pas à cette adresse : choisissez le retrait, une autre offre ou "
                              f"retirez ses articles.", "livraison_impossible")
        choix = next((o for o in options if o["mode_id"] == modes.get(vendeur.pk)), None) if modes.get(vendeur.pk) else None
        if modes.get(vendeur.pk) and choix is None:
            raise RegleMetier(f"Mode de livraison indisponible pour {vendeur}.", "mode_livraison")
        choix = choix or options[0]  # le moins cher est présélectionné (CDE-07)
        frais = 0 if (code and code.type_remise == TypeRemise.LIVRAISON and vendeur.pk in repartition) else choix["cout_ttc"]
        remise = repartition.get(vendeur.pk, 0)
        sc = SousCommande.objects.create(
            commande=cde, vendeur=vendeur, numero=f"{cde.numero}-{i}",
            mode_livraison=ModeLivraison.objects.filter(pk=choix["mode_id"]).first(),
            mode_livraison_type=choix["type"], mode_livraison_nom=choix["nom"],
            point_relais=point_relais if choix["type"] == "point_relais" else None,
            frais_livraison_ttc=frais, date_livraison_min=choix["date_min"], date_livraison_max=choix["date_max"],
            total_articles_ht=sum(l["total_ht"] for l in ls), total_articles_tva=sum(l["total_tva"] for l in ls),
            total_articles_ttc=articles_ttc, remise_ttc=remise,
            remise_operateur_ttc=sum(l["remise_operateur_ttc"] for l in ls) + (remise if code and code.financeur == "operateur" else 0),
            total_ttc=articles_ttc + frais - remise,
            commission_montant=sum(l["commission_montant"] for l in ls) + parametres.get("frais_fixe_sous_commande"),
            commission_taux=ls[0]["commission_taux"],
            paiement_a_la_livraison=a_la_livraison,
        )
        for l in ls:
            offre = l["offre"]
            allocation = reserver(offre, l["quantite"], sc.numero, acheteur)
            LigneCommande.objects.create(
                sous_commande=sc, offre=offre, produit=offre.produit, titre=offre.produit.titre,
                reference_fabricant=offre.produit.reference_fabricant, reference_vendeur=offre.reference_vendeur,
                etat=offre.etat, quantite=l["quantite"], prix_public_ht=l["prix_public_ht"],
                prix_unitaire_ht=l["prix_unitaire_ht"], taux_tva=offre.taux_tva, total_ht=l["total_ht"],
                total_tva=l["total_tva"], total_ttc=l["total_ttc"], commission_taux=l["commission_taux"],
                commission_montant=l["commission_montant"], promotion=l["promotion"],
                remise_operateur_ttc=l["remise_operateur_ttc"], allocation=allocation,
            )
        HistoriqueStatut_creation(sc, acheteur)
        sous_commandes.append(sc)
        total["ht"] += sc.total_articles_ht
        total["tva"] += sc.total_articles_tva
        total["livraison"] += frais
        total["remise"] += remise
        total["ttc"] += sc.total_ttc

    minimum = parametres.get("commande_minimum_global")
    if minimum and total["ttc"] < minimum:
        raise RegleMetier(f"Montant minimum de commande : {montants.format_fcfa(minimum)}.", "minimum_global")

    if a_la_livraison:
        _controler_paiement_livraison(acheteur, groupes, total["ttc"])

    cde.total_ht, cde.total_tva, cde.total_livraison = total["ht"], total["tva"], total["livraison"]
    cde.total_remise, cde.total_ttc = total["remise"], total["ttc"]
    if moyen_paiement == Commande.MoyenPaiement.VIREMENT:
        cde.expire_le = timezone.now() + timedelta(hours=parametres.get("delai_paiement_virement_heures"))
    elif not a_la_livraison:
        cde.expire_le = timezone.now() + timedelta(minutes=parametres.get("delai_paiement_mobile_money_minutes"))
    # CPT-16 : circuit d'approbation au-delà du seuil de l'entreprise
    if entreprise and entreprise.seuil_approbation and cde.total_ttc > entreprise.seuil_approbation:
        cde.approbation = Commande.Approbation.EN_ATTENTE
    cde.save()

    if code:
        UtilisationCode.objects.create(code=code, utilisateur=acheteur, commande=cde, remise=remise_code)

    if a_la_livraison and cde.approbation != Commande.Approbation.EN_ATTENTE:
        cde.statut_paiement = Commande.StatutPaiement.A_LA_LIVRAISON
        cde.save(update_fields=["statut_paiement"])
        for sc in sous_commandes:
            transitionner(sc, StatutSC.PAYEE, acheteur, "Paiement à la livraison accepté")
    else:
        transaction.on_commit(lambda: notifier("commande.en_attente_paiement", [acheteur],
                                               {"numero": cde.numero, "lien": f"/commandes/{cde.numero}/payer"},
                                               reference=cde.numero))
    if cde.approbation == Commande.Approbation.EN_ATTENTE:
        approbateurs = [m.utilisateur for m in entreprise.membres.filter(role="approbateur", actif=True)]
        transaction.on_commit(lambda: notifier("commande.a_approuver", approbateurs, {"numero": cde.numero}))
    return cde


def HistoriqueStatut_creation(sc, auteur):
    from .models import HistoriqueStatut

    HistoriqueStatut.objects.create(sous_commande=sc, de="", vers=sc.statut, auteur=auteur, motif="Création")


def _facturation(adresse, entreprise):
    data = adresse.instantane()
    if entreprise:
        data.update({
            "raison_sociale": entreprise.raison_sociale, "ifu": entreprise.ifu, "rccm": entreprise.rccm,
            "regime_fiscal": str(entreprise.regime_fiscal or ""), "adresse_siege": entreprise.adresse_siege,
        })
    return data


def _controler_paiement_livraison(acheteur, groupes, total_ttc):
    if not all(v.accepte_paiement_livraison and all(l["offre"].paiement_livraison for l in ls) for v, ls in groupes.items()):
        raise RegleMetier("Le paiement à la livraison n'est pas accepté par tous les vendeurs du panier.", "cod_refuse")
    if total_ttc > parametres.get("plafond_paiement_livraison"):
        raise RegleMetier("Montant supérieur au plafond du paiement à la livraison.", "cod_plafond")
    recent = timezone.now() - timedelta(days=90)
    from apps.livraisons.models import TentativeLivraison

    if TentativeLivraison.objects.filter(sous_commande__commande__acheteur=acheteur, motif="refus", date__gte=recent).exists():
        raise RegleMetier("Paiement à la livraison indisponible suite à un refus de colis récent.", "cod_refus_recent")
