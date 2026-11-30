from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from . import models


@admin.register(models.Parametre)
class ParametreAdmin(ModelAdmin):
    list_display = ("cle", "valeur", "groupe", "modifie_le")
    list_filter = ("groupe",)
    search_fields = ("cle", "description")


class QuartierInline(TabularInline):
    model = models.Quartier
    extra = 0


@admin.register(models.Ville)
class VilleAdmin(ModelAdmin):
    list_display = ("nom", "pays", "zone", "active", "ordre")
    list_filter = ("active", "zone", "pays")
    search_fields = ("nom",)
    inlines = [QuartierInline]


@admin.register(models.Quartier)
class QuartierAdmin(ModelAdmin):
    list_display = ("nom", "ville", "zone")
    list_filter = ("ville",)
    search_fields = ("nom", "ville__nom")


for m in (models.Pays, models.ZoneTarifaire, models.FormeJuridique, models.RegimeFiscal,
          models.DivisionFiscale, models.JourFerie):
    admin.site.register(m, ModelAdmin)


@admin.register(models.Motif)
class MotifAdmin(ModelAdmin):
    list_display = ("libelle", "usage", "code", "actif")
    list_filter = ("usage", "actif")


@admin.register(models.DocumentLegal)
class DocumentLegalAdmin(ModelAdmin):
    list_display = ("type", "version", "en_vigueur_le")
    list_filter = ("type",)


@admin.register(models.JournalAudit)
class JournalAuditAdmin(ModelAdmin):
    list_display = ("date", "auteur", "action", "objet_type", "objet_id")
    list_filter = ("action",)
    search_fields = ("action", "objet_id", "auteur__email")
    readonly_fields = [f.name for f in models.JournalAudit._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
