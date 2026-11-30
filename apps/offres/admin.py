from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import HistoriquePrix, MouvementStock, Offre, PrixDegressif, Stock


class PalierInline(TabularInline):
    model = PrixDegressif
    extra = 0


class StockInline(TabularInline):
    model = Stock
    extra = 0
    readonly_fields = ("quantite_reservee",)


@admin.register(Offre)
class OffreAdmin(ModelAdmin):
    list_display = ("produit", "vendeur", "etat", "prix_ht", "taux_tva", "statut", "modifie_le")
    list_filter = ("statut", "etat", "vendeur")
    search_fields = ("produit__titre", "vendeur__nom_commercial", "reference_vendeur")
    autocomplete_fields = ["produit", "vendeur"]
    inlines = [PalierInline, StockInline]


@admin.register(MouvementStock)
class MouvementStockAdmin(ModelAdmin):
    list_display = ("date", "stock", "type", "quantite", "reference", "auteur")
    list_filter = ("type",)

    def has_change_permission(self, request, obj=None):
        return False


admin.site.register(HistoriquePrix, ModelAdmin)
