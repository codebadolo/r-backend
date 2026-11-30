from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import CycleReversement, DerogationCommission, Ecriture, Reversement, TauxCommission


@admin.register(Ecriture)
class EcritureAdmin(ModelAdmin):
    list_display = ("date", "vendeur", "type", "libelle", "montant", "etat")
    list_filter = ("type", "etat", "vendeur")
    search_fields = ("libelle", "sous_commande__numero")
    readonly_fields = [f.name for f in Ecriture._meta.fields]

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TauxCommission)
class TauxCommissionAdmin(ModelAdmin):
    list_display = ("categorie", "taux", "date_effet")


admin.site.register(DerogationCommission, ModelAdmin)
admin.site.register(CycleReversement, ModelAdmin)
admin.site.register(Reversement, ModelAdmin)
