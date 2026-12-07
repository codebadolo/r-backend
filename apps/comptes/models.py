"""Comptes acheteurs, comptes entreprise, adresses (CPT), sécurité (SEC)."""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.core.models import (
    DivisionFiscale, DocumentLegal, FormeJuridique, ModeleHorodate, Quartier, RegimeFiscal, Ville,
)

from .telephone import normaliser_telephone


class GestionnaireUtilisateurs(BaseUserManager):
    use_in_migrations = True

    def _creer(self, email, telephone, password, **extra):
        if not email and not telephone:
            raise ValueError("Un e-mail ou un numéro de téléphone est obligatoire.")
        email = self.normalize_email(email).lower() if email else None
        telephone = normaliser_telephone(telephone) if telephone else None
        user = self.model(email=email, telephone=telephone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email=None, password=None, telephone=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._creer(email, telephone, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("email_verifie", True)
        return self._creer(email, extra.pop("telephone", None), password, **extra)


class Utilisateur(AbstractBaseUser, PermissionsMixin):
    class AffichagePrix(models.TextChoices):
        TTC = "ttc", "TTC"
        HT = "ht", "HT"

    email = models.EmailField(unique=True, null=True, blank=True)
    telephone = models.CharField(
        max_length=20, unique=True, null=True, blank=True,
        help_text="Un numéro ne peut être rattaché qu'à un seul compte (CPT, règles)")
    prenom = models.CharField(max_length=150)
    nom = models.CharField(max_length=150)
    photo = models.ImageField(upload_to="comptes/photos/", null=True, blank=True)
    telephone_verifie = models.BooleanField(default=False)
    email_verifie = models.BooleanField(default=False)
    affichage_prix = models.CharField(max_length=3, choices=AffichagePrix.choices, default=AffichagePrix.TTC)

    is_active = models.BooleanField("actif", default=True)
    is_staff = models.BooleanField("personnel opérateur", default=False)
    date_joined = models.DateTimeField("inscrit le", default=timezone.now)

    # SEC-02 : blocage temporaire après N échecs
    echecs_connexion = models.PositiveSmallIntegerField(default=0)
    bloque_jusqu_au = models.DateTimeField(null=True, blank=True)
    anonymise_le = models.DateTimeField(null=True, blank=True)

    objects = GestionnaireUtilisateurs()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["prenom", "nom"]

    class Meta:
        verbose_name = "utilisateur"

    def __str__(self):
        return self.email or self.telephone or f"Utilisateur #{self.pk}"

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom}".strip()

    def get_full_name(self):
        return self.nom_complet

    def get_short_name(self):
        return self.prenom

    def est_bloque(self):
        return bool(self.bloque_jusqu_au and self.bloque_jusqu_au > timezone.now())


class CodeVerification(models.Model):
    """Codes à usage unique (SMS / WhatsApp / e-mail) : inscription, connexion, contact, actions sensibles."""

    class But(models.TextChoices):
        INSCRIPTION = "inscription", "Inscription"
        CONNEXION = "connexion", "Connexion sans mot de passe"
        REINITIALISATION = "reinitialisation", "Mot de passe oublié"
        CHANGEMENT_CONTACT = "changement_contact", "Changement de téléphone ou e-mail"
        ACTION_SENSIBLE = "action_sensible", "Action sensible (SEC-07)"
        SUIVI_COMMANDE = "suivi_commande", "Suivi de commande sans compte"

    destination = models.CharField(max_length=254, db_index=True)
    but = models.CharField(max_length=30, choices=But.choices)
    code_hash = models.CharField(max_length=64)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    cree_le = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    tentatives = models.PositiveSmallIntegerField(default=0)
    utilise = models.BooleanField(default=False)

    MAX_TENTATIVES = 5

    class Meta:
        ordering = ["-cree_le"]

    @staticmethod
    def _hash(code):
        return hashlib.sha256(f"{settings.SECRET_KEY}:{code}".encode()).hexdigest()

    @classmethod
    def generer(cls, destination, but, utilisateur=None, validite_minutes=15):
        code = f"{secrets.randbelow(1_000_000):06d}"
        cls.objects.filter(destination=destination, but=but, utilise=False).update(utilise=True)
        obj = cls.objects.create(
            destination=destination, but=but, utilisateur=utilisateur, code_hash=cls._hash(code),
            expire_le=timezone.now() + timedelta(minutes=validite_minutes),
        )
        return obj, code

    @classmethod
    def verifier(cls, destination, but, code):
        obj = cls.objects.filter(destination=destination, but=but, utilise=False).first()
        if not obj or obj.expire_le < timezone.now() or obj.tentatives >= cls.MAX_TENTATIVES:
            return False
        if secrets.compare_digest(obj.code_hash, cls._hash(str(code))):
            obj.utilise = True
            obj.save(update_fields=["utilise"])
            return True
        obj.tentatives += 1
        obj.save(update_fields=["tentatives"])
        return False


class Consentement(models.Model):
    """SEC-08 / CPT-10 : consentements séparés par finalité et canal, jamais pré-cochés, datés."""

    class Finalite(models.TextChoices):
        PROMOTIONS = "promotions", "Promotions"
        NEWSLETTER = "newsletter", "Newsletter"
        ALERTES = "alertes", "Alertes prix et stock"
        PANIER_ABANDONNE = "panier_abandonne", "Relance de panier"
        MESURE_AUDIENCE = "mesure_audience", "Mesure d'audience"

    class Canal(models.TextChoices):
        EMAIL = "email", "E-mail"
        SMS = "sms", "SMS"
        WHATSAPP = "whatsapp", "WhatsApp"
        PLATEFORME = "plateforme", "Notification sur le site"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consentements")
    finalite = models.CharField(max_length=30, choices=Finalite.choices)
    canal = models.CharField(max_length=20, choices=Canal.choices)
    accorde = models.BooleanField(default=False)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("utilisateur", "finalite", "canal")


class AcceptationDocument(models.Model):
    """CDE-11 / VKY-05 : date et version acceptées conservées."""

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="acceptations")
    document = models.ForeignKey(DocumentLegal, on_delete=models.PROTECT)
    accepte_le = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)


class Entreprise(ModeleHorodate):
    """CPT-02 : compte d'une organisation auquel sont rattachés plusieurs acheteurs."""

    class Secteur(models.TextChoices):
        ENTREPRISE = "entreprise", "Entreprise"
        ONG = "ong", "ONG"
        ADMINISTRATION = "administration", "Administration"
        ENSEIGNEMENT = "enseignement", "Établissement scolaire"
        AUTRE = "autre", "Autre"

    raison_sociale = models.CharField(max_length=255)
    forme_juridique = models.ForeignKey(FormeJuridique, null=True, blank=True, on_delete=models.SET_NULL)
    secteur = models.CharField(max_length=20, choices=Secteur.choices, default=Secteur.ENTREPRISE)
    rccm = models.CharField(max_length=100, blank=True)
    ifu = models.CharField(max_length=100, blank=True)
    regime_fiscal = models.ForeignKey(RegimeFiscal, null=True, blank=True, on_delete=models.SET_NULL)
    division_fiscale = models.ForeignKey(DivisionFiscale, null=True, blank=True, on_delete=models.SET_NULL)
    adresse_siege = models.TextField(blank=True)
    ville = models.ForeignKey(Ville, null=True, blank=True, on_delete=models.SET_NULL)
    telephone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    piece_rccm = models.FileField(upload_to="entreprises/justificatifs/", null=True, blank=True)
    piece_ifu = models.FileField(upload_to="entreprises/justificatifs/", null=True, blank=True)
    verifiee = models.BooleanField(default=False, help_text="Badge « Entreprise vérifiée »")
    # CPT-16 : circuit d'approbation au-delà d'un montant
    seuil_approbation = models.PositiveBigIntegerField(null=True, blank=True)
    # CPT-19 / PAI-05 : conditions particulières
    paiement_a_terme = models.BooleanField(default=False)
    plafond_encours = models.PositiveBigIntegerField(default=0)
    commercial_referent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="comptes_cles")

    def __str__(self):
        return self.raison_sociale


class MembreEntreprise(ModeleHorodate):
    """CPT-14 : rôles des membres d'un compte entreprise."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Administrateur"
        ACHETEUR = "acheteur", "Acheteur"
        APPROBATEUR = "approbateur", "Approbateur"
        COMPTABLE = "comptable", "Comptable"
        LECTEUR = "lecteur", "Lecteur"

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="membres")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entreprises")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.ACHETEUR)
    actif = models.BooleanField(default=True)
    plafond_mensuel = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("entreprise", "utilisateur")

    def __str__(self):
        return f"{self.utilisateur} — {self.entreprise} ({self.get_role_display()})"


class Adresse(ModeleHorodate):
    """CDE-04 : adresse adaptée au contexte burkinabè (repère obligatoire, rue facultative)."""

    class Type(models.TextChoices):
        LIVRAISON = "livraison", "Livraison"
        FACTURATION = "facturation", "Facturation"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="adresses")
    entreprise = models.ForeignKey(Entreprise, null=True, blank=True, on_delete=models.CASCADE, related_name="adresses")
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.LIVRAISON)
    libelle = models.CharField(max_length=100, blank=True, help_text="Ex. « Bureau », « Maison »")
    destinataire = models.CharField(max_length=255)
    telephone = models.CharField(max_length=20)
    telephone_secondaire = models.CharField(max_length=20, blank=True)
    ville = models.ForeignKey(Ville, on_delete=models.PROTECT)
    quartier = models.ForeignKey(Quartier, null=True, blank=True, on_delete=models.SET_NULL)
    quartier_libre = models.CharField(max_length=150, blank=True)
    repere = models.CharField(max_length=500, help_text="Ex. « derrière la pharmacie X, portail bleu »")
    rue = models.CharField(max_length=255, blank=True)
    numero = models.CharField(max_length=50, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    consignes = models.TextField(blank=True)
    par_defaut = models.BooleanField(default=False)

    class Meta:
        ordering = ["-par_defaut", "-modifie_le"]

    def __str__(self):
        return f"{self.libelle or self.destinataire} — {self.ville}"

    def instantane(self):
        """Copie figée stockée sur la commande (l'adresse peut changer ensuite)."""
        return {
            "destinataire": self.destinataire,
            "telephone": self.telephone,
            "telephone_secondaire": self.telephone_secondaire,
            "ville_id": self.ville_id,
            "ville": self.ville.nom,
            "quartier": self.quartier.nom if self.quartier_id else self.quartier_libre,
            "repere": self.repere,
            "rue": self.rue,
            "numero": self.numero,
            "latitude": str(self.latitude) if self.latitude is not None else None,
            "longitude": str(self.longitude) if self.longitude is not None else None,
            "consignes": self.consignes,
        }


class DemandeDonnees(ModeleHorodate):
    """ADM-USR-07 / CPT-13 : demande d'exercice des droits sur les données personnelles (loi n° 001-2021/AN)."""

    class Type(models.TextChoices):
        ACCES = "acces", "Accès (copie des données)"
        RECTIFICATION = "rectification", "Rectification"
        SUPPRESSION = "suppression", "Suppression du compte"
        OPPOSITION = "opposition", "Opposition (prospection, traitements)"

    class Statut(models.TextChoices):
        RECUE = "recue", "Reçue"
        EN_COURS = "en_cours", "En cours"
        TRAITEE = "traitee", "Traitée"
        REFUSEE = "refusee", "Refusée"

    STATUTS_OUVERTS = (Statut.RECUE, Statut.EN_COURS)

    numero = models.CharField(max_length=30, unique=True)
    type = models.CharField(max_length=20, choices=Type.choices)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="demandes_donnees")
    contact = models.CharField(max_length=254, blank=True, help_text="Coordonnées au moment de la demande")
    message = models.TextField(blank=True)
    canal = models.CharField(max_length=20, default="espace_client",
                             choices=[("espace_client", "Espace client"), ("email", "E-mail"), ("telephone", "Téléphone"),
                                      ("courrier", "Courrier"), ("guichet", "Guichet")])
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.RECUE, db_index=True)
    echeance = models.DateField(help_text="Date limite de réponse (délai légal paramétrable)")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reponse = models.TextField(blank=True, help_text="Réponse communiquée à la personne (motif obligatoire si refus)")
    traitee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["echeance", "-cree_le"]
        verbose_name = "demande sur les données personnelles"

    def __str__(self):
        return self.numero
