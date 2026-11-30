"""Promotions et codes promo (VPM, ADM-MKT-03..05)."""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class TypeRemise(models.TextChoices):
    POURCENTAGE = "pourcentage", "Pourcentage"
    MONTANT = "montant", "Montant (FCFA HT)"
    LIVRAISON = "livraison", "Livraison offerte"


class TypeClient(models.TextChoices):
    TOUS = "tous", "Tous"
    PARTICULIER = "particulier", "Particuliers"
    ENTREPRISE = "entreprise", "Entreprises"


class Financeur(models.TextChoices):
    OPERATEUR = "operateur", "RohStore"
    VENDEUR = "vendeur", "Vendeur"
    PARTAGE = "partage", "Partagé"


class Promotion(ModeleHorodate):
    """Réduction sur produits ; non cumulables entre elles (seule la plus forte s'applique)."""

    nom = models.CharField(max_length=255)
    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="promotions", help_text="Vide = promotion opérateur")
    type_remise = models.CharField(max_length=20, choices=TypeRemise.choices[:2], default=TypeRemise.POURCENTAGE)
    valeur = models.DecimalField(max_digits=12, decimal_places=2)
    offres = models.ManyToManyField("offres.Offre", blank=True)
    produits = models.ManyToManyField("catalogue.Produit", blank=True)
    categories = models.ManyToManyField("catalogue.Categorie", blank=True)
    marques = models.ManyToManyField("catalogue.Marque", blank=True)
    vendeurs_cibles = models.ManyToManyField("vendeurs.Vendeur", blank=True, related_name="+")
    quantite_min = models.PositiveIntegerField(default=1)
    type_client = models.CharField(max_length=20, choices=TypeClient.choices, default=TypeClient.TOUS)
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    financeur = models.CharField(max_length=20, choices=Financeur.choices, default=Financeur.VENDEUR)
    part_operateur_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    vente_flash = models.BooleanField(default=False)
    stock_promo = models.PositiveIntegerField(null=True, blank=True, help_text="Stock dédié (jauge « X % vendus »)")
    vendu_promo = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    validee_operateur = models.BooleanField(default=True, help_text="VPM-04 : participation validée par l'opérateur")

    class Meta:
        ordering = ["-debut"]

    def __str__(self):
        return self.nom


class CodePromo(ModeleHorodate):
    """PAN-06, VPM-02, ADM-MKT-04 : un seul code par commande."""

    code = models.CharField(max_length=50, unique=True)
    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.CASCADE, related_name="codes_promo")
    type_remise = models.CharField(max_length=20, choices=TypeRemise.choices, default=TypeRemise.POURCENTAGE)
    valeur = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    montant_minimum = models.PositiveBigIntegerField(default=0, help_text="TTC")
    utilisations_max = models.PositiveIntegerField(null=True, blank=True)
    utilisations_par_client = models.PositiveIntegerField(default=1)
    premier_achat = models.BooleanField(default=False)
    categories = models.ManyToManyField("catalogue.Categorie", blank=True)
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    cumulable = models.BooleanField(default=False, help_text="Cumulable avec une promotion produit")
    financeur = models.CharField(max_length=20, choices=Financeur.choices, default=Financeur.OPERATEUR)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class UtilisationCode(models.Model):
    code = models.ForeignKey(CodePromo, on_delete=models.CASCADE, related_name="utilisations")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    commande = models.ForeignKey("commandes.Commande", on_delete=models.CASCADE)
    remise = models.PositiveBigIntegerField()
    date = models.DateTimeField(auto_now_add=True)
