from django.urls import path

from . import views

urlpatterns = [
    path("catalogue/", views.CatalogueBoutiqueView.as_view(), name="boutique-catalogue"),
]
