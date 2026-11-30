"""
Règles métier des offres et des stocks.

- Stock (6.1) : réservé à la création d'une commande en attente de paiement, décrémenté à l'acceptation,
  libéré à l'annulation / expiration / refus. Deux acheteurs ne peuvent jamais payer la dernière unité.
- Meilleure offre (FIC règles, ADM-PAR « Meilleure offre »).
- Prix le plus bas des 30 derniers jours, prix anormal (VOF règles).
"""
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.db import transaction
from django.db.models import F, Min
from django.utils import timezone

from apps.core import montants, parametres
from apps.core.cache_catalogue import invalide_catalogue
from apps.core.exceptions import RegleMetier

from .models import HistoriquePrix, MouvementStock, Offre, Stock


# ----------------------------------------------------------------------------- Stocks
def _stocks_ordonnes(offre, entrepot_prefere=None):
    qs = Stock.objects.select_for_update().filter(offre=offre, entrepot__actif=True).select_related("entrepot")
    stocks = list(qs.order_by("-entrepot__par_defaut", "entrepot_id"))
    if entrepot_prefere:
        stocks.sort(key=lambda s: s.entrepot_id != entrepot_prefere)
    return stocks


@invalide_catalogue
@transaction.atomic
def reserver(offre, quantite, reference="", auteur=None, entrepot_prefere=None):
    """Réserve `quantite` sur les entrepôts ; renvoie l'allocation {stock_id: qte}. Lève si stock insuffisant."""
    stocks = _stocks_ordonnes(offre, entrepot_prefere)
    dispo = sum(s.disponible for s in stocks)
    if dispo < quantite:
        if offre.vente_sur_commande:
            return {}
        raise RegleMetier(
            f"Stock insuffisant pour « {offre.produit.titre} » chez {offre.vendeur} (disponible : {dispo}).",
            "stock_insuffisant")
    allocation, reste = {}, quantite
    for s in stocks:
        if reste == 0:
            break
        q = min(reste, s.disponible)
        if q <= 0:
            continue
        Stock.objects.filter(pk=s.pk).update(quantite_reservee=F("quantite_reservee") + q)
        MouvementStock.objects.create(stock=s, type=MouvementStock.Type.RESERVATION, quantite=q, reference=reference, auteur=auteur)
        allocation[str(s.pk)] = q
        reste -= q
    maj_statut_disponibilite(offre)
    return allocation


@invalide_catalogue
@transaction.atomic
def liberer(allocation, reference="", auteur=None, motif=""):
    for stock_id, q in (allocation or {}).items():
        s = Stock.objects.select_for_update().get(pk=stock_id)
        q = min(q, s.quantite_reservee)
        Stock.objects.filter(pk=s.pk).update(quantite_reservee=F("quantite_reservee") - q)
        MouvementStock.objects.create(stock=s, type=MouvementStock.Type.LIBERATION, quantite=-q, reference=reference,
                                      motif=motif, auteur=auteur)
        maj_statut_disponibilite(s.offre)


@invalide_catalogue
@transaction.atomic
def decrementer(allocation, reference="", auteur=None):
    """Acceptation par le vendeur : la réservation devient une sortie de stock."""
    for stock_id, q in (allocation or {}).items():
        s = Stock.objects.select_for_update().get(pk=stock_id)
        Stock.objects.filter(pk=s.pk).update(
            quantite_physique=F("quantite_physique") - q, quantite_reservee=F("quantite_reservee") - q)
        MouvementStock.objects.create(stock=s, type=MouvementStock.Type.VENTE, quantite=-q, reference=reference, auteur=auteur)
        s.refresh_from_db()
        verifier_stock_bas(s)


@invalide_catalogue
@transaction.atomic
def remettre_en_stock(allocation, reference="", auteur=None, motif="Annulation"):
    for stock_id, q in (allocation or {}).items():
        s = Stock.objects.select_for_update().get(pk=stock_id)
        Stock.objects.filter(pk=s.pk).update(quantite_physique=F("quantite_physique") + q)
        MouvementStock.objects.create(stock=s, type=MouvementStock.Type.RETOUR, quantite=q, reference=reference,
                                      motif=motif, auteur=auteur)
        maj_statut_disponibilite(s.offre)


@invalide_catalogue
@transaction.atomic
def mouvement_manuel(stock, type_mvt, quantite, auteur, motif=""):
    """VST-03 : entrée, perte, casse, correction d'inventaire (quantité signée pour la correction)."""
    stock = Stock.objects.select_for_update().get(pk=stock.pk)
    if type_mvt == MouvementStock.Type.ENTREE:
        delta = abs(quantite)
    elif type_mvt in (MouvementStock.Type.PERTE, MouvementStock.Type.CASSE):
        delta = -abs(quantite)
    elif type_mvt == MouvementStock.Type.CORRECTION:
        delta = quantite
    else:
        raise RegleMetier("Type de mouvement non autorisé ici.")
    if stock.quantite_physique + delta < stock.quantite_reservee:
        raise RegleMetier("La quantité physique ne peut pas devenir inférieure aux quantités réservées.")
    Stock.objects.filter(pk=stock.pk).update(quantite_physique=F("quantite_physique") + delta)
    MouvementStock.objects.create(stock=stock, type=type_mvt, quantite=delta, motif=motif, auteur=auteur)
    maj_statut_disponibilite(stock.offre)
    stock.refresh_from_db()
    verifier_stock_bas(stock)
    return stock


@invalide_catalogue
@transaction.atomic
def transferer(stock_source, entrepot_cible, quantite, auteur, motif=""):
    src = Stock.objects.select_for_update().get(pk=stock_source.pk)
    if entrepot_cible.vendeur_id != src.entrepot.vendeur_id:
        raise RegleMetier("Transfert possible uniquement entre vos entrepôts.")
    if src.disponible < quantite:
        raise RegleMetier("Quantité disponible insuffisante pour ce transfert.")
    dst, _ = Stock.objects.select_for_update().get_or_create(offre=src.offre, entrepot=entrepot_cible)
    Stock.objects.filter(pk=src.pk).update(quantite_physique=F("quantite_physique") - quantite)
    Stock.objects.filter(pk=dst.pk).update(quantite_physique=F("quantite_physique") + quantite)
    MouvementStock.objects.create(stock=src, type=MouvementStock.Type.TRANSFERT_SORTIE, quantite=-quantite, motif=motif, auteur=auteur)
    MouvementStock.objects.create(stock=dst, type=MouvementStock.Type.TRANSFERT_ENTREE, quantite=quantite, motif=motif, auteur=auteur)


@invalide_catalogue
def maj_statut_disponibilite(offre):
    """VST-05 : à zéro de disponible, l'offre passe en « Rupture » (sauf vente sur commande)."""
    offre.refresh_from_db(fields=["statut", "vente_sur_commande"])
    dispo = offre.stock_disponible()
    if offre.statut == Offre.Statut.ACTIVE and dispo == 0 and not offre.vente_sur_commande:
        Offre.objects.filter(pk=offre.pk).update(statut=Offre.Statut.RUPTURE)
    elif offre.statut == Offre.Statut.RUPTURE and dispo > 0:
        Offre.objects.filter(pk=offre.pk).update(statut=Offre.Statut.ACTIVE)
        transaction.on_commit(lambda: alerter_retour_stock(offre.produit_id))


def verifier_stock_bas(stock):
    if stock.seuil_alerte and stock.disponible < stock.seuil_alerte:
        from apps.notifications.services import notifier

        vendeur = stock.offre.vendeur
        notifier("vendeur.stock_bas", vendeur.membres_actifs("gerant", "catalogue"),
                 {"produit": stock.offre.produit.titre, "disponible": stock.disponible})


def alerter_retour_stock(produit_id):
    from apps.catalogue.models import AlerteProduit
    from apps.notifications.services import notifier

    alertes = AlerteProduit.objects.filter(produit_id=produit_id, type="retour_stock", active=True).select_related(
        "utilisateur", "produit")
    for a in alertes:
        notifier("alerte.stock_ou_prix", [a.utilisateur], {"produit": a.produit.titre, "texte": "de nouveau disponible"})
    alertes.update(active=False)


# ----------------------------------------------------------------------------- Prix
def enregistrer_prix(offre):
    dernier = offre.historique_prix.first()
    if dernier is None or dernier.prix_ht != offre.prix_ht:
        HistoriquePrix.objects.create(offre=offre, prix_ht=offre.prix_ht, prix_ttc=offre.prix_ttc)


def prix_plus_bas_30j(offre):
    depuis = timezone.now() - timedelta(days=30)
    agg = offre.historique_prix.filter(date__gte=depuis).aggregate(m=Min("prix_ttc"))
    return agg["m"] if agg["m"] is not None else offre.prix_ttc


def prix_anormal(offre):
    """VOF règles : écart > X % avec la médiane des autres offres ou avec l'historique de la fiche."""
    seuil = Decimal(parametres.get("prix_anormal_ecart_pct")) / 100
    autres = list(Offre.objects.filter(produit=offre.produit, statut__in=["active", "rupture"])
                  .exclude(pk=offre.pk).values_list("prix_ht", flat=True))
    if not autres:
        autres = list(HistoriquePrix.objects.filter(offre__produit=offre.produit).exclude(offre=offre)
                      .values_list("prix_ht", flat=True)[:50])
    if not autres:
        return False
    med = Decimal(median(autres))
    return abs(Decimal(offre.prix_ht) - med) > med * seuil


# ----------------------------------------------------------------------------- Meilleure offre
def tranche_disponibilite(dispo):
    """FIC règles : au-dessus de 20 → « 20+ » ; en dessous de 5 → nombre exact."""
    if dispo <= 0:
        return "0"
    if dispo < 5:
        return str(dispo)
    if dispo <= 20:
        return "5-20"
    return "20+"


def evaluer_offres(produit, ville=None, etat=None, vendeur=None, en_stock=False, paiement_livraison=None, quantite=1):
    """Renvoie les offres achetables avec prix livré, triées selon les règles de la meilleure offre."""
    from apps.livraisons.services import meilleure_option_livraison

    qs = Offre.objects.achetables().filter(produit=produit).select_related("vendeur").avec_disponible()
    if etat:
        qs = qs.filter(etat=etat)
    if vendeur:
        qs = qs.filter(vendeur=vendeur)
    if paiement_livraison is not None:
        qs = qs.filter(paiement_livraison=paiement_livraison)
    resultats = []
    for o in qs:
        dispo = o.dispo or 0
        if dispo <= 0 and not o.vente_sur_commande:
            continue
        if en_stock and dispo <= 0:
            continue
        prix_ttc = montants.ttc(o.prix_unitaire_ht(quantite), o.taux_tva)
        livraison = meilleure_option_livraison(o.vendeur, ville, prix_ttc * quantite, quantite) if ville else None
        frais = livraison["cout_ttc"] if livraison else 0
        if ville and livraison is None:
            continue  # le vendeur ne livre pas dans cette ville
        delai = o.delai_expedition_jours if dispo > 0 else (o.delai_sur_commande_jours or o.delai_expedition_jours)
        resultats.append({
            "offre": o, "disponible": dispo, "prix_ttc": prix_ttc, "frais_livraison": frais,
            "prix_livre": prix_ttc * quantite + frais, "delai": delai + (livraison["delai_jours"] if livraison else 0),
            "note": o.vendeur.note_moyenne or Decimal(0),
        })
    resultats.sort(key=lambda r: r["prix_livre"])
    return resultats


def meilleure_offre(produit, ville=None, **filtres):
    resultats = evaluer_offres(produit, ville, **filtres)
    if not resultats:
        return None
    note_min = Decimal(str(parametres.get("meilleure_offre_note_minimum")))
    nb_min = parametres.get("note_vendeur_minimum_avis")
    eligibles = [
        r for r in resultats
        if not (r["offre"].vendeur.nb_notes >= nb_min and r["note"] < note_min) and r["offre"].vendeur.statut != "restreint"
    ] or resultats
    meilleur_prix = eligibles[0]["prix_livre"]
    ecart = Decimal(parametres.get("meilleure_offre_ecart_prix_pct")) / 100
    proches = [r for r in eligibles if r["prix_livre"] <= meilleur_prix * (1 + ecart)]
    proches.sort(key=lambda r: (r["delai"], -r["note"], r["prix_livre"]))
    return proches[0]
