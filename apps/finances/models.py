"""Commissions, comptes vendeurs, reversements (VFI, ADM-FIN-06..10)."""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class TauxCommission(ModeleHorodate):
    """ADM-FIN-06 : taux par catégorie avec date d'effet (catégorie nulle = taux par défaut)."""

    categorie = models.ForeignKey("catalogue.Categorie", null=True, blank=True, on_delete=models.CASCADE, related_name="taux_commission")
    taux = models.DecimalField(max_digits=5, decimal_places=2)
    date_effet = models.DateField()

    class Meta:
        ordering = ["-date_effet"]
        unique_together = ("categorie", "date_effet")


class DerogationCommission(ModeleHorodate):
    """ADM-VEN-06 : taux dérogatoire par vendeur (et catégorie) sur une période."""

    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.CASCADE, related_name="derogations")
    categorie = models.ForeignKey("catalogue.Categorie", null=True, blank=True, on_delete=models.CASCADE)
    taux = models.DecimalField(max_digits=5, decimal_places=2)
    debut = models.DateField()
    fin = models.DateField(null=True, blank=True)


class CycleReversement(ModeleHorodate):
    class Statut(models.TextChoices):
        CALCULE = "calcule", "Calculé (à revoir)"
        VALIDE = "valide", "Validé"
        EXECUTE = "execute", "Exécuté"
        ANNULE = "annule", "Annulé"

    date = models.DateField(unique=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.CALCULE)
    total = models.PositiveBigIntegerField(default=0)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    second_validateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    execute_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]


class Reversement(ModeleHorodate):
    """VFI-04."""

    class Statut(models.TextChoices):
        PROGRAMME = "programme", "Programmé"
        EN_COURS = "en_cours", "En cours"
        PAYE = "paye", "Payé"
        ECHOUE = "echoue", "Échoué"

    cycle = models.ForeignKey(CycleReversement, null=True, blank=True, on_delete=models.PROTECT, related_name="reversements")
    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.PROTECT, related_name="reversements")
    montant = models.PositiveBigIntegerField()
    compte = models.ForeignKey("vendeurs.CompteReversement", on_delete=models.PROTECT)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.PROGRAMME)
    reference = models.CharField(max_length=100, blank=True)
    motif_echec = models.CharField(max_length=255, blank=True)
    execute_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        unique_together = ("cycle", "vendeur")


class Ecriture(models.Model):
    """
    VFI-02 / ADM-FIN-07 : grand livre du vendeur. Montant signé (crédit > 0, débit < 0).
    État : en_attente (sous-commande non clôturée), disponible, bloque (réclamation ouverte).
    Solde disponible = somme des écritures « disponible » (les reversements y sont des débits).
    """

    class Type(models.TextChoices):
        VENTE = "vente", "Vente"
        COMMISSION = "commission", "Commission"
        FRAIS_PAIEMENT = "frais_paiement", "Frais de paiement refacturés"
        FRAIS_LIVRAISON = "frais_livraison", "Frais de livraison RohStore"
        REMBOURSEMENT = "remboursement", "Remboursement"
        AJUSTEMENT = "ajustement", "Ajustement"
        PENALITE = "penalite", "Pénalité"
        ABONNEMENT = "abonnement", "Abonnement"
        ENCAISSEMENT_LIVRAISON = "encaissement_livraison", "Encaissé à la livraison par le vendeur"
        REVERSEMENT = "reversement", "Reversement"

    class Etat(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        DISPONIBLE = "disponible", "Disponible"
        BLOQUE = "bloque", "Bloqué (litige)"
        ANNULE = "annule", "Annulé"

    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.PROTECT, related_name="ecritures")
    type = models.CharField(max_length=30, choices=Type.choices)
    montant = models.BigIntegerField()
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.EN_ATTENTE, db_index=True)
    sous_commande = models.ForeignKey("commandes.SousCommande", null=True, blank=True, on_delete=models.PROTECT, related_name="ecritures")
    reversement = models.ForeignKey(Reversement, null=True, blank=True, on_delete=models.PROTECT, related_name="ecritures")
    libelle = models.CharField(max_length=255)
    taux = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    justificatif = models.FileField(upload_to="finances/justificatifs/", null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True, db_index=True)
    disponible_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
