from django.db import IntegrityError, transaction

from apps.core import montants, parametres
from apps.core.exceptions import RegleMetier
from apps.offres.models import Offre

from .models import LignePanier, Panier


def obtenir(request, creer=True):
    user = request.user if request.user.is_authenticated else None
    if user:
        panier = Panier.objects.filter(utilisateur=user).first()
        if panier is None and creer:
            # Deux requêtes simultanées du même compte : la seconde reprend le panier créé par la première
            try:
                with transaction.atomic():
                    panier = Panier.objects.create(utilisateur=user)
            except IntegrityError:
                panier = Panier.objects.get(utilisateur=user)
        return panier
    cle = request.headers.get("X-Panier") or request.query_params.get("panier")
    panier = Panier.objects.filter(cle=cle, utilisateur__isnull=True).first() if cle else None
    if panier is None and creer:
        panier = Panier.objects.create()
    return panier


def verifier_quantite(offre, quantite):
    if not offre.quantite_valide(quantite):
        raise RegleMetier(f"Quantité minimale {offre.quantite_min}, par multiple de {offre.multiple}.", "quantite_invalide")
    dispo = offre.stock_disponible()
    if quantite > dispo and not offre.vente_sur_commande:
        raise RegleMetier(f"Quantité maximale disponible : {dispo}.", "stock_insuffisant")


@transaction.atomic
def ajouter(panier, offre, quantite):
    if not Offre.objects.achetables().filter(pk=offre.pk).exists():
        raise RegleMetier("Cette offre n'est pas disponible à l'achat.", "offre_indisponible")
    ligne = panier.lignes.filter(offre=offre).first()
    total = (ligne.quantite if ligne else 0) + quantite
    verifier_quantite(offre, total)
    if ligne is None:
        if panier.lignes.count() >= parametres.get("panier_max_lignes"):
            raise RegleMetier("Votre panier a atteint le nombre maximal de lignes.", "panier_trop_grand")
        vendeurs = set(panier.lignes.values_list("offre__vendeur", flat=True)) | {offre.vendeur_id}
        if len(vendeurs) > parametres.get("panier_max_vendeurs"):
            raise RegleMetier("Votre panier a atteint le nombre maximal de vendeurs.", "panier_trop_grand")
        return LignePanier.objects.create(panier=panier, offre=offre, quantite=total, prix_ttc_vu=offre.prix_ttc)
    ligne.quantite = total
    ligne.save(update_fields=["quantite", "modifie_le"])
    return ligne


@transaction.atomic
def fusionner(panier_visiteur, panier_compte):
    """PAN-08 : fusion des deux paniers à la connexion."""
    for l in panier_visiteur.lignes.all():
        existante = panier_compte.lignes.filter(offre=l.offre).first()
        if existante:
            existante.quantite = max(existante.quantite, l.quantite)
            existante.save(update_fields=["quantite"])
        else:
            l.panier = panier_compte
            l.save(update_fields=["panier"])
    panier_visiteur.delete()


def contenu(panier, acheteur=None, entreprise=None):
    """PAN-01/02/05/07 : lignes groupées par vendeur, contrôles et récapitulatif."""
    from apps.commandes.creation import calculer_lignes
    from apps.livraisons.services import meilleure_option_livraison

    alertes, groupes = [], {}
    lignes_valides = []
    for l in panier.lignes.select_related("offre__vendeur", "offre__produit__categorie", "offre__produit__marque"):
        o = l.offre
        motif = None
        if not Offre.objects.achetables().filter(pk=o.pk).exists():
            if o.vendeur.en_conge:
                motif = f"Le vendeur {o.vendeur} est en congé" + (f" jusqu'au {o.vendeur.conge_fin:%d/%m/%Y}" if o.vendeur.conge_fin else "")
            else:
                motif = f"« {o.produit.titre} » n'est plus disponible"
        elif o.stock_disponible() < l.quantite and not o.vente_sur_commande:
            motif = f"« {o.produit.titre} » : il ne reste que {o.stock_disponible()} unité(s)"
        if motif:
            alertes.append(motif)
            groupes.setdefault(o.vendeur, {"lignes": [], "inactives": []})["inactives"].append({"id": l.id, "motif": motif})
            continue
        if o.prix_ttc != l.prix_ttc_vu:
            alertes.append(f"Le prix de « {o.produit.titre} » est passé de {montants.format_fcfa(l.prix_ttc_vu)} "
                           f"à {montants.format_fcfa(o.prix_ttc)}")
            l.prix_ttc_vu = o.prix_ttc
            l.save(update_fields=["prix_ttc_vu"])
        if l.selectionnee:
            lignes_valides.append((l, o))
        groupes.setdefault(o.vendeur, {"lignes": [], "inactives": []})
    calcul = calculer_lignes([(o, l.quantite) for l, o in lignes_valides], acheteur, entreprise) if lignes_valides else {}
    par_offre = {c["offre"].pk: c for ls in calcul.values() for c in ls}
    resultat, totaux = [], {"ht": 0, "tva": 0, "livraison": 0, "ttc": 0}
    for vendeur, g in groupes.items():
        lignes = []
        for l, o in lignes_valides:
            if o.vendeur_id != vendeur.pk:
                continue
            c = par_offre[o.pk]
            lignes.append({
                "id": l.id, "offre": o.id, "produit": o.produit.slug, "titre": o.produit.titre,
                "image": o.produit.image_principale.url if o.produit.image_principale else None,
                "reference_fabricant": o.produit.reference_fabricant, "etat": o.etat, "quantite": l.quantite,
                "prix_unitaire_ht": c["prix_unitaire_ht"], "prix_public_ht": c["prix_public_ht"],
                "prix_unitaire_ttc": montants.ttc(c["prix_unitaire_ht"], o.taux_tva),
                "total_ht": c["total_ht"], "total_ttc": c["total_ttc"],
                "promotion": c["promotion"].nom if c["promotion"] else None,
                "quantite_max": o.stock_disponible(), "quantite_min": o.quantite_min, "multiple": o.multiple,
            })
        sous_total = sum(x["total_ttc"] for x in lignes)
        option = meilleure_option_livraison(vendeur, panier.ville, sous_total) if (panier.ville and lignes) else None
        frais = option["cout_ttc"] if option else 0
        resultat.append({
            "vendeur": {"id": vendeur.id, "nom": vendeur.nom_commercial, "slug": vendeur.slug, "note": vendeur.note_moyenne},
            "lignes": lignes, "lignes_inactives": g["inactives"], "sous_total_ttc": sous_total,
            "frais_livraison_estimes": frais, "delai_estime": option["date_min"] if option else None,
            "minimum_commande": vendeur.minimum_commande,
            "reste_pour_minimum": max(0, vendeur.minimum_commande - sous_total),
        })
        totaux["ht"] += sum(x["total_ht"] for x in lignes)
        totaux["ttc"] += sous_total + frais
        totaux["livraison"] += frais
    totaux["tva"] = totaux["ttc"] - totaux["ht"] - totaux["livraison"]
    return {"cle": str(panier.cle), "ville": panier.ville_id, "groupes": resultat, "alertes": alertes, "totaux": totaux,
            "nb_articles": sum(l.quantite for l, _ in lignes_valides),
            "mention": "Paiement en une seule fois pour tous les vendeurs"}
