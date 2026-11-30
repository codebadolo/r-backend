from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import CodePromo, Promotion, UtilisationCode


@admin.register(Promotion)
class PromotionAdmin(ModelAdmin):
    list_display = ("nom", "vendeur", "type_remise", "valeur", "debut", "fin", "financeur", "active")
    list_filter = ("active", "vente_flash", "financeur")
    filter_horizontal = ("offres", "produits", "categories", "marques", "vendeurs_cibles")


@admin.register(CodePromo)
class CodePromoAdmin(ModelAdmin):
    list_display = ("code", "vendeur", "type_remise", "valeur", "debut", "fin", "active")


admin.site.register(UtilisationCode, ModelAdmin)
