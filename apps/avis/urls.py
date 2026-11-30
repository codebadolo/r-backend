from rest_framework.routers import DefaultRouter

from . import views

r = DefaultRouter()
r.register("produits", views.AvisProduitViewSet, basename="avis-produit")
r.register("vendeurs", views.NoteVendeurViewSet, basename="note-vendeur")
r.register("questions", views.QuestionViewSet, basename="question")
urlpatterns = r.urls

espace = DefaultRouter()
espace.register("avis", views.ReponseVendeurViewSet, basename="vendeur-avis")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("moderation", views.ModerationAvisViewSet, basename="admin-moderation")
urlpatterns_admin = admin.urls
