from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views, views_donnees

router = DefaultRouter()
router.register("moi", views.MoiViewSet, basename="moi")
router.register("consentements", views.ConsentementViewSet, basename="consentement")
router.register("adresses", views.AdresseViewSet, basename="adresse")
router.register("entreprises", views.EntrepriseViewSet, basename="entreprise")
router.register("moi/demandes-donnees", views_donnees.MesDemandesDonneesViewSet, basename="mes-demandes-donnees")
router.register("admin/utilisateurs", views.UtilisateurAdminViewSet, basename="admin-utilisateur")

urlpatterns = [
    path("code/", views.DemandeCodeView.as_view(), name="demande-code"),
    path("inscription/", views.InscriptionView.as_view(), name="inscription"),
    path("connexion/", views.ConnexionView.as_view(), name="connexion"),
    path("deconnexion/", views.DeconnexionView.as_view(), name="deconnexion"),
    path("mot-de-passe/reinitialiser/", views.ReinitialisationMotDePasseView.as_view(), name="reinitialisation"),
] + router.urls

admin = DefaultRouter()
admin.register("entreprises", views.EntrepriseAdminViewSet, basename="admin-entreprise")
admin.register("demandes-donnees", views_donnees.DemandeDonneesAdminViewSet, basename="admin-demande-donnees")
urlpatterns_admin = [path("personnel/", views.PersonnelAnnuaireView.as_view(), name="admin-personnel")] + admin.urls
