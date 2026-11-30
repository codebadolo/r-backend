"""
Règles de cumul (ADM-MKT) :
- prix dégressifs du vendeur appliqués AVANT les promotions ;
- promotions produit non cumulables : seule la plus forte s'applique ;
- un seul code par commande, cumulable avec une promotion seulement si le code l'autorise.
"""
from django.db.models import Q
from django.utils import timezone

from apps.core import montants
from apps.core.exceptions import RegleMetier

from .models import CodePromo, Financeur, Promotion, TypeClient, TypeRemise


def _remise(promo_type, valeur, prix_ht):
    if promo_type == TypeRemise.POURCENTAGE:
        return montants.pourcentage(prix_ht, valeur)
    return min(int(valeur), prix_ht)


def promotions_actives(offre, quantite=1, type_client=TypeClient.PARTICULIER):
    now = timezone.now()
    p = offre.produit
    qs = Promotion.objects.filter(active=True, validee_operateur=True, debut__lte=now, fin__gte=now, quantite_min__lte=quantite)
    qs = qs.filter(Q(type_client=TypeClient.TOUS) | Q(type_client=type_client))
    qs = qs.filter(Q(vendeur__isnull=True) | Q(vendeur=offre.vendeur))
    cible = (Q(offres=offre) | Q(produits=p) | Q(categories__in=[p.categorie_id] + [c.pk for c in p.categorie.ancetres()])
             | Q(marques=p.marque_id))
    qs = qs.filter(cible).filter(Q(vendeurs_cibles__isnull=True) | Q(vendeurs_cibles=offre.vendeur)).distinct()
    return [pr for pr in qs if pr.stock_promo is None or pr.vendu_promo + quantite <= pr.stock_promo]


def meilleure_promotion(offre, prix_ht, quantite=1, type_client=TypeClient.PARTICULIER):
    """Renvoie (promotion, remise_unitaire_ht) — la plus forte."""
    meilleure, remise_max = None, 0
    for pr in promotions_actives(offre, quantite, type_client):
        r = _remise(pr.type_remise, pr.valeur, prix_ht)
        if r > remise_max:
            meilleure, remise_max = pr, r
    return meilleure, remise_max


def part_operateur(promotion, remise_ttc):
    if promotion is None:
        return 0
    if promotion.financeur == Financeur.OPERATEUR:
        return remise_ttc
    if promotion.financeur == Financeur.PARTAGE:
        return montants.pourcentage(remise_ttc, promotion.part_operateur_pct)
    return 0


def valider_code(code_saisi, utilisateur, groupes, avec_promo_produit):
    """
    PAN-06 : message clair si le code est invalide, expiré, non cumulable ou ne concerne aucun produit.
    `groupes` : {vendeur: [(ligne_ttc, produit)]}. Renvoie (code, remise_ttc, {vendeur_id: remise}).
    """
    now = timezone.now()
    code = CodePromo.objects.filter(code__iexact=code_saisi.strip()).first()
    if code is None or not code.active:
        raise RegleMetier("Ce code promo n'existe pas.", "code_invalide")
    if not (code.debut <= now <= code.fin):
        raise RegleMetier("Ce code promo a expiré ou n'est pas encore valable.", "code_expire")
    if avec_promo_produit and not code.cumulable:
        raise RegleMetier("Ce code n'est pas cumulable avec les promotions en cours.", "code_non_cumulable")
    if code.utilisations_max is not None and code.utilisations.count() >= code.utilisations_max:
        raise RegleMetier("Ce code a atteint son nombre maximal d'utilisations.", "code_epuise")
    if code.utilisations.filter(utilisateur=utilisateur).count() >= code.utilisations_par_client:
        raise RegleMetier("Vous avez déjà utilisé ce code.", "code_deja_utilise")
    if code.premier_achat and utilisateur.commandes.filter(statut_paiement="payee").exists():
        raise RegleMetier("Ce code est réservé au premier achat.", "code_premier_achat")
    cats = set(code.categories.values_list("pk", flat=True))
    eligibles = {}
    for vendeur, lignes in groupes.items():
        if code.vendeur_id and vendeur.pk != code.vendeur_id:
            continue
        total = 0
        for ttc, produit in lignes:
            chaine = {produit.categorie_id} | {c.pk for c in produit.categorie.ancetres()}
            if not cats or cats & chaine:
                total += ttc
        if total:
            eligibles[vendeur.pk] = total
    base = sum(eligibles.values())
    if not base:
        raise RegleMetier("Ce code ne concerne aucun produit de votre panier.", "code_hors_perimetre")
    if base < code.montant_minimum:
        raise RegleMetier(f"Montant minimum pour ce code : {montants.format_fcfa(code.montant_minimum)}.", "code_minimum")
    if code.type_remise == TypeRemise.LIVRAISON:
        return code, 0, {v: 0 for v in eligibles}  # la livraison offerte est appliquée par le tunnel
    remise = montants.pourcentage(base, code.valeur) if code.type_remise == TypeRemise.POURCENTAGE else min(int(code.valeur), base)
    repartition, reste = {}, remise
    items = list(eligibles.items())
    for i, (vid, t) in enumerate(items):
        part = reste if i == len(items) - 1 else montants.arrondir(remise * t / base)
        repartition[vid] = part
        reste -= part
    return code, remise, repartition
