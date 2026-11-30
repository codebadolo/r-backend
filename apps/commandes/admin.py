from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import Commande, Facture, HistoriqueStatut, LigneCommande, SousCommande


class SousCommandeInline(TabularInline):
    model = SousCommande
    extra = 0
    fields = ("numero", "vendeur", "statut", "total_ttc", "commission_montant")
    readonly_fields = fields
    can_delete = False
    show_change_link = True


@admin.register(Commande)
class CommandeAdmin(ModelAdmin):
    list_display = ("numero", "acheteur", "total_ttc", "moyen_paiement", "statut_paiement", "cree_le")
    list_filter = ("statut_paiement", "moyen_paiement")
    search_fields = ("numero", "acheteur__email", "acheteur__telephone")
    readonly_fields = [f.name for f in Commande._meta.fields]
    inlines = [SousCommandeInline]


class LigneInline(TabularInline):
    model = LigneCommande
    extra = 0
    can_delete = False
    readonly_fields = ("titre", "quantite", "quantite_refusee", "prix_unitaire_ht", "taux_tva", "total_ttc")
    fields = readonly_fields


class HistoriqueInline(TabularInline):
    model = HistoriqueStatut
    extra = 0
    can_delete = False
    readonly_fields = ("de", "vers", "auteur", "motif", "date")


@admin.register(SousCommande)
class SousCommandeAdmin(ModelAdmin):
    """Lecture seule : les changements de statut passent par l'API (cycle de vie 6.1)."""

    list_display = ("numero", "vendeur", "statut", "total_ttc", "echeance_acceptation", "cree_le")
    list_filter = ("statut", "vendeur")
    search_fields = ("numero",)
    readonly_fields = [f.name for f in SousCommande._meta.fields]
    inlines = [LigneInline, HistoriqueInline]


@admin.register(Facture)
class FactureAdmin(ModelAdmin):
    list_display = ("numero", "type", "emetteur_vendeur", "total_ttc", "certification", "emise_le")
    list_filter = ("type", "certification")
    search_fields = ("numero",)
    readonly_fields = [f.name for f in Facture._meta.fields]

    def has_delete_permission(self, request, obj=None):
        return False
