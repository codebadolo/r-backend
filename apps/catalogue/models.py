"""
Référentiel du catalogue (ADM-REF) et fiches produit (FIC).

Principe clé (VOF) : une fiche produit est UNIQUE pour un produit donné et commune à tous les
vendeurs ; chaque vendeur y ajoute son offre (apps.offres.Offre). Le prix n'est donc pas ici.
"""
from django.conf import settings
from django.db import models
from django.utils.text import slugify

from apps.core.models import ModeleHorodate


def slug_unique(instance, valeur, champ="slug", max_length=240):
    base = slugify(valeur)[:max_length] or "element"
    slug, i = base, 2
    modele = type(instance)
    while modele.objects.filter(**{champ: slug}).exclude(pk=instance.pk).exists():
        slug, i = f"{base}-{i}", i + 1
    return slug


class Etat(models.TextChoices):
    NEUF = "neuf", "Neuf"
    RECONDITIONNE_A = "recond_a", "Reconditionné grade A"
    RECONDITIONNE_B = "recond_b", "Reconditionné grade B"
    RECONDITIONNE_C = "recond_c", "Reconditionné grade C"
    OCCASION = "occasion", "Occasion"


class TypeProduit(ModeleHorodate):
    """ADM-REF-02 : définit les caractéristiques d'une famille de produits."""

    nom = models.CharField(max_length=150, unique=True)
    modele_titre = models.CharField(
        max_length=500, blank=True,
        help_text="ADM-REF-05 : ex. « {marque} {gamme} {modele} {processeur} {memoire} »")

    class Meta:
        ordering = ["nom"]
        verbose_name = "type de produit"

    def __str__(self):
        return self.nom


class Caracteristique(models.Model):
    """ADM-REF-03."""

    class Format(models.TextChoices):
        TEXTE = "texte", "Texte"
        NOMBRE = "nombre", "Nombre avec unité"
        BOOLEEN = "booleen", "Oui / non"
        LISTE = "liste", "Liste de valeurs"
        LISTE_MULTIPLE = "liste_multiple", "Liste multiple"

    class TypeFiltre(models.TextChoices):
        CASES = "cases", "Cases à cocher"
        CURSEUR = "curseur", "Curseur numérique"
        OUI_NON = "oui_non", "Oui / non"

    type_produit = models.ForeignKey(TypeProduit, on_delete=models.CASCADE, related_name="caracteristiques")
    nom = models.CharField(max_length=150)
    code = models.SlugField(max_length=100)
    groupe = models.CharField(max_length=100, default="Généralités", help_text="Généralités, Performances, Connectivité…")
    format = models.CharField(max_length=20, choices=Format.choices, default=Format.TEXTE)
    unite = models.CharField(max_length=20, blank=True, help_text="W, VA, Go, mm, kg…")
    obligatoire = models.BooleanField(default=False)
    filtrable = models.BooleanField(default=False)
    type_filtre = models.CharField(max_length=20, choices=TypeFiltre.choices, blank=True)
    sur_carte = models.BooleanField(default=False, help_text="Affichée sur la carte produit (LIS-10)")
    ordre = models.PositiveIntegerField(default=0)
    aide = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["type_produit", "groupe", "ordre", "nom"]
        unique_together = ("type_produit", "code")

    def __str__(self):
        return f"{self.type_produit} › {self.nom}"


class ValeurAutorisee(models.Model):
    """ADM-REF-04 : valeurs normalisées des listes ; `variantes` sert à la fusion (« 8Go », « 8 GB »)."""

    caracteristique = models.ForeignKey(Caracteristique, on_delete=models.CASCADE, related_name="valeurs_autorisees")
    valeur = models.CharField(max_length=150)
    variantes = models.JSONField(default=list, blank=True)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "valeur"]
        unique_together = ("caracteristique", "valeur")

    def __str__(self):
        return self.valeur


class Categorie(ModeleHorodate):
    """ADM-REF-01 : famille › catégorie › sous-catégorie."""

    nom = models.CharField(max_length=150)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="enfants")
    type_produit = models.ForeignKey(TypeProduit, null=True, blank=True, on_delete=models.SET_NULL, related_name="categories")
    image = models.ImageField(upload_to="catalogue/categories/", null=True, blank=True)
    icone = models.CharField(max_length=100, blank=True)
    chemin_boutique = models.CharField(
        max_length=255, blank=True,
        help_text="Chemin du nœud dans le méga-menu de la boutique (ex. reseau/wi-fi/points-d-acces). "
                  "Vide = chemin construit à partir des slugs.")
    texte_intro = models.TextField(blank=True)
    texte_bas_page = models.TextField(blank=True)
    seo_titre = models.CharField(max_length=255, blank=True)
    seo_description = models.CharField(max_length=500, blank=True)
    ordre = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    reglementee = models.BooleanField(default=False)
    taux_commission_defaut = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    etats_autorises = models.JSONField(default=list, blank=True, help_text="Vide = neuf uniquement")

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = "catégorie"

    def __str__(self):
        return self.nom

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slug_unique(self, self.nom)
        super().save(*args, **kwargs)

    @property
    def niveau(self):
        n, p = 1, self.parent
        while p is not None:
            n, p = n + 1, p.parent
        return n

    def ancetres(self):
        chaine, p = [], self.parent
        while p is not None:
            chaine.insert(0, p)
            p = p.parent
        return chaine

    def descendants_ids(self):
        ids, a_traiter = [self.pk], [self.pk]
        while a_traiter:
            enfants = list(Categorie.objects.filter(parent_id__in=a_traiter).values_list("pk", flat=True))
            ids += enfants
            a_traiter = enfants
        return ids

    def etats_permis(self):
        return self.etats_autorises or [Etat.NEUF]

    def type_effectif(self):
        c = self
        while c is not None:
            if c.type_produit_id:
                return c.type_produit
            c = c.parent
        return None


class Marque(ModeleHorodate):
    """ADM-REF-06."""

    nom = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    logo = models.ImageField(upload_to="catalogue/marques/", null=True, blank=True)
    description = models.TextField(blank=True)
    site_officiel = models.URLField(blank=True)
    pays = models.CharField(max_length=100, blank=True)
    page_active = models.BooleanField(default=True)
    recommandee = models.BooleanField(default=False, help_text="ACC-05 : marques recommandées")
    ordre = models.PositiveIntegerField(default=0)
    distributeurs_agrees = models.ManyToManyField("vendeurs.Vendeur", blank=True, related_name="marques_agreees")

    class Meta:
        ordering = ["ordre", "nom"]

    def __str__(self):
        return self.nom

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slug_unique(self, self.nom)
        super().save(*args, **kwargs)


class Produit(ModeleHorodate):
    """Fiche produit (FIC, ADM-REF-07/08)."""

    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        MODERATION = "moderation", "En attente de modération"
        PUBLIEE = "publiee", "Publiée"
        REFUSEE = "refusee", "Refusée"
        DESACTIVEE = "desactivee", "Désactivée"
        FUSIONNEE = "fusionnee", "Fusionnée"

    titre = models.CharField(max_length=500)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    sku = models.CharField(max_length=30, unique=True, blank=True, help_text="SKU RohStore attribué automatiquement")
    marque = models.ForeignKey(Marque, on_delete=models.PROTECT, related_name="produits")
    categorie = models.ForeignKey(Categorie, on_delete=models.PROTECT, related_name="produits")
    reference_fabricant = models.CharField(max_length=100, db_index=True, help_text="Part number, ex. USW-PRO-24")
    gamme = models.CharField(max_length=150, blank=True)
    modele = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    points_forts = models.JSONField(default=list, blank=True, help_text="FIC-04 : 3 à 6 points courts")
    mots_cles = models.CharField(max_length=500, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.BROUILLON, db_index=True)
    motif_refus = models.TextField(blank=True)
    cree_par_vendeur = models.ForeignKey(
        "vendeurs.Vendeur", null=True, blank=True, on_delete=models.SET_NULL, related_name="fiches_creees")
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    fusionnee_dans = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Logistique / sécurité (FIC-27, VLV-06)
    poids_kg = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    longueur_mm = models.PositiveIntegerField(null=True, blank=True)
    largeur_mm = models.PositiveIntegerField(null=True, blank=True)
    hauteur_mm = models.PositiveIntegerField(null=True, blank=True)
    fabricant_infos = models.JSONField(default=dict, blank=True)
    consignes_securite = models.TextField(blank=True)
    seo_titre = models.CharField(max_length=255, blank=True)
    seo_description = models.CharField(max_length=500, blank=True)
    texte_recherche = models.TextField(blank=True, editable=False)
    # Dénormalisé (mis à jour par avis)
    note_moyenne = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    nb_avis = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-cree_le"]
        indexes = [models.Index(fields=["marque", "reference_fabricant"])]

    def __str__(self):
        return self.titre

    def save(self, *args, **kwargs):
        from .recherche import texte_indexe

        if not self.slug:
            self.slug = slug_unique(self, f"{self.marque.nom} {self.titre}" if self.marque_id else self.titre)
        self.texte_recherche = texte_indexe(self)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"texte_recherche"}
        super().save(*args, **kwargs)
        if not self.sku:
            self.sku = f"RS{self.pk:08d}"
            self.texte_recherche = texte_indexe(self)
            super().save(update_fields=["sku", "texte_recherche"])

    def reindexer(self):
        from .recherche import texte_indexe

        Produit.objects.filter(pk=self.pk).update(texte_recherche=texte_indexe(self))

    @property
    def image_principale(self):
        img = self.images.order_by("-principale", "ordre").first()
        return img.image if img else None


class CodeEAN(models.Model):
    """EAN : plusieurs possibles par fiche, unique sur tout le catalogue (contrôle de doublon VOF-05)."""

    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="eans")
    code = models.CharField(max_length=14, unique=True)

    def __str__(self):
        return self.code


class ValeurCaracteristique(models.Model):
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="caracteristiques")
    caracteristique = models.ForeignKey(Caracteristique, on_delete=models.CASCADE, related_name="valeurs")
    valeur_texte = models.CharField(max_length=500, blank=True)
    valeur_nombre = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    valeur_booleen = models.BooleanField(null=True, blank=True)
    valeurs_liste = models.ManyToManyField(ValeurAutorisee, blank=True)

    class Meta:
        unique_together = ("produit", "caracteristique")

    def valeur_affichee(self):
        f = self.caracteristique.format
        if f == Caracteristique.Format.NOMBRE and self.valeur_nombre is not None:
            n = f"{self.valeur_nombre.normalize():f}".replace(".", ",")  # notation française : 38,69
            return f"{n} {self.caracteristique.unite}".strip()
        if f == Caracteristique.Format.BOOLEEN:
            return {True: "Oui", False: "Non"}.get(self.valeur_booleen, "")
        if f in (Caracteristique.Format.LISTE, Caracteristique.Format.LISTE_MULTIPLE):
            return ", ".join(v.valeur for v in self.valeurs_liste.all())
        return self.valeur_texte


class ImageProduit(models.Model):
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="catalogue/produits/")
    texte_alternatif = models.CharField(max_length=255, blank=True)
    principale = models.BooleanField(default=False)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-principale", "ordre"]


class VideoProduit(models.Model):
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="videos")
    titre = models.CharField(max_length=255)
    url = models.URLField()
    ordre = models.PositiveIntegerField(default=0)


class DocumentProduit(models.Model):
    """FIC-22 : fiche technique, manuel, certificat… (PDF)."""

    class Type(models.TextChoices):
        FICHE_TECHNIQUE = "fiche_technique", "Fiche technique"
        MANUEL = "manuel", "Manuel"
        GUIDE = "guide", "Guide de démarrage"
        CERTIFICAT = "certificat", "Certificat"
        CONFORMITE = "conformite", "Déclaration de conformité"
        AUTRE = "autre", "Autre"

    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=30, choices=Type.choices)
    nom = models.CharField(max_length=255)
    langue = models.CharField(max_length=10, default="fr")
    fichier = models.FileField(upload_to="catalogue/documents/")


class ProduitLie(models.Model):
    """FIC-28/29 et FIC-14 : accessoires, substituts, produit remplaçant en fin de série."""

    class Type(models.TextChoices):
        ACCESSOIRE = "accessoire", "Accessoire"
        SUBSTITUT = "substitut", "Substitut"
        REMPLACANT = "remplacant", "Remplaçant"

    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="liens")
    lie = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="+")
    type = models.CharField(max_length=20, choices=Type.choices)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("produit", "lie", "type")


class HistoriqueProduit(models.Model):
    """ADM-REF-07 : historique des modifications avec auteur."""

    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="historique")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=50)
    changements = models.JSONField(default=dict)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]


# ----------------------------------------------------------------- Recherche (RCH, ADM-REF-13/14)
class Synonyme(models.Model):
    """RCH-04 : « switch » = « commutateur »."""

    termes = models.CharField(max_length=500, help_text="Termes équivalents séparés par des virgules")

    def liste(self):
        return [t.strip().lower() for t in self.termes.split(",") if t.strip()]

    def __str__(self):
        return self.termes


class RedirectionRecherche(models.Model):
    """RCH-07 : mot-clé → page."""

    mot_cle = models.CharField(max_length=150, unique=True)
    url = models.CharField(max_length=500)


class RechercheSansResultat(models.Model):
    terme = models.CharField(max_length=255, unique=True)
    nombre = models.PositiveIntegerField(default=1)
    derniere = models.DateTimeField(auto_now=True)


class TermeInterdit(models.Model):
    """ADM-REF-13 : produits interdits — blocage automatique des fiches et offres."""

    terme = models.CharField(max_length=150, unique=True)

    def __str__(self):
        return self.terme


class AlerteProduit(models.Model):
    """FIC-13 / FAV-05 : m'alerter du retour en stock ou d'une baisse de prix."""

    class Type(models.TextChoices):
        RETOUR_STOCK = "retour_stock", "Retour en stock"
        BAISSE_PRIX = "baisse_prix", "Baisse de prix"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alertes_produit")
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="alertes")
    type = models.CharField(max_length=20, choices=Type.choices)
    prix_reference = models.PositiveBigIntegerField(null=True, blank=True)
    active = models.BooleanField(default=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("utilisateur", "produit", "type")


class Favori(models.Model):
    """FAV-01."""

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favoris")
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("utilisateur", "produit")
