"""Socle : modèles abstraits, référentiels (ADM-PAR « Référentiels »), paramètres, audit."""
from django.conf import settings
from django.db import models


class ModeleHorodate(models.Model):
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# ---------------------------------------------------------------------------
# Paramètres de la plateforme (ADM-PAR) : valeurs modifiables sans développement
# ---------------------------------------------------------------------------
class Parametre(ModeleHorodate):
    cle = models.CharField(max_length=100, unique=True)
    valeur = models.JSONField()
    groupe = models.CharField(max_length=50, blank=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["groupe", "cle"]
        verbose_name = "paramètre"

    def __str__(self):
        return f"{self.cle} = {self.valeur}"


# ---------------------------------------------------------------------------
# Référentiels géographiques (ADM-LOG-01) et administratifs
# ---------------------------------------------------------------------------
class Pays(models.Model):
    nom = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=2, unique=True)

    class Meta:
        ordering = ["nom"]
        verbose_name_plural = "pays"

    def __str__(self):
        return self.nom


class ZoneTarifaire(models.Model):
    nom = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name = "zone tarifaire"

    def __str__(self):
        return self.nom


class Ville(models.Model):
    nom = models.CharField(max_length=150)
    pays = models.ForeignKey(Pays, on_delete=models.PROTECT, related_name="villes")
    zone = models.ForeignKey(ZoneTarifaire, null=True, blank=True, on_delete=models.SET_NULL, related_name="villes")
    active = models.BooleanField(default=True, help_text="Livraison ouverte dans cette ville")
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "nom"]
        unique_together = ("nom", "pays")

    def __str__(self):
        return self.nom


class Quartier(models.Model):
    ville = models.ForeignKey(Ville, on_delete=models.CASCADE, related_name="quartiers")
    nom = models.CharField(max_length=150)
    zone = models.ForeignKey(ZoneTarifaire, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["nom"]
        unique_together = ("ville", "nom")

    def __str__(self):
        return f"{self.nom} ({self.ville})"


class JourFerie(models.Model):
    """ADM-LOG-07 : jours fériés et fermetures, utilisés dans tous les calculs de délais."""

    date = models.DateField(unique=True)
    libelle = models.CharField(max_length=150)

    class Meta:
        ordering = ["date"]
        verbose_name = "jour férié"

    def __str__(self):
        return f"{self.date} — {self.libelle}"


class FormeJuridique(models.Model):
    nom = models.CharField(max_length=150, unique=True)

    def __str__(self):
        return self.nom


class RegimeFiscal(models.Model):
    nom = models.CharField(max_length=150, unique=True)

    class Meta:
        verbose_name = "régime fiscal"
        verbose_name_plural = "régimes fiscaux"

    def __str__(self):
        return self.nom


class DivisionFiscale(models.Model):
    nom = models.CharField(max_length=150, unique=True)

    def __str__(self):
        return self.nom


class Motif(models.Model):
    """Motifs paramétrables (refus, annulation, réclamation, litige…)."""

    class Usage(models.TextChoices):
        REFUS_COMMANDE = "refus_commande", "Refus de sous-commande"
        ANNULATION = "annulation", "Annulation"
        RECLAMATION = "reclamation", "Réclamation"
        REFUS_DEVIS = "refus_devis", "Refus de devis"
        REFUS_CONTENU = "refus_contenu", "Refus de contenu (modération)"
        ECHEC_LIVRAISON = "echec_livraison", "Échec de livraison"

    usage = models.CharField(max_length=30, choices=Usage.choices)
    code = models.SlugField(max_length=50)
    libelle = models.CharField(max_length=255)
    actif = models.BooleanField(default=True)

    class Meta:
        unique_together = ("usage", "code")
        ordering = ["usage", "libelle"]

    def __str__(self):
        return self.libelle


class DocumentLegal(ModeleHorodate):
    """AID-06 / ADM-PAR « Contenus légaux » : chaque version est datée et archivée."""

    class Type(models.TextChoices):
        CGV = "cgv", "Conditions générales de vente"
        CGU = "cgu", "Conditions générales d'utilisation"
        CGV_VENDEURS = "cgv_vendeurs", "Conditions générales vendeurs"
        CHARTE_QUALITE = "charte_qualite", "Charte qualité vendeurs"
        GRILLE_COMMISSIONS = "grille_commissions", "Grille de commissions"
        CONFIDENTIALITE = "confidentialite", "Politique de confidentialité"
        COOKIES = "cookies", "Politique des cookies"
        MENTIONS = "mentions", "Mentions légales"

    type = models.CharField(max_length=30, choices=Type.choices)
    version = models.CharField(max_length=20)
    contenu = models.TextField()
    en_vigueur_le = models.DateTimeField()

    class Meta:
        unique_together = ("type", "version")
        ordering = ["type", "-en_vigueur_le"]
        verbose_name = "document légal"

    def __str__(self):
        return f"{self.get_type_display()} v{self.version}"


# ---------------------------------------------------------------------------
# Journal d'audit (ADM-USR-06) : non modifiable
# ---------------------------------------------------------------------------
class JournalAudit(models.Model):
    date = models.DateTimeField(auto_now_add=True, db_index=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=100, db_index=True)
    objet_type = models.CharField(max_length=100, blank=True)
    objet_id = models.CharField(max_length=64, blank=True)
    motif = models.TextField(blank=True)
    donnees = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "entrée du journal d'audit"
        verbose_name_plural = "journal d'audit"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("Le journal d'audit n'est pas modifiable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Le journal d'audit n'est pas modifiable.")

    def __str__(self):
        return f"{self.date:%d/%m/%Y %H:%M} {self.action} {self.objet_type}#{self.objet_id}"


class Sequence(models.Model):
    """Compteurs sans trou (numéros de commande, factures par émetteur — ADM-FAC-02)."""

    cle = models.CharField(max_length=100, unique=True)
    valeur = models.PositiveBigIntegerField(default=0)

    def __str__(self):
        return f"{self.cle}: {self.valeur}"
