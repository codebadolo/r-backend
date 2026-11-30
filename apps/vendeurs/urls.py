from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

espace = DefaultRouter()
espace.register("documents", views.DocumentVendeurViewSet, basename="vendeur-document")
espace.register("comptes-reversement", views.CompteReversementViewSet, basename="vendeur-compte-reversement")
espace.register("equipe", views.EquipeViewSet, basename="vendeur-equipe")
espace.register("entrepots", views.EntrepotViewSet, basename="vendeur-entrepot")

urlpatterns_espace = [
    path("devenir-vendeur/", views.DevenirVendeurView.as_view(), name="devenir-vendeur"),
    path("boutique/", views.MaBoutiqueView.as_view(), name="ma-boutique"),
    path("candidature/", views.CandidatureView.as_view(), name="ma-candidature"),
    path("contrats/", views.ContratsView.as_view(), name="mes-contrats"),
] + espace.urls

public = DefaultRouter()
public.register("boutiques", views.BoutiqueViewSet, basename="boutique")
urlpatterns_public = public.urls

admin = DefaultRouter()
admin.register("vendeurs", views.VendeurAdminViewSet, basename="admin-vendeur")
urlpatterns_admin = admin.urls
