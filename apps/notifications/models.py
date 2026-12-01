"""NOT : centre de notifications, modèles de messages, historique des envois."""
from django.conf import settings
from django.db import models


class Canal(models.TextChoices):
    PLATEFORME = "plateforme", "Plateforme"
    EMAIL = "email", "E-mail"
    SMS = "sms", "SMS"
    WHATSAPP = "whatsapp", "WhatsApp"


class Notification(models.Model):
    """NOT-01 : cloche avec compteur."""

    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    evenement = models.CharField(max_length=100)
    titre = models.CharField(max_length=255)
    message = models.TextField(blank=True)
    lien = models.CharField(max_length=500, blank=True)
    lue = models.BooleanField(default=False, db_index=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]


class ModeleMessage(models.Model):
    """ADM-PAR « Notifications » : texte modifiable avec champs variables {nom}, {numero}…"""

    evenement = models.CharField(max_length=100)
    canal = models.CharField(max_length=20, choices=Canal.choices)
    sujet = models.CharField(max_length=255, blank=True)
    texte = models.TextField()
    actif = models.BooleanField(default=True)

    class Meta:
        unique_together = ("evenement", "canal")
        verbose_name = "modèle de message"

    def __str__(self):
        return f"{self.evenement} / {self.canal}"


class EnvoiMessage(models.Model):
    """NOT-05 : journal des messages envoyés (canal, date, statut de remise)."""

    class Statut(models.TextChoices):
        ENVOYE = "envoye", "Envoyé"
        ECHEC = "echec", "Échec"
        REPORTE = "reporte", "Reporté (heures calmes)"

    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    adresse = models.CharField(max_length=254, blank=True)
    evenement = models.CharField(max_length=100, db_index=True)
    canal = models.CharField(max_length=20, choices=Canal.choices)
    contenu = models.TextField()
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.ENVOYE)
    reference = models.CharField(max_length=100, blank=True, db_index=True, help_text="Ex. numéro de commande")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]


class AbonnementNewsletter(models.Model):
    """Newsletter (visiteurs compris) : double confirmation, désinscription en un clic, consentement horodaté."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente de confirmation"
        CONFIRME = "confirme", "Confirmé"
        DESABONNE = "desabonne", "Désabonné"

    canal = models.CharField(max_length=20, choices=[("email", "E-mail"), ("sms", "SMS"), ("whatsapp", "WhatsApp")])
    contact = models.CharField(max_length=254, db_index=True)
    themes = models.JSONField(default=list, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE)
    jeton = models.CharField(max_length=64, unique=True)
    code_hash = models.CharField(max_length=64, blank=True)
    consentement_le = models.DateTimeField(auto_now_add=True)
    confirme_le = models.DateTimeField(null=True, blank=True)
    desabonne_le = models.DateTimeField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        unique_together = ("canal", "contact")
