from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

espace = DefaultRouter()
espace.register("offres", views.MesOffresViewSet, basename="vendeur-offre")
espace.register("stocks", views.MesStocksViewSet, basename="vendeur-stock")
urlpatterns_espace = [
    path("fiches/recherche/", views.RechercheFicheView.as_view(), name="vendeur-recherche-fiche"),
    path("fiches/", views.CreationFicheView.as_view(), name="vendeur-creation-fiche"),
] + espace.urls

admin = DefaultRouter()
admin.register("offres", views.OffreAdminViewSet, basename="admin-offre")
urlpatterns_admin = admin.urls
