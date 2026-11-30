from django.urls import path

from . import views

urlpatterns = [
    path("", views.PanierView.as_view(), name="panier"),
    path("lignes/", views.LignesPanierView.as_view(), name="panier-lignes"),
    path("lignes/<int:pk>/", views.LignePanierView.as_view(), name="panier-ligne"),
    path("fusionner/", views.FusionPanierView.as_view(), name="panier-fusion"),
    path("preparer/", views.PreparerCommandeView.as_view(), name="panier-preparer"),
    path("commander/", views.CommanderView.as_view(), name="panier-commander"),
]
