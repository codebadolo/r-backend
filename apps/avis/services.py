from datetime import timedelta

from django.db.models import Avg, Count
from django.utils import timezone

from .models import AvisProduit, Moderation, NoteVendeur


def recalculer_produit(produit):
    agg = AvisProduit.objects.filter(produit=produit, statut=Moderation.PUBLIE).aggregate(m=Avg("note"), n=Count("pk"))
    type(produit).objects.filter(pk=produit.pk).update(note_moyenne=agg["m"], nb_avis=agg["n"])


def recalculer_vendeur(vendeur):
    """AVI règles : moyenne des notes des 12 derniers mois."""
    depuis = timezone.now() - timedelta(days=365)
    notes = list(NoteVendeur.objects.filter(vendeur=vendeur, statut=Moderation.PUBLIE, cree_le__gte=depuis))
    moyenne = round(sum(n.moyenne for n in notes) / len(notes), 2) if notes else None
    type(vendeur).objects.filter(pk=vendeur.pk).update(note_moyenne=moyenne, nb_notes=len(notes))
