"""Vendeurs : candidature et KYC (VKY), boutique et équipe (VPR), entrepôts (VST-01), ADM-VEN."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.core.models import DivisionFiscale, DocumentLegal, FormeJuridique, ModeleHorodate, RegimeFiscal, Ville


class Vendeur(ModeleHorodate):
    class Statut(models.TextChoices):
        CANDIDATURE = "candidature", "Candidature"
        ESSAI = "essai", "En période d'essai"
        ACTIF = "actif", "Actif"
        RESTREINT = "restreint", "Restreint"
        SUSPENDU = "suspendu", "Suspendu"
        FERME = "ferme", "Fermé"

    STATUTS_VENTE = (Statut.ESSAI, Statut.ACTIF, Statut.RESTREINT)

    # Boutique (VPR-01)
    nom_commercial = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    logo = models.ImageField(upload_to="vendeurs/logos/", null=True, blank=True)
    banniere = models.ImageField(upload_to="vendeurs/bannieres/", null=True, blank=True)
    banniere_mobile = models.ImageField(upload_to="vendeurs/bannieres/", null=True, blank=True)
    presentation = models.TextField(blank=True)
    ville = models.ForeignKey(Ville, null=True, blank=True, on_delete=models.SET_NULL)
    adresse = models.TextField(blank=True)
    adresse_retrait = models.TextField(blank=True)
    horaires = models.CharField(max_length=255, blank=True)
    telephone_contact = models.CharField(max_length=20, blank=True)
    email_contact = models.EmailField(blank=True)

    # Informations légales (VPR-02 : modifiables uniquement via demande validée)
    raison_sociale = models.CharField(max_length=255, blank=True)
    forme_juridique = models.ForeignKey(FormeJuridique, null=True, blank=True, on_delete=models.SET_NULL)
    rccm = models.CharField(max_length=100, blank=True, db_index=True)
    ifu = models.CharField(max_length=100, blank=True, db_index=True)
    regime_fiscal = models.ForeignKey(RegimeFiscal, null=True, blank=True, on_delete=models.SET_NULL)
    division_fiscale = models.ForeignKey(DivisionFiscale, null=True, blank=True, on_delete=models.SET_NULL)
    assujetti_tva = models.BooleanField(default=True)
    date_creation_entreprise = models.DateField(null=True, blank=True)
    distributeur_agree = models.BooleanField(default=False)

    # Activité (VKY-03 étape 3/4)
    marques_distribuees = models.TextField(blank=True)
    nb_produits_estime = models.PositiveIntegerField(null=True, blank=True)
    chiffre_affaires_indicatif = models.PositiveBigIntegerField(null=True, blank=True)
    point_de_vente_physique = models.BooleanField(default=False)
    souhaite_livraison_rohstore = models.BooleanField(default=False)

    # Politiques (VPR-03)
    politique_retour_jours = models.PositiveSmallIntegerField(default=7)
    politique_retour_texte = models.TextField(blank=True)
    garantie_defaut_mois = models.PositiveSmallIntegerField(default=0)
    minimum_commande = models.PositiveBigIntegerField(default=0)
    accepte_paiement_livraison = models.BooleanField(default=False)

    # Statut (ADM-VEN-07)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.CANDIDATURE, db_index=True)
    statut_motif = models.TextField(blank=True)
    statut_fin = models.DateTimeField(null=True, blank=True)
    est_operateur = models.BooleanField(default=False, help_text="RohStore lui-même, soumis aux mêmes règles")
    gestionnaire = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="vendeurs_geres")

    # Mode congé (VPR-05)
    conge_debut = models.DateTimeField(null=True, blank=True)
    conge_fin = models.DateTimeField(null=True, blank=True)
    conge_message = models.CharField(max_length=255, blank=True)

    # Conditions particulières (ADM-VEN-06)
    plafond_paiement_livraison = models.PositiveBigIntegerField(null=True, blank=True)
    delai_reversement_jours = models.PositiveSmallIntegerField(null=True, blank=True)

    categories_autorisees = models.ManyToManyField("catalogue.Categorie", blank=True, related_name="vendeurs_autorises")

    # Indicateurs dénormalisés (mis à jour par les services)
    note_moyenne = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    nb_notes = models.PositiveIntegerField(default=0)
    nb_ventes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["nom_commercial"]

    def __str__(self):
        return self.nom_commercial

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.nom_commercial)[:240] or "vendeur"
            slug, i = base, 2
            while Vendeur.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, i = f"{base}-{i}", i + 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def en_conge(self):
        now = timezone.now()
        return bool(self.conge_debut and self.conge_debut <= now and (not self.conge_fin or self.conge_fin > now))

    @property
    def peut_vendre(self):
        """Offres achetables : vendeur actif (ou essai/restreint) et pas en congé."""
        return self.statut in self.STATUTS_VENTE and not self.en_conge

    def membres_actifs(self, *roles):
        qs = self.membres.filter(actif=True).select_related("utilisateur")
        if roles:
            qs = qs.filter(role__in=roles)
        return [m.utilisateur for m in qs]


class MembreVendeur(ModeleHorodate):
    """VPR-06 : équipe du vendeur."""

    class Role(models.TextChoices):
        GERANT = "gerant", "Gérant"
        CATALOGUE = "catalogue", "Catalogue"
        COMMANDES = "commandes", "Commandes"
        COMPTABILITE = "comptabilite", "Comptabilité"
        LECTEUR = "lecteur", "Lecteur"

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="membres")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membres_vendeur")
    role = models.CharField(max_length=20, choices=Role.choices)
    actif = models.BooleanField(default=True)

    class Meta:
        unique_together = ("vendeur", "utilisateur")

    def __str__(self):
        return f"{self.utilisateur} @ {self.vendeur} ({self.get_role_display()})"


class Candidature(ModeleHorodate):
    """VKY-06 : suivi du dossier ; ADM-VEN-01..03 : examen et décision."""

    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        ENVOYEE = "envoyee", "Envoyée"
        EXAMEN = "examen", "En cours d'examen"
        COMPLEMENTS = "complements", "Compléments demandés"
        VALIDEE = "validee", "Validée"
        REFUSEE = "refusee", "Refusée"

    vendeur = models.OneToOneField(Vendeur, on_delete=models.CASCADE, related_name="candidature")
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.BROUILLON, db_index=True)
    etape_courante = models.PositiveSmallIntegerField(default=1)
    envoyee_le = models.DateTimeField(null=True, blank=True)
    examinateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    points_a_corriger = models.JSONField(default=list, blank=True)
    message_operateur = models.TextField(blank=True)
    motif_refus = models.TextField(blank=True)
    refus_definitif = models.BooleanField(default=False)
    checklist = models.JSONField(default=dict, blank=True, help_text="ADM-VEN-02 : points de contrôle cochés")
    notes_internes = models.TextField(blank=True)
    decide_le = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Candidature {self.vendeur} — {self.get_statut_display()}"


class HistoriqueCandidature(models.Model):
    """VKY-07 : historique des versions et décisions."""

    candidature = models.ForeignKey(Candidature, on_delete=models.CASCADE, related_name="historique")
    statut = models.CharField(max_length=20, choices=Candidature.Statut.choices)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    commentaire = models.TextField(blank=True)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]


class DocumentVendeur(ModeleHorodate):
    """VKY-04 / VKY-10 : justificatifs avec date d'expiration."""

    class Type(models.TextChoices):
        RCCM = "rccm", "Extrait RCCM"
        IFU = "ifu", "Attestation IFU"
        ID_RECTO = "id_recto", "Pièce d'identité du gérant (recto)"
        ID_VERSO = "id_verso", "Pièce d'identité du gérant (verso)"
        JUSTIF_REVERSEMENT = "justif_reversement", "Justificatif du compte de reversement"
        AGREMENT = "agrement", "Attestation de distributeur agréé"
        AUTRE = "autre", "Autre"

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        VALIDE = "valide", "Validé"
        REFUSE = "refuse", "Refusé"
        REMPLACE = "remplace", "Remplacé"

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=30, choices=Type.choices)
    fichier = models.FileField(upload_to="vendeurs/documents/")
    date_expiration = models.DateField(null=True, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE)
    commentaire = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["type", "-cree_le"]


class AcceptationContrat(models.Model):
    """VKY-05 : acceptation horodatée avec version, nom de la personne."""

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="contrats")
    document = models.ForeignKey(DocumentLegal, on_delete=models.PROTECT)
    accepte_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    accepte_le = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        unique_together = ("vendeur", "document")


class CompteReversement(ModeleHorodate):
    """VKY-03 étape 5, VFI-05 : changement soumis à validation opérateur + code au gérant."""

    class Type(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        BANQUE = "banque", "Compte bancaire"

    class Statut(models.TextChoices):
        EN_VALIDATION = "en_validation", "En validation"
        ACTIF = "actif", "Actif"
        REFUSE = "refuse", "Refusé"
        REMPLACE = "remplace", "Remplacé"

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="comptes_reversement")
    type = models.CharField(max_length=20, choices=Type.choices)
    operateur_mobile = models.CharField(max_length=50, blank=True)
    numero = models.CharField(max_length=50, blank=True)
    banque = models.CharField(max_length=150, blank=True)
    rib = models.CharField(max_length=100, blank=True)
    titulaire = models.CharField(max_length=255)
    justificatif = models.FileField(upload_to="vendeurs/reversement/", null=True, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_VALIDATION)
    confirme_par_code = models.BooleanField(default=False)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendeur"], condition=Q(statut="actif"), name="un_compte_actif_par_vendeur"),
        ]


class Entrepot(ModeleHorodate):
    """VST-01 : lieux de stockage et d'expédition."""

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="entrepots")
    nom = models.CharField(max_length=150)
    ville = models.ForeignKey(Ville, on_delete=models.PROTECT)
    adresse = models.TextField(blank=True)
    repere = models.CharField(max_length=255, blank=True)
    horaires_enlevement = models.CharField(max_length=255, blank=True)
    contact = models.CharField(max_length=150, blank=True)
    par_defaut = models.BooleanField(default=False)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["-par_defaut", "nom"]

    def __str__(self):
        return f"{self.nom} ({self.vendeur})"


class AvertissementVendeur(ModeleHorodate):
    """ADM-VEN-08 / VTB-05."""

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="avertissements")
    motif = models.TextField()
    indicateur = models.CharField(max_length=100, blank=True)
    echeance = models.DateField(null=True, blank=True)
    emis_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)


class IncidentQualite(models.Model):
    """Incidents imputables au vendeur (refus, expiration, retard…) — base des indicateurs VTB-04."""

    class Type(models.TextChoices):
        REFUS = "refus", "Refus de commande"
        EXPIRATION = "expiration", "Commande non acceptée dans le délai"
        RETARD_EXPEDITION = "retard_expedition", "Retard d'expédition"
        ANNULATION = "annulation", "Annulation imputable"
        LITIGE_PERDU = "litige_perdu", "Litige perdu"

    vendeur = models.ForeignKey(Vendeur, on_delete=models.CASCADE, related_name="incidents")
    type = models.CharField(max_length=30, choices=Type.choices)
    sous_commande = models.ForeignKey("commandes.SousCommande", null=True, blank=True, on_delete=models.SET_NULL)
    commentaire = models.TextField(blank=True)
    annule = models.BooleanField(default=False, help_text="Motif validé par l'opérateur")
    date = models.DateTimeField(auto_now_add=True)
