from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

acheteur = DefaultRouter()
acheteur.register("", views.CommandeViewSet, basename="commande")
urlpatterns = [path("suivi/", views.SuiviSansCompteView.as_view(), name="suivi-sans-compte")] + acheteur.urls

espace = DefaultRouter()
espace.register("sous-commandes", views.SousCommandeVendeurViewSet, basename="vendeur-sous-commande")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("commandes", views.CommandeAdminViewSet, basename="admin-commande")
admin.register("factures", views.FactureAdminViewSet, basename="admin-facture")
urlpatterns_admin = admin.urls
