from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import (
    AlerteProduit, Caracteristique, Categorie, CodeEAN, DocumentProduit, Favori, ImageProduit, Marque, Produit,
    ProduitLie, RechercheSansResultat, RedirectionRecherche, Synonyme, TermeInterdit, TypeProduit, ValeurAutorisee,
    ValeurCaracteristique, VideoProduit,
)


class ValeurAutoriseeInline(TabularInline):
    model = ValeurAutorisee
    extra = 0


@admin.register(Caracteristique)
class CaracteristiqueAdmin(ModelAdmin):
    list_display = ("nom", "type_produit", "groupe", "format", "unite", "obligatoire", "filtrable", "sur_carte", "ordre")
    list_filter = ("type_produit", "format", "filtrable")
    search_fields = ("nom", "code")
    inlines = [ValeurAutoriseeInline]


class CaracteristiqueInline(TabularInline):
    model = Caracteristique
    extra = 0
    fields = ("nom", "code", "groupe", "format", "unite", "obligatoire", "filtrable", "sur_carte", "ordre")


@admin.register(TypeProduit)
class TypeProduitAdmin(ModelAdmin):
    list_display = ("nom",)
    search_fields = ("nom",)
    inlines = [CaracteristiqueInline]


@admin.register(Categorie)
class CategorieAdmin(ModelAdmin):
    list_display = ("nom", "parent", "type_produit", "ordre", "active", "reglementee", "taux_commission_defaut")
    list_filter = ("active", "reglementee", "parent")
    search_fields = ("nom",)
    prepopulated_fields = {"slug": ("nom",)}


@admin.register(Marque)
class MarqueAdmin(ModelAdmin):
    list_display = ("nom", "pays", "recommandee", "page_active", "ordre")
    list_filter = ("recommandee", "page_active")
    search_fields = ("nom",)
    filter_horizontal = ("distributeurs_agrees",)


class EANInline(TabularInline):
    model = CodeEAN
    extra = 0


class ImageInline(TabularInline):
    model = ImageProduit
    extra = 0


class DocumentInline(TabularInline):
    model = DocumentProduit
    extra = 0


class ValeurInline(TabularInline):
    model = ValeurCaracteristique
    extra = 0
    autocomplete_fields = ["caracteristique"]
    filter_horizontal = ("valeurs_liste",)


@admin.register(Produit)
class ProduitAdmin(ModelAdmin):
    list_display = ("titre", "sku", "marque", "reference_fabricant", "categorie", "statut", "cree_par_vendeur", "cree_le")
    list_filter = ("statut", "marque", "categorie")
    search_fields = ("titre", "sku", "reference_fabricant", "eans__code")
    readonly_fields = ("sku", "note_moyenne", "nb_avis")
    autocomplete_fields = ["marque", "categorie"]
    inlines = [EANInline, ValeurInline, ImageInline, DocumentInline]


for m in (ProduitLie, VideoProduit, Synonyme, RedirectionRecherche, TermeInterdit, RechercheSansResultat,
          AlerteProduit, Favori):
    admin.site.register(m, ModelAdmin)
