"""Demandes de devis (DEM), devis des vendeurs (VDV) et de l'équipe commerciale (ADM-DEV)."""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class DemandeDevis(ModeleHorodate):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        ENVOYEE = "envoyee", "Envoyée"
        EN_COURS = "en_cours", "En cours"
        DEVIS_RECU = "devis_recu", "Devis reçu"
        PARTIELLEMENT_REPONDUE = "partiellement_repondue", "Partiellement répondue"
        ACCEPTEE = "acceptee", "Acceptée"
        REFUSEE = "refusee", "Refusée"
        EXPIREE = "expiree", "Expirée"
        ANNULEE = "annulee", "Annulée"

    numero = models.CharField(max_length=30, unique=True, blank=True)
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="demandes_devis")
    entreprise = models.ForeignKey("comptes.Entreprise", null=True, blank=True, on_delete=models.PROTECT)
    nom = models.CharField(max_length=255, blank=True)
    date_livraison_souhaitee = models.DateField(null=True, blank=True)
    ville = models.ForeignKey("core.Ville", null=True, blank=True, on_delete=models.SET_NULL)
    adresse = models.TextField(blank=True)
    budget_indicatif = models.PositiveBigIntegerField(null=True, blank=True)
    mode_paiement_envisage = models.CharField(max_length=30, blank=True)
    message = models.TextField(blank=True)
    confier_rohstore = models.BooleanField(default=False, help_text="DEM-05 : confier à l'équipe commerciale")
    statut = models.CharField(max_length=30, choices=Statut.choices, default=Statut.BROUILLON, db_index=True)
    envoyee_le = models.DateTimeField(null=True, blank=True)
    commercial = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "demande de devis"

    def __str__(self):
        return self.numero or f"Demande #{self.pk}"


class LigneDemande(models.Model):
    """DEM-01 (ligne catalogue) ou DEM-02 (ligne libre hors catalogue)."""

    demande = models.ForeignKey(DemandeDevis, on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey("catalogue.Produit", null=True, blank=True, on_delete=models.PROTECT)
    offre = models.ForeignKey("offres.Offre", null=True, blank=True, on_delete=models.SET_NULL)
    vendeur_souhaite = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.SET_NULL)
    designation = models.CharField(max_length=500, blank=True)
    marque = models.CharField(max_length=150, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    quantite = models.PositiveIntegerField(default=1)
    commentaire = models.TextField(blank=True)
    piece_jointe = models.FileField(upload_to="devis/lignes/", null=True, blank=True)
    transmise_a = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    transmise_rohstore = models.BooleanField(default=False)

    @property
    def est_libre(self):
        return self.produit_id is None


class PieceJointeDemande(models.Model):
    demande = models.ForeignKey(DemandeDevis, on_delete=models.CASCADE, related_name="pieces")
    fichier = models.FileField(upload_to="devis/pieces/")
    nom = models.CharField(max_length=255, blank=True)


class Devis(ModeleHorodate):
    """Réponse chiffrée d'un vendeur (ou de l'équipe RohStore si vendeur nul), versionnée."""

    class Statut(models.TextChoices):
        A_REPONDRE = "a_repondre", "À répondre"
        ENVOYE = "envoye", "Envoyé"
        MODIFICATION_DEMANDEE = "modification_demandee", "Modification demandée"
        ACCEPTE = "accepte", "Accepté"
        REFUSE = "refuse", "Refusé"
        EXPIRE = "expire", "Expiré"
        REMPLACE = "remplace", "Remplacé par une nouvelle version"
        REPRIS = "repris", "Repris par RohStore"

    demande = models.ForeignKey(DemandeDevis, on_delete=models.CASCADE, related_name="devis")
    vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.PROTECT, related_name="devis")
    version = models.PositiveSmallIntegerField(default=1)
    precedent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    statut = models.CharField(max_length=30, choices=Statut.choices, default=Statut.A_REPONDRE, db_index=True)
    echeance_reponse = models.DateTimeField(null=True, blank=True)
    valide_jusqu_au = models.DateField(null=True, blank=True)
    frais_livraison_ttc = models.PositiveBigIntegerField(default=0)
    conditions_paiement = models.TextField(blank=True)
    message = models.TextField(blank=True)
    demande_modification = models.TextField(blank=True)
    prix_cibles = models.JSONField(default=dict, blank=True)
    motif_refus = models.CharField(max_length=255, blank=True)
    envoye_le = models.DateTimeField(null=True, blank=True)
    relance_expiration_envoyee = models.BooleanField(default=False)

    class Meta:
        ordering = ["demande", "vendeur", "-version"]
        verbose_name_plural = "devis"


class LigneDevis(models.Model):
    """VDV-03/04."""

    devis = models.ForeignKey(Devis, on_delete=models.CASCADE, related_name="lignes")
    ligne_demande = models.ForeignKey(LigneDemande, null=True, blank=True, on_delete=models.SET_NULL)
    offre = models.ForeignKey("offres.Offre", null=True, blank=True, on_delete=models.SET_NULL,
                              help_text="Offre (ou produit de remplacement) proposée")
    designation = models.CharField(max_length=500)
    quantite = models.PositiveIntegerField(default=1)
    prix_unitaire_ht = models.PositiveBigIntegerField(null=True, blank=True)
    remise_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    delai_jours = models.PositiveSmallIntegerField(null=True, blank=True)
    commentaire = models.TextField(blank=True)
    declinee = models.BooleanField(default=False)
    motif_declin = models.CharField(max_length=255, blank=True)
    est_service = models.BooleanField(default=False, help_text="Ligne ajoutée : installation, transport…")

    @property
    def prix_net_ht(self):
        from apps.core import montants

        if self.prix_unitaire_ht is None:
            return None
        return self.prix_unitaire_ht - montants.pourcentage(self.prix_unitaire_ht, self.remise_pct)
