from django.urls import path

from .newsletter import ActionNewsletterView, InscriptionNewsletterView

urlpatterns = [
    path("", InscriptionNewsletterView.as_view(), name="newsletter"),
    path("<int:pk>/", ActionNewsletterView.as_view(), name="newsletter-action"),
]
