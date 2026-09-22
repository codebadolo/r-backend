from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Promotion


@admin.register(Promotion)
class PromotionAdmin(ModelAdmin):
    list_display = ('name', 'discount_percent', 'category', 'product', 'min_quantity', 'client_type', 'is_active')
    list_filter = ('is_active', 'client_type')
    search_fields = ('name',)
    autocomplete_fields = ['category', 'product']
