from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

r = DefaultRouter()
r.register("mes-paiements", views.MesPaiementsViewSet, basename="mes-paiements")
r.register("mes-avoirs", views.MesAvoirsViewSet, basename="mes-avoirs")
urlpatterns = [
    path("webhook/", views.WebhookPasserelleView.as_view(), name="webhook-paiement"),
    path("simulation/", views.SimulationPaiementView.as_view(), name="simulation-paiement"),
] + r.urls

admin = DefaultRouter()
admin.register("paiements", views.PaiementAdminViewSet, basename="admin-paiement")
admin.register("remboursements", views.RemboursementAdminViewSet, basename="admin-remboursement")
urlpatterns_admin = admin.urls
