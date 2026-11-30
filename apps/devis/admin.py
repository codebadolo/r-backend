from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import DemandeDevis, Devis, LigneDemande, LigneDevis


class LigneDemandeInline(TabularInline):
    model = LigneDemande
    extra = 0


@admin.register(DemandeDevis)
class DemandeDevisAdmin(ModelAdmin):
    list_display = ("numero", "acheteur", "nom", "statut", "envoyee_le", "commercial")
    list_filter = ("statut", "confier_rohstore")
    search_fields = ("numero", "nom", "acheteur__email")
    inlines = [LigneDemandeInline]


class LigneDevisInline(TabularInline):
    model = LigneDevis
    extra = 0


@admin.register(Devis)
class DevisAdmin(ModelAdmin):
    list_display = ("demande", "vendeur", "version", "statut", "valide_jusqu_au")
    list_filter = ("statut",)
    inlines = [LigneDevisInline]
