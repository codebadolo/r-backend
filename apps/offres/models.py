"""Offres des vendeurs (VOF) et stocks par entrepôt (VST)."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q, Sum

from apps.catalogue.models import Etat
from apps.core import montants
from apps.core.models import ModeleHorodate


class OffreQuerySet(models.QuerySet):
    def achetables(self):
        """Offres visibles et achetables : offre active, fiche publiée, vendeur autorisé à vendre et pas en congé."""
        from django.utils import timezone

        from apps.vendeurs.models import Vendeur

        now = timezone.now()
        return self.filter(
            statut=Offre.Statut.ACTIVE,
            produit__statut="publiee",
            vendeur__statut__in=Vendeur.STATUTS_VENTE,
        ).exclude(
            Q(vendeur__conge_debut__lte=now) & (Q(vendeur__conge_fin__isnull=True) | Q(vendeur__conge_fin__gt=now))
        )

    def avec_disponible(self):
        return self.annotate(
            dispo=Sum(
                F("stocks__quantite_physique") - F("stocks__quantite_reservee"),
                filter=Q(stocks__entrepot__actif=True), default=0,
            )
        )


class Offre(ModeleHorodate):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente de validation"
        ACTIVE = "active", "Active"
        REFUSEE = "refusee", "Refusée"
        RUPTURE = "rupture", "Rupture"
        DESACTIVEE = "desactivee", "Désactivée"
        MASQUEE = "masquee", "Masquée par l'opérateur"

    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.CASCADE, related_name="offres")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.CASCADE, related_name="offres")
    reference_vendeur = models.CharField(max_length=100, blank=True, db_index=True)
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.NEUF)
    commentaire_etat = models.TextField(blank=True)
    prix_ht = models.PositiveBigIntegerField(help_text="FCFA, sans centimes")
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    cout_revient_ht = models.PositiveBigIntegerField(null=True, blank=True, help_text="Facultatif (VPM-05)")
    delai_expedition_jours = models.PositiveSmallIntegerField(default=1)
    quantite_min = models.PositiveIntegerField(default=1)
    multiple = models.PositiveIntegerField(default=1)
    garantie_mois = models.PositiveSmallIntegerField(default=0)
    garantie_type = models.CharField(max_length=20, choices=[("constructeur", "Constructeur"), ("vendeur", "Vendeur")],
                                     default="constructeur")
    vente_sur_commande = models.BooleanField(default=False)
    delai_sur_commande_jours = models.PositiveSmallIntegerField(null=True, blank=True)
    paiement_livraison = models.BooleanField(default=False)
    fin_de_serie = models.BooleanField(default=False)
    poids_kg = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE, db_index=True)
    motif_refus = models.TextField(blank=True)
    motif_retenue = models.CharField(max_length=255, blank=True, help_text="Ex. prix anormal (VOF règles)")

    objects = OffreQuerySet.as_manager()

    class Meta:
        # VOF : un vendeur ne peut avoir qu'une offre par fiche et par état
        unique_together = ("vendeur", "produit", "etat")
        ordering = ["prix_ht"]

    def __str__(self):
        return f"{self.produit} — {self.vendeur} ({self.get_etat_display()})"

    @property
    def prix_ttc(self):
        return montants.ttc(self.prix_ht, self.taux_tva)

    def stock_disponible(self):
        agg = self.stocks.filter(entrepot__actif=True).aggregate(
            p=Sum("quantite_physique", default=0), r=Sum("quantite_reservee", default=0))
        return max(0, agg["p"] - agg["r"])

    def prix_unitaire_ht(self, quantite):
        """FIC-07 : prix dégressif selon la quantité (appliqué avant les promotions)."""
        palier = self.paliers.filter(quantite_min__lte=quantite).order_by("-quantite_min").first()
        return palier.prix_ht if palier else self.prix_ht

    def quantite_valide(self, quantite):
        return quantite >= self.quantite_min and (quantite - self.quantite_min) % (self.multiple or 1) == 0


class PrixDegressif(models.Model):
    offre = models.ForeignKey(Offre, on_delete=models.CASCADE, related_name="paliers")
    quantite_min = models.PositiveIntegerField()
    prix_ht = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["quantite_min"]
        unique_together = ("offre", "quantite_min")


class HistoriquePrix(models.Model):
    """Base du « prix le plus bas des 30 derniers jours » (FIC règles, VPM-05)."""

    offre = models.ForeignKey(Offre, on_delete=models.CASCADE, related_name="historique_prix")
    prix_ht = models.PositiveBigIntegerField()
    prix_ttc = models.PositiveBigIntegerField()
    date = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-date"]


class Stock(models.Model):
    """VST-02 : stock par offre et par entrepôt."""

    offre = models.ForeignKey(Offre, on_delete=models.CASCADE, related_name="stocks")
    entrepot = models.ForeignKey("vendeurs.Entrepot", on_delete=models.PROTECT, related_name="stocks")
    quantite_physique = models.PositiveIntegerField(default=0)
    quantite_reservee = models.PositiveIntegerField(default=0)
    seuil_alerte = models.PositiveIntegerField(default=0)
    emplacement = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ("offre", "entrepot")
        constraints = [
            models.CheckConstraint(condition=Q(quantite_reservee__lte=F("quantite_physique")), name="reserve_inferieure_physique"),
        ]

    @property
    def disponible(self):
        return self.quantite_physique - self.quantite_reservee


class MouvementStock(models.Model):
    """VST-03 : chaque mouvement avec quantité, motif, auteur, date."""

    class Type(models.TextChoices):
        ENTREE = "entree", "Entrée (réception)"
        VENTE = "vente", "Sortie (vente)"
        PERTE = "perte", "Perte"
        CASSE = "casse", "Casse"
        CORRECTION = "correction", "Correction d'inventaire"
        TRANSFERT_SORTIE = "transfert_sortie", "Transfert (sortie)"
        TRANSFERT_ENTREE = "transfert_entree", "Transfert (entrée)"
        RESERVATION = "reservation", "Réservation"
        LIBERATION = "liberation", "Libération de réservation"
        RETOUR = "retour", "Retour client / remise en stock"

    stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name="mouvements")
    type = models.CharField(max_length=20, choices=Type.choices)
    quantite = models.IntegerField(help_text="Signée : effet sur la quantité concernée")
    motif = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=100, blank=True, help_text="Ex. numéro de sous-commande")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-date"]
