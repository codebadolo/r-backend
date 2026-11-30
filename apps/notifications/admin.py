from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import EnvoiMessage, ModeleMessage, Notification


@admin.register(ModeleMessage)
class ModeleMessageAdmin(ModelAdmin):
    list_display = ("evenement", "canal", "actif")
    list_filter = ("canal", "actif")
    search_fields = ("evenement", "texte")


@admin.register(EnvoiMessage)
class EnvoiMessageAdmin(ModelAdmin):
    list_display = ("cree_le", "evenement", "canal", "adresse", "statut", "reference")
    list_filter = ("canal", "statut")
    search_fields = ("adresse", "reference", "evenement")


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    list_display = ("cree_le", "destinataire", "evenement", "lue")
    list_filter = ("lue",)
