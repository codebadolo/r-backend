"""MSG : messagerie entre un acheteur et un vendeur, à propos d'un produit ou d'une commande."""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class Conversation(ModeleHorodate):
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.CASCADE, related_name="conversations")
    sujet = models.CharField(max_length=200)
    produit = models.ForeignKey("catalogue.Produit", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sous_commande = models.ForeignKey("commandes.SousCommande", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dernier_message_le = models.DateTimeField(null=True, blank=True, db_index=True)
    non_lus_acheteur = models.PositiveIntegerField(default=0)
    non_lus_vendeur = models.PositiveIntegerField(default=0)
    fermee = models.BooleanField(default=False, help_text="Fermée par l'opérateur (abus)")

    class Meta:
        ordering = ["-dernier_message_le", "-cree_le"]

    def __str__(self):
        return f"{self.acheteur} ↔ {self.vendeur} : {self.sujet}"


class Message(models.Model):
    class Role(models.TextChoices):
        ACHETEUR = "acheteur", "Acheteur"
        VENDEUR = "vendeur", "Vendeur"
        ROHSTORE = "rohstore", "RohStore"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=20, choices=Role.choices)
    texte = models.TextField()
    coordonnees_masquees = models.BooleanField(default=False, help_text="Téléphone, e-mail ou lien externe retirés")
    date = models.DateTimeField(auto_now_add=True, db_index=True)
    signale = models.BooleanField(default=False)
    motif_signalement = models.CharField(max_length=255, blank=True)
    masque = models.BooleanField(default=False, help_text="Masqué par l'opérateur après signalement")

    class Meta:
        ordering = ["date"]
