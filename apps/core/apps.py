from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    label = "core"
    verbose_name = "Socle"

    def ready(self):
        from . import checks  # noqa: F401 — enregistre les contrôles de mise en production
