"""Avis, notes, questions et réponses (AVI)."""
from django.conf import settings
from django.core.validators import MaxLengthValidator, MaxValueValidator, MinLengthValidator, MinValueValidator
from django.db import models

from apps.core.models import ModeleHorodate

NOTE = [MinValueValidator(1), MaxValueValidator(5)]


class Moderation(models.TextChoices):
    EN_ATTENTE = "en_attente", "En attente de modération"
    PUBLIE = "publie", "Publié"
    REFUSE = "refuse", "Refusé"


class AvisProduit(ModeleHorodate):
    """AVI-02 : uniquement après livraison, une fois par article et par sous-commande."""

    produit = models.ForeignKey("catalogue.Produit", on_delete=models.CASCADE, related_name="avis")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avis_produits")
    ligne_commande = models.OneToOneField("commandes.LigneCommande", on_delete=models.CASCADE, related_name="avis")
    note = models.PositiveSmallIntegerField(validators=NOTE)
    titre = models.CharField(max_length=150)
    commentaire = models.TextField(validators=[MinLengthValidator(20), MaxLengthValidator(2000)])
    points_positifs = models.TextField(blank=True)
    points_negatifs = models.TextField(blank=True)
    recommande = models.BooleanField(null=True)
    statut = models.CharField(max_length=20, choices=Moderation.choices, default=Moderation.EN_ATTENTE, db_index=True)
    motif_refus = models.CharField(max_length=255, blank=True)
    reponse_vendeur = models.TextField(blank=True)
    reponse_statut = models.CharField(max_length=20, choices=Moderation.choices, blank=True)
    reponse_le = models.DateTimeField(null=True, blank=True)
    nb_utile = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "avis produit"
        verbose_name_plural = "avis produits"


class PhotoAvis(models.Model):
    avis = models.ForeignKey(AvisProduit, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="avis/")


class NoteVendeur(ModeleHorodate):
    """AVI-03 : trois critères, distincte de l'avis produit."""

    sous_commande = models.OneToOneField("commandes.SousCommande", on_delete=models.CASCADE, related_name="note_vendeur")
    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.CASCADE, related_name="notes")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    conformite = models.PositiveSmallIntegerField(validators=NOTE)
    rapidite = models.PositiveSmallIntegerField(validators=NOTE)
    communication = models.PositiveSmallIntegerField(validators=NOTE)
    commentaire = models.TextField(blank=True, validators=[MaxLengthValidator(2000)])
    statut = models.CharField(max_length=20, choices=Moderation.choices, default=Moderation.EN_ATTENTE)
    motif_refus = models.CharField(max_length=255, blank=True)

    @property
    def moyenne(self):
        return (self.conformite + self.rapidite + self.communication) / 3


class VoteUtile(models.Model):
    avis = models.ForeignKey(AvisProduit, on_delete=models.CASCADE, related_name="votes")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    class Meta:
        unique_together = ("avis", "utilisateur")


class Signalement(models.Model):
    """AVI-05 : contenu inapproprié, faux avis, hors sujet."""

    class Motif(models.TextChoices):
        INAPPROPRIE = "inapproprie", "Contenu inapproprié"
        FAUX = "faux", "Faux avis"
        HORS_SUJET = "hors_sujet", "Hors sujet"

    avis = models.ForeignKey(AvisProduit, on_delete=models.CASCADE, related_name="signalements")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    motif = models.CharField(max_length=20, choices=Motif.choices)
    traite = models.BooleanField(default=False)
    date = models.DateTimeField(auto_now_add=True)


class Question(ModeleHorodate):
    """AVI-08."""

    produit = models.ForeignKey("catalogue.Produit", on_delete=models.CASCADE, related_name="questions")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    texte = models.TextField(validators=[MaxLengthValidator(1000)])
    statut = models.CharField(max_length=20, choices=Moderation.choices, default=Moderation.EN_ATTENTE)


class Reponse(ModeleHorodate):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="reponses")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.CASCADE)
    texte = models.TextField(validators=[MaxLengthValidator(2000)])
    statut = models.CharField(max_length=20, choices=Moderation.choices, default=Moderation.EN_ATTENTE)
