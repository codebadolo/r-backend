from django.contrib import admin
from unfold.admin import ModelAdmin, StackedInline, TabularInline

from .models import (
    AvertissementVendeur, Candidature, CompteReversement, DocumentVendeur, Entrepot, IncidentQualite, MembreVendeur,
    Vendeur,
)


class MembreInline(TabularInline):
    model = MembreVendeur
    extra = 0
    autocomplete_fields = ["utilisateur"]


class DocumentInline(TabularInline):
    model = DocumentVendeur
    extra = 0


class CompteInline(TabularInline):
    model = CompteReversement
    extra = 0
    fk_name = "vendeur"
    exclude = ["valide_par"]


class CandidatureInline(StackedInline):
    model = Candidature
    extra = 0


@admin.register(Vendeur)
class VendeurAdmin(ModelAdmin):
    list_display = ("nom_commercial", "statut", "ville", "rccm", "ifu", "nb_ventes", "note_moyenne", "cree_le")
    list_filter = ("statut", "ville", "est_operateur", "assujetti_tva")
    search_fields = ("nom_commercial", "raison_sociale", "rccm", "ifu")
    filter_horizontal = ("categories_autorisees",)
    inlines = [CandidatureInline, MembreInline, DocumentInline, CompteInline]


@admin.register(Entrepot)
class EntrepotAdmin(ModelAdmin):
    list_display = ("nom", "vendeur", "ville", "par_defaut", "actif")
    list_filter = ("ville", "actif")
    search_fields = ("nom", "vendeur__nom_commercial")


@admin.register(Candidature)
class CandidatureAdmin(ModelAdmin):
    list_display = ("vendeur", "statut", "envoyee_le", "examinateur", "decide_le")
    list_filter = ("statut",)


admin.site.register(AvertissementVendeur, ModelAdmin)
admin.site.register(IncidentQualite, ModelAdmin)
