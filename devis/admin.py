from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import Quote, QuoteItem


class QuoteItemInline(TabularInline):
    model = QuoteItem
    extra = 0
    autocomplete_fields = ['product']


@admin.register(Quote)
class QuoteAdmin(ModelAdmin):
    list_display = ('id', 'user', 'status', 'created_at')
    list_filter = ('status',)
    search_fields = ('user__email', 'id')
    autocomplete_fields = ['user', 'order']
    inlines = [QuoteItemInline]
