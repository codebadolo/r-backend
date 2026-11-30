import logging
from importlib import import_module

from django.conf import settings
from django.core.mail import send_mail

from .catalogue import EVENEMENTS
from .models import Canal, EnvoiMessage, ModeleMessage, Notification

logger = logging.getLogger("rohstore.notifications")


def _backend(chemin):
    module, classe = chemin.rsplit(".", 1)
    return getattr(import_module(module), classe)()


class _Defaut(dict):
    def __missing__(self, cle):
        return "{" + cle + "}"


def _rendre(evenement, canal, contexte):
    modele = ModeleMessage.objects.filter(evenement=evenement, canal=canal, actif=True).first()
    texte = modele.texte if modele else EVENEMENTS.get(evenement, ([], evenement))[1]
    sujet = (modele.sujet if modele and modele.sujet else texte.split(".")[0])[:200]
    return sujet.format_map(_Defaut(contexte)), texte.format_map(_Defaut(contexte))


def envoyer_direct(canal, adresse, texte, evenement="", destinataire=None, reference=""):
    ok = False
    try:
        if canal == Canal.SMS:
            ok = _backend(settings.ROHSTORE_SMS_BACKEND).envoyer(adresse, texte)
        elif canal == Canal.WHATSAPP:
            ok = _backend(settings.ROHSTORE_WHATSAPP_BACKEND).envoyer(adresse, texte)
            if not ok:  # NOT-03 : repli automatique WhatsApp -> SMS
                ok = _backend(settings.ROHSTORE_SMS_BACKEND).envoyer(adresse, texte)
        elif canal == Canal.EMAIL:
            ok = bool(send_mail(texte.split(".")[0][:150], texte, None, [adresse]))
    except Exception:  # un échec d'envoi ne doit jamais casser une transaction métier
        logger.exception("Échec d'envoi %s vers %s", canal, adresse)
    EnvoiMessage.objects.create(
        destinataire=destinataire, adresse=adresse, evenement=evenement, canal=canal, contenu=texte,
        statut=EnvoiMessage.Statut.ENVOYE if ok else EnvoiMessage.Statut.ECHEC, reference=reference,
    )
    return ok


def notifier(evenement, destinataires, contexte=None, lien="", canaux=None, reference=""):
    """Envoie l'événement à chaque destinataire sur ses canaux (par défaut : catalogue 6.2)."""
    contexte = dict(contexte or {})
    canaux = canaux or EVENEMENTS.get(evenement, (["plateforme"], ""))[0]
    for user in destinataires:
        if user is None:
            continue
        contexte.setdefault("prenom", getattr(user, "prenom", ""))
        for canal in canaux:
            sujet, texte = _rendre(evenement, canal, contexte)
            if canal == Canal.PLATEFORME:
                Notification.objects.create(destinataire=user, evenement=evenement, titre=sujet, message=texte, lien=lien)
            elif canal in (Canal.SMS, Canal.WHATSAPP) and user.telephone:
                envoyer_direct(canal, user.telephone, texte, evenement, user, reference)
            elif canal == Canal.EMAIL and user.email:
                envoyer_direct(canal, user.email, texte, evenement, user, reference)
