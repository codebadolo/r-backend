from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import LigneReclamation, MessageReclamation, Proposition, Reclamation, Ticket


class LigneInline(TabularInline):
    model = LigneReclamation
    extra = 0


class PropositionInline(TabularInline):
    model = Proposition
    extra = 0


class MessageInline(TabularInline):
    model = MessageReclamation
    extra = 0


@admin.register(Reclamation)
class ReclamationAdmin(ModelAdmin):
    list_display = ("numero", "sous_commande", "motif", "statut", "echeance_reponse", "cree_le")
    list_filter = ("statut", "motif")
    search_fields = ("numero", "sous_commande__numero")
    inlines = [LigneInline, PropositionInline, MessageInline]


@admin.register(Ticket)
class TicketAdmin(ModelAdmin):
    list_display = ("numero", "motif", "canal", "priorite", "statut", "agent", "cree_le")
    list_filter = ("statut", "priorite", "canal")
    search_fields = ("numero", "contact", "nom")
