from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import LignePanier, Panier


class LigneInline(TabularInline):
    model = LignePanier
    extra = 0


@admin.register(Panier)
class PanierAdmin(ModelAdmin):
    list_display = ("__str__", "ville", "modifie_le")
    inlines = [LigneInline]
