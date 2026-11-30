"""Expédition et livraison (VLV, ADM-LOG)."""
from django.db import models

from apps.core.models import ModeleHorodate, Quartier, Ville


class TypeMode(models.TextChoices):
    STANDARD = "standard", "Livraison standard"
    EXPRESS = "express", "Livraison express"
    RETRAIT = "retrait", "Retrait chez le vendeur"
    POINT_RELAIS = "point_relais", "Point relais"
    ROHSTORE = "rohstore", "Livraison RohStore"


class ModeLivraison(ModeleHorodate):
    """VLV-02 : un vendeur nul = grille par défaut de l'opérateur (ADM-LOG-02)."""

    class TypeTarif(models.TextChoices):
        FIXE = "fixe", "Fixe"
        MONTANT = "montant", "Par tranche de montant"
        POIDS = "poids", "Par tranche de poids"

    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.CASCADE, related_name="modes_livraison")
    type = models.CharField(max_length=20, choices=TypeMode.choices)
    nom = models.CharField(max_length=150, blank=True)
    villes = models.ManyToManyField(Ville, blank=True, help_text="Vide = toutes les villes actives")
    quartiers_exclus = models.ManyToManyField(Quartier, blank=True)
    type_tarif = models.CharField(max_length=20, choices=TypeTarif.choices, default=TypeTarif.FIXE)
    tarif_fixe = models.PositiveBigIntegerField(default=0, help_text="TTC")
    gratuit_a_partir_de = models.PositiveBigIntegerField(null=True, blank=True)
    delai_jours = models.PositiveSmallIntegerField(default=2, help_text="Jours ouvrés après expédition")
    heure_limite = models.TimeField(null=True, blank=True, help_text="Commande avant cette heure : expédition le jour même")
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["vendeur", "type"]
        verbose_name = "mode de livraison"

    def __str__(self):
        return f"{self.nom or self.get_type_display()} ({self.vendeur or 'défaut opérateur'})"


class TrancheTarif(models.Model):
    mode = models.ForeignKey(ModeLivraison, on_delete=models.CASCADE, related_name="tranches")
    borne_min = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    borne_max = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    prix = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["borne_min"]


class PointRelais(ModeleHorodate):
    """ADM-LOG-03."""

    nom = models.CharField(max_length=150)
    ville = models.ForeignKey(Ville, on_delete=models.PROTECT)
    adresse = models.TextField()
    repere = models.CharField(max_length=255, blank=True)
    horaires = models.CharField(max_length=255, blank=True)
    telephone = models.CharField(max_length=20, blank=True)
    capacite = models.PositiveIntegerField(null=True, blank=True)
    actif = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nom} — {self.ville}"


class Transporteur(models.Model):
    """ADM-LOG-04."""

    nom = models.CharField(max_length=150, unique=True)
    telephone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    format_suivi = models.CharField(max_length=100, blank=True, help_text="Expression régulière du numéro de suivi")
    url_suivi = models.CharField(max_length=255, blank=True, help_text="Ex. https://…/suivi/{numero}")
    actif = models.BooleanField(default=True)

    def __str__(self):
        return self.nom


class Livreur(ModeleHorodate):
    """VLV-05 : livreurs du vendeur (ou de RohStore si vendeur nul)."""

    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.CASCADE, related_name="livreurs")
    nom = models.CharField(max_length=150)
    telephone = models.CharField(max_length=20)
    actif = models.BooleanField(default=True)

    def __str__(self):
        return self.nom


class TentativeLivraison(models.Model):
    """VCD-10 : tentative infructueuse."""

    class Motif(models.TextChoices):
        ABSENT = "absent", "Absent"
        INJOIGNABLE = "injoignable", "Injoignable"
        ADRESSE = "adresse", "Adresse introuvable"
        REFUS = "refus", "Refus du colis"
        AUTRE = "autre", "Autre"

    sous_commande = models.ForeignKey("commandes.SousCommande", on_delete=models.CASCADE, related_name="tentatives")
    motif = models.CharField(max_length=20, choices=Motif.choices)
    commentaire = models.TextField(blank=True)
    nouvelle_date = models.DateField(null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)
