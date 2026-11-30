from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("pays", views.PaysViewSet, basename="pays")
router.register("villes", views.VilleViewSet, basename="ville")
router.register("quartiers", views.QuartierViewSet, basename="quartier")
router.register("formes-juridiques", views.FormeJuridiqueViewSet, basename="forme-juridique")
router.register("regimes-fiscaux", views.RegimeFiscalViewSet, basename="regime-fiscal")
router.register("divisions-fiscales", views.DivisionFiscaleViewSet, basename="division-fiscale")
router.register("motifs", views.MotifViewSet, basename="motif")
router.register("documents-legaux", views.DocumentLegalViewSet, basename="document-legal")
router.register("parametres", views.ParametreViewSet, basename="parametre")
router.register("journal-audit", views.JournalAuditViewSet, basename="journal-audit")

urlpatterns = router.urls
