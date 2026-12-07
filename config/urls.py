"""
Routage RohStore — trois espaces (CDC §1.1) :
  /api/...          Boutique (public + acheteur connecté)
  /api/vendeur/...  Espace vendeur (membres de l'équipe d'un vendeur)
  /api/admin/...    Back-office opérateur (personnel, selon rôle)
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework import permissions

from apps.avis import urls as avis
from apps.catalogue import urls as catalogue
from apps.commandes import urls as commandes
from apps.comptes import urls as comptes
from apps.devis import urls as devis
from apps.finances import urls as finances
from apps.litiges import urls as litiges
from apps.livraisons import views as livraisons
from apps.messagerie import urls as messagerie
from apps.notifications import urls_newsletter as newsletter
from apps.offres import urls as offres
from apps.paiements import urls as paiements
from apps.pilotage import urls as pilotage
from apps.promotions import urls as promotions
from apps.promotions.views import PromotionsEnCoursView
from apps.vendeurs import urls as vendeurs
from rest_framework.routers import DefaultRouter

from apps.core.sante import SanteView

schema_view = get_schema_view(
    openapi.Info(title="RohStore API", default_version="v1",
                 description="Marketplace multi-vendeurs RohStore — API conforme au cahier des charges v0.3"),
    public=settings.ROHSTORE_DOCS_PUBLIQUES,
    # Production : documentation réservée au personnel connecté (session de l'admin Django)
    permission_classes=(permissions.AllowAny,) if settings.ROHSTORE_DOCS_PUBLIQUES else (permissions.IsAdminUser,),
)

livraison_public = DefaultRouter()
livraison_public.register("points-relais", livraisons.PointRelaisViewSet, basename="point-relais")
livraison_public.register("transporteurs", livraisons.TransporteurViewSet, basename="transporteur")

livraison_espace = DefaultRouter()
livraison_espace.register("modes-livraison", livraisons.MesModesLivraisonViewSet, basename="vendeur-mode-livraison")
livraison_espace.register("livreurs", livraisons.MesLivreursViewSet, basename="vendeur-livreur")

livraison_admin = DefaultRouter()
livraison_admin.register("modes-livraison-defaut", livraisons.ModeDefautViewSet, basename="admin-mode-defaut")

api_espace_vendeur = (
    vendeurs.urlpatterns_espace + offres.urlpatterns_espace + commandes.urlpatterns_espace + devis.urlpatterns_espace
    + finances.urlpatterns_espace + promotions.urlpatterns_espace + litiges.urlpatterns_espace + avis.urlpatterns_espace
    + livraison_espace.urls + messagerie.urlpatterns_espace
)

api_back_office = (
    comptes.urlpatterns_admin + vendeurs.urlpatterns_admin + catalogue.urlpatterns_admin + offres.urlpatterns_admin + commandes.urlpatterns_admin
    + paiements.urlpatterns_admin + devis.urlpatterns_admin + finances.urlpatterns_admin + promotions.urlpatterns_admin
    + litiges.urlpatterns_admin + avis.urlpatterns_admin + livraison_admin.urls + pilotage.urlpatterns_admin
    + messagerie.urlpatterns_admin + newsletter.urlpatterns_admin
)

urlpatterns = [
    path(settings.DJANGO_ADMIN_URL, admin.site.urls),
    path("api/sante/", SanteView.as_view(), name="sante"),
    path("api/docs/", schema_view.with_ui("swagger", cache_timeout=0), name="docs"),
    path("api/redoc/", schema_view.with_ui("redoc", cache_timeout=0), name="redoc"),
    # Boutique
    path("api/boutique/", include("apps.boutique.urls")),
    path("api/comptes/", include("apps.comptes.urls")),
    path("api/referentiels/", include("apps.core.urls")),
    path("api/catalogue/", include(catalogue.urlpatterns)),
    path("api/", include(vendeurs.urlpatterns_public)),
    path("api/panier/", include("apps.paniers.urls")),
    path("api/commandes/", include(commandes.urlpatterns)),
    path("api/paiements/", include(paiements.urlpatterns)),
    path("api/devis/", include(devis.urlpatterns)),
    path("api/avis/", include(avis.urlpatterns)),
    path("api/reclamations/", include(litiges.urlpatterns)),
    path("api/", include(litiges.urlpatterns_contact)),
    path("api/notifications/", include("apps.notifications.urls")),
    path("api/messages/", include(messagerie.urlpatterns)),
    path("api/newsletter/", include("apps.notifications.urls_newsletter")),
    path("api/livraison/calcul/", livraisons.CalculateurLivraisonView.as_view(), name="calcul-livraison"),
    path("api/livraison/", include(livraison_public.urls)),
    path("api/promotions/en-cours/", PromotionsEnCoursView.as_view(), name="promotions-en-cours"),
    # Espace vendeur
    path("api/vendeur/", include(api_espace_vendeur)),
    # Back-office
    path("api/admin/", include(api_back_office)),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
