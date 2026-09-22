from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Delivery


@admin.register(Delivery)
class DeliveryAdmin(ModelAdmin):
    list_display = ('id', 'order', 'mode', 'status', 'cost', 'estimated_date')
    list_filter = ('status', 'mode')
    search_fields = ('order__id',)
    autocomplete_fields = ['order']
