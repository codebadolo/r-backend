"""Accès aux paramètres ADM-PAR avec valeurs par défaut (« ex. » du cahier des charges)."""
from django.core.cache import cache

# Valeurs proposées dans le CDC v0.3 ; modifiables en base (core.Parametre) par l'opérateur.
DEFAUTS = {
    # Fiscalité
    "tva_taux_normal": 18,
    # Délais (heures / jours)
    "delai_paiement_mobile_money_minutes": 30,
    "delai_paiement_virement_heures": 72,
    "delai_acceptation_vendeur_heures": 24,
    "delai_reclamation_jours": 7,
    "delai_reponse_reclamation_heures": 48,
    "delai_non_reception_jours": 3,
    "delai_reponse_devis_heures": 24,
    "validite_devis_jours": 15,
    "delai_confirmation_auto_livraison_jours": 3,
    "masquage_donnees_acheteur_jours": 30,
    # Finances
    "reversement_seuil_minimum": 5000,
    "double_validation_seuil": 1_000_000,
    # Facturation (question ouverte n°10) : "expedition" ou "livraison"
    "facturation_moment": "livraison",
    "frais_fixe_sous_commande": 0,
    # Commandes
    "commande_minimum_global": 0,
    "plafond_paiement_livraison": 300_000,
    "panier_max_lignes": 50,
    "panier_max_vendeurs": 20,
    "livraison_max_tentatives": 3,
    # Qualité / meilleure offre
    "meilleure_offre_ecart_prix_pct": 2,
    "meilleure_offre_note_minimum": 3.0,
    "note_vendeur_minimum_avis": 5,
    "prix_anormal_ecart_pct": 50,
    # Données personnelles (ADM-USR-07) : délai de réponse à vérifier avec le conseil juridique (loi n° 001-2021/AN)
    "rgpd_delai_reponse_jours": 30,
    # Sécurité
    "connexion_max_echecs": 5,
    "connexion_blocage_minutes": 15,
    "otp_validite_minutes": 15,
}

_CACHE_PREFIX = "param:"


def get(cle, defaut=None):
    from .models import Parametre

    cache_key = _CACHE_PREFIX + cle
    valeur = cache.get(cache_key)
    if valeur is None:
        obj = Parametre.objects.filter(cle=cle).only("valeur").first()
        valeur = obj.valeur if obj else DEFAUTS.get(cle, defaut)
        cache.set(cache_key, valeur, 60)
    return valeur


def invalider(cle):
    cache.delete(_CACHE_PREFIX + cle)
