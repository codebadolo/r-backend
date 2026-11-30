from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

r = DefaultRouter()
r.register("", views.ReclamationAcheteurViewSet, basename="reclamation")
urlpatterns = r.urls

urlpatterns_contact = [path("contact/", views.ContactView.as_view(), name="contact")]

espace = DefaultRouter()
espace.register("reclamations", views.ReclamationVendeurViewSet, basename="vendeur-reclamation")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("reclamations", views.ReclamationAdminViewSet, basename="admin-reclamation")
admin.register("tickets", views.TicketAdminViewSet, basename="admin-ticket")
urlpatterns_admin = admin.urls
