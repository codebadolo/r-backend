from rest_framework.routers import DefaultRouter

from . import views

r = DefaultRouter()
r.register("conversations", views.ConversationAcheteurViewSet, basename="conversation")
urlpatterns = r.urls

espace = DefaultRouter()
espace.register("conversations", views.ConversationVendeurViewSet, basename="vendeur-conversation")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("messages-signales", views.MessagesSignalesAdminViewSet, basename="admin-message-signale")
urlpatterns_admin = admin.urls
