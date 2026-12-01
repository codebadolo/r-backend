"""
Contrôles de mise en production : `python manage.py check --deploy`.

Ils ne bloquent pas le démarrage (avertissements) : ils rappellent ce qui reste en simulation tant que
les fournisseurs (SMS, e-mail, paiement) ne sont pas choisis et configurés.
"""
from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def services_reels(app_configs, **kwargs):
    alertes = []
    if settings.ROHSTORE_SMS_BACKEND.startswith("apps.notifications.canaux."):
        alertes.append(Warning(
            "Les SMS (codes de vérification, notifications) sont affichés dans les journaux : aucun SMS réel n'est envoyé.",
            hint="Configurer ROHSTORE_SMS_BACKEND avec le fournisseur SMS retenu.", id="rohstore.W001"))
    if settings.ROHSTORE_WHATSAPP_BACKEND.startswith("apps.notifications.canaux."):
        alertes.append(Warning(
            "Les messages WhatsApp sont simulés.",
            hint="Configurer ROHSTORE_WHATSAPP_BACKEND (WhatsApp Business API).", id="rohstore.W002"))
    if settings.EMAIL_BACKEND.endswith(("console.EmailBackend", "locmem.EmailBackend", "dummy.EmailBackend")):
        alertes.append(Warning(
            "Les e-mails ne partent pas (backend console).",
            hint="EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend + EMAIL_HOST, EMAIL_HOST_USER…", id="rohstore.W003"))
    elif settings.EMAIL_BACKEND.endswith("smtp.EmailBackend") and not settings.EMAIL_HOST:
        alertes.append(Warning("EMAIL_HOST n'est pas renseigné.", id="rohstore.W004"))
    if settings.ROHSTORE_PASSERELLE_PAIEMENT.endswith(".Simulation"):
        alertes.append(Warning(
            "Les paiements sont simulés : aucune transaction Mobile Money / carte réelle.",
            hint="Intégrer la passerelle retenue (CDC, question ouverte n°3) et configurer ROHSTORE_PASSERELLE_PAIEMENT.",
            id="rohstore.W005"))
    if not settings.ROHSTORE_PASSERELLE_SECRET or settings.ROHSTORE_PASSERELLE_SECRET == "changez-moi":
        alertes.append(Warning("ROHSTORE_PASSERELLE_SECRET (signature des notifications de paiement) n'est pas défini.",
                               id="rohstore.W006"))
    if not getattr(settings, "REDIS_URL", ""):
        alertes.append(Warning(
            "Pas de cache partagé : limites anti-abus et cache catalogue propres à chaque worker.",
            hint="Définir REDIS_URL.", id="rohstore.W007"))
    if settings.DJANGO_ADMIN_URL == "admin/":
        alertes.append(Warning("L'admin Django est à l'adresse par défaut /admin/.",
                               hint="Choisir une adresse moins prévisible avec DJANGO_ADMIN_URL.", id="rohstore.W008"))
    if getattr(settings, "ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE", False):
        alertes.append(Warning("Les acheteurs peuvent confirmer eux-mêmes un paiement simulé.",
                               hint="ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE=false (serveur de recette uniquement).",
                               id="rohstore.W010"))
    if getattr(settings, "ROHSTORE_CODES_RECETTE", False):
        alertes.append(Warning("Les codes de vérification (inscription, connexion, personnel) sont affichés à l'écran.",
                               hint="Site de recette uniquement : ROHSTORE_CODES_RECETTE=false dès que SMS et e-mail sont branchés.",
                               id="rohstore.W011"))
    if not settings.ROHSTORE_2FA_PERSONNEL:
        alertes.append(Warning("La double authentification du personnel est désactivée.", id="rohstore.W009"))
    return alertes
