from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Review


@admin.action(description="Approuver les avis sélectionnés")
def approve_reviews(modeladmin, request, queryset):
    queryset.update(is_approved=True)


@admin.register(Review)
class ReviewAdmin(ModelAdmin):
    list_display = ('product', 'user', 'rating', 'is_approved', 'created_at')
    list_filter = ('is_approved', 'rating')
    search_fields = ('product__name', 'user__email')
    autocomplete_fields = ['product', 'user']
    actions = [approve_reviews]
