"""Backends d'envoi SMS / WhatsApp. À remplacer par l'agrégateur retenu en production."""
import logging

logger = logging.getLogger("rohstore.notifications")

BOITE_SMS = []
BOITE_WHATSAPP = []


class ConsoleSMS:
    def envoyer(self, numero, texte):
        logger.info("[SMS → %s] %s", numero, texte)
        return True


class ConsoleWhatsApp:
    def envoyer(self, numero, texte):
        logger.info("[WhatsApp → %s] %s", numero, texte)
        return True


class MemoireSMS:
    def envoyer(self, numero, texte):
        BOITE_SMS.append((numero, texte))
        return True


class MemoireWhatsApp:
    def envoyer(self, numero, texte):
        BOITE_WHATSAPP.append((numero, texte))
        return True
