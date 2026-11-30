from rest_framework.routers import DefaultRouter

from . import views

r = DefaultRouter()
r.register("demandes", views.DemandeDevisViewSet, basename="demande-devis")
urlpatterns = r.urls

espace = DefaultRouter()
espace.register("devis", views.DevisVendeurViewSet, basename="vendeur-devis")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("devis", views.DevisEquipeViewSet, basename="admin-devis")
urlpatterns_admin = admin.urls
