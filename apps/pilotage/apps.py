from django.apps import AppConfig


class PilotageConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.pilotage"
    label = "pilotage"
    verbose_name = "Pilotage (tableau de bord, rapports)"
