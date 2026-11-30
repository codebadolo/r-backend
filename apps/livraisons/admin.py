from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import Livreur, ModeLivraison, PointRelais, TentativeLivraison, TrancheTarif, Transporteur


class TrancheInline(TabularInline):
    model = TrancheTarif
    extra = 0


@admin.register(ModeLivraison)
class ModeLivraisonAdmin(ModelAdmin):
    list_display = ("__str__", "type", "type_tarif", "tarif_fixe", "gratuit_a_partir_de", "delai_jours", "actif")
    list_filter = ("type", "actif")
    filter_horizontal = ("villes", "quartiers_exclus")
    inlines = [TrancheInline]


@admin.register(PointRelais)
class PointRelaisAdmin(ModelAdmin):
    list_display = ("nom", "ville", "telephone", "actif")
    list_filter = ("ville", "actif")


for m in (Transporteur, Livreur, TentativeLivraison):
    admin.site.register(m, ModelAdmin)
