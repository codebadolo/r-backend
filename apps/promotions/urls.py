from rest_framework.routers import DefaultRouter

from . import views

espace = DefaultRouter()
espace.register("promotions", views.MesPromotionsViewSet, basename="vendeur-promotion")
espace.register("codes-promo", views.MesCodesPromoViewSet, basename="vendeur-code-promo")
urlpatterns_espace = espace.urls

admin = DefaultRouter()
admin.register("promotions", views.PromotionAdminViewSet, basename="admin-promotion")
admin.register("codes-promo", views.CodePromoAdminViewSet, basename="admin-code-promo")
urlpatterns_admin = admin.urls
