from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

espace = DefaultRouter()
espace.register("ecritures", views.MesEcrituresViewSet, basename="vendeur-ecriture")
espace.register("reversements", views.MesReversementsViewSet, basename="vendeur-reversement")
urlpatterns_espace = [path("finances/", views.MesFinancesView.as_view(), name="vendeur-finances")] + espace.urls

admin = DefaultRouter()
admin.register("taux-commission", views.TauxCommissionViewSet, basename="admin-taux-commission")
admin.register("derogations-commission", views.DerogationViewSet, basename="admin-derogation")
admin.register("cycles-reversement", views.CycleReversementViewSet, basename="admin-cycle")
urlpatterns_admin = [
    path("comptes-vendeurs/<int:vendeur_id>/", views.CompteVendeurAdminView.as_view(), name="admin-compte-vendeur"),
] + admin.urls
