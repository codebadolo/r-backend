from django.apps import AppConfig


class BoutiqueConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.boutique"
    label = "boutique"
    verbose_name = "Boutique (adaptateur Projet-RohStore)"

    def ready(self):
        from . import signaux

        signaux.connecter()
