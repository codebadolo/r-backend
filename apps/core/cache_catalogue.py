"""
Cache du catalogue exporté pour la boutique (apps.boutique). Ici, dans le socle, pour que les services qui
modifient prix, stock ou disponibilité puissent l'invalider sans dépendre de l'app boutique.
"""
import functools

from django.core.cache import cache
from django.db import transaction

CLE_CATALOGUE = "boutique:catalogue"


def invalider():
    # Après validation de la transaction : un lecteur ne doit pas remettre en cache un état non encore validé
    transaction.on_commit(lambda: cache.delete(CLE_CATALOGUE))


def invalide_catalogue(fonction):
    """Décorateur : la fonction modifie le stock ou la disponibilité (souvent par .update(), sans signal)."""
    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs):
        resultat = fonction(*args, **kwargs)
        invalider()
        return resultat
    return enveloppe
