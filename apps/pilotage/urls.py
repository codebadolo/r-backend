from django.urls import path

from . import views

urlpatterns_admin = [
    path("tableau-de-bord/", views.TableauDeBordView.as_view(), name="admin-tableau-de-bord"),
    path("rapports/", views.RapportsView.as_view(), name="admin-rapports"),
    path("rapports/<str:code>/", views.RapportView.as_view(), name="admin-rapport"),
]
