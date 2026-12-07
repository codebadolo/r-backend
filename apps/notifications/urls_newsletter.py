from django.urls import path

from .newsletter import ActionNewsletterView, InscriptionNewsletterView

urlpatterns = [
    path("", InscriptionNewsletterView.as_view(), name="newsletter"),
    path("<int:pk>/", ActionNewsletterView.as_view(), name="newsletter-action"),
]


# Back-office : /api/admin/newsletter/abonnes/
from rest_framework.routers import DefaultRouter  # noqa: E402

from .newsletter import AbonnementNewsletterAdminViewSet  # noqa: E402

_admin = DefaultRouter()
_admin.register("newsletter/abonnes", AbonnementNewsletterAdminViewSet, basename="admin-newsletter")
urlpatterns_admin = _admin.urls
