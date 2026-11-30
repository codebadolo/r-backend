"""Paiements (PAI) et remboursements (ADM-FIN-01..05)."""
import uuid

from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class Paiement(ModeleHorodate):
    class Moyen(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        CARTE = "carte", "Carte bancaire"
        VIREMENT = "virement", "Virement"
        DEPOT = "depot", "Dépôt"
        LIVRAISON = "livraison", "À la livraison"

    class Operateur(models.TextChoices):
        ORANGE = "orange", "Orange Money"
        MOOV = "moov", "Moov Money"
        TELECEL = "telecel", "Telecel Money"
        CORIS = "coris", "Coris Money"
        WAVE = "wave", "Wave"

    class Statut(models.TextChoices):
        INITIE = "initie", "Initié"
        EN_ATTENTE = "en_attente", "En attente"
        REUSSI = "reussi", "Réussi"
        ECHOUE = "echoue", "Échoué"
        EXPIRE = "expire", "Expiré"
        REMBOURSE_PARTIEL = "rembourse_partiel", "Remboursé partiellement"
        REMBOURSE = "rembourse", "Remboursé"

    commande = models.ForeignKey("commandes.Commande", on_delete=models.PROTECT, related_name="paiements")
    moyen = models.CharField(max_length=20, choices=Moyen.choices)
    operateur = models.CharField(max_length=20, choices=Operateur.choices, blank=True)
    numero_masque = models.CharField(max_length=20, blank=True)
    montant = models.PositiveBigIntegerField()
    frais_passerelle = models.PositiveBigIntegerField(default=0)
    reference_interne = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reference_transaction = models.CharField(max_length=100, null=True, blank=True, unique=True)
    reference_virement = models.CharField(max_length=50, blank=True, db_index=True)
    banque = models.CharField(max_length=150, blank=True)
    justificatif = models.FileField(upload_to="paiements/justificatifs/", null=True, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.INITIE, db_index=True)
    motif_echec = models.CharField(max_length=255, blank=True)
    saisi_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    controle_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirme_le = models.DateTimeField(null=True, blank=True)
    donnees_passerelle = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"Paiement {self.reference_interne} — {self.commande}"


class Remboursement(ModeleHorodate):
    class Moyen(models.TextChoices):
        ORIGINE = "origine", "Moyen de paiement d'origine"
        MOBILE_MONEY = "mobile_money", "Mobile Money (numéro vérifié)"
        AVOIR = "avoir", "Avoir sur le compte"

    class Statut(models.TextChoices):
        A_VALIDER = "a_valider", "À valider"
        EN_COURS = "en_cours", "En cours"
        EXECUTE = "execute", "Exécuté"
        ECHOUE = "echoue", "Échoué"

    commande = models.ForeignKey("commandes.Commande", on_delete=models.PROTECT, related_name="remboursements")
    sous_commande = models.ForeignKey("commandes.SousCommande", null=True, blank=True, on_delete=models.PROTECT, related_name="remboursements")
    paiement = models.ForeignKey(Paiement, null=True, blank=True, on_delete=models.PROTECT, related_name="remboursements")
    montant = models.PositiveBigIntegerField()
    moyen = models.CharField(max_length=20, choices=Moyen.choices, default=Moyen.ORIGINE)
    numero = models.CharField(max_length=20, blank=True)
    motif = models.CharField(max_length=255)
    automatique = models.BooleanField(default=False)
    impute_vendeur = models.BooleanField(default=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_COURS)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reference = models.CharField(max_length=100, blank=True)
    execute_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]


class Avoir(ModeleHorodate):
    """RET-09 : crédit utilisable sur une prochaine commande, avec date de validité."""

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avoirs")
    montant = models.PositiveBigIntegerField()
    solde = models.PositiveBigIntegerField()
    expire_le = models.DateField()
    origine = models.CharField(max_length=255)
