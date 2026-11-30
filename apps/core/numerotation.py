from django.db import transaction

from .models import Sequence


def prochain(cle: str) -> int:
    """Compteur continu et sans trou, sûr en concurrence (verrou de ligne)."""
    with transaction.atomic():
        seq, _ = Sequence.objects.select_for_update().get_or_create(cle=cle)
        seq.valeur += 1
        seq.save(update_fields=["valeur"])
        return seq.valeur
