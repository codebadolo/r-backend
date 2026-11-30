from django.apps import AppConfig


class VendeursConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.vendeurs"
    label = "vendeurs"
    verbose_name = "Vendeurs"
