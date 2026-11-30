from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

public = DefaultRouter()
public.register("categories", views.CategorieViewSet, basename="categorie")
public.register("marques", views.MarqueViewSet, basename="marque")
public.register("types-produits", views.TypeProduitViewSet, basename="type-produit")
public.register("caracteristiques", views.CaracteristiqueViewSet, basename="caracteristique")
public.register("valeurs-autorisees", views.ValeurAutoriseeViewSet, basename="valeur-autorisee")
public.register("produits", views.ProduitViewSet, basename="produit")
public.register("favoris", views.FavoriViewSet, basename="favori")
public.register("alertes", views.AlerteProduitViewSet, basename="alerte-produit")

urlpatterns = [path("recherche/suggestions/", views.SuggestionsView.as_view(), name="suggestions")] + public.urls

admin = DefaultRouter()
admin.register("produits", views.ProduitAdminViewSet, basename="admin-produit")
admin.register("images-produits", views.ImageProduitViewSet, basename="admin-image-produit")
admin.register("documents-produits", views.DocumentProduitViewSet, basename="admin-document-produit")
admin.register("produits-lies", views.ProduitLieViewSet, basename="admin-produit-lie")
admin.register("synonymes", views.SynonymeViewSet, basename="admin-synonyme")
admin.register("redirections-recherche", views.RedirectionViewSet, basename="admin-redirection")
admin.register("termes-interdits", views.TermeInterditViewSet, basename="admin-terme-interdit")
admin.register("recherches-sans-resultat", views.RechercheSansResultatViewSet, basename="admin-recherche-vide")
urlpatterns_admin = admin.urls
