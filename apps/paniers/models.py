"""Panier (PAN) : conservé sur l'appareil (jeton) pour un visiteur, dans le compte pour un acheteur connecté."""
import uuid

from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class Panier(ModeleHorodate):
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="panier")
    cle = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    ville = models.ForeignKey("core.Ville", null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"Panier {self.utilisateur or self.cle}"


class LignePanier(ModeleHorodate):
    panier = models.ForeignKey(Panier, on_delete=models.CASCADE, related_name="lignes")
    offre = models.ForeignKey("offres.Offre", on_delete=models.CASCADE, related_name="+")
    quantite = models.PositiveIntegerField(default=1)
    prix_ttc_vu = models.PositiveBigIntegerField(help_text="Prix vu lors du dernier affichage (PAN-07)")
    selectionnee = models.BooleanField(default=True)

    class Meta:
        unique_together = ("panier", "offre")
        ordering = ["cree_le"]
