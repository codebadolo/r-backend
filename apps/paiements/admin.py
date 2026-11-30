from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Avoir, Paiement, Remboursement


@admin.register(Paiement)
class PaiementAdmin(ModelAdmin):
    """Lecture seule : un paiement n'est jamais marqué « réussi » à la main (ADM-FIN-02)."""

    list_display = ("reference_interne", "commande", "moyen", "operateur", "montant", "statut", "confirme_le")
    list_filter = ("statut", "moyen", "operateur")
    search_fields = ("commande__numero", "reference_transaction")
    readonly_fields = [f.name for f in Paiement._meta.fields]


@admin.register(Remboursement)
class RemboursementAdmin(ModelAdmin):
    list_display = ("commande", "montant", "moyen", "statut", "automatique", "cree_le")
    list_filter = ("statut", "automatique")
    readonly_fields = [f.name for f in Remboursement._meta.fields]


admin.site.register(Avoir, ModelAdmin)
