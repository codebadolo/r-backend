import re

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.exceptions import RegleMetier
from apps.notifications.services import notifier

from .models import Conversation, Message

MASQUE = "[coordonnées masquées]"
# Anti-contournement : les échanges et paiements restent sur RohStore (téléphones, e-mails, liens WhatsApp/Telegram)
_MOTIFS = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"(?:https?://)?(?:wa\.me|chat\.whatsapp\.com|t\.me|telegram\.me)/\S*", re.I),
    re.compile(r"(?<!\d)(?:\+|00)?(?:226[\s.-]?)?(?:\d[\s.-]?){8}(?!\d)"),
]
LONGUEUR_MAX = 2000


def nettoyer(texte):
    """Retire les coordonnées ; renvoie (texte, masqué ?)."""
    propre, masque = texte, False
    for motif in _MOTIFS:
        propre, n = motif.subn(MASQUE, propre)
        masque = masque or n > 0
    return propre, masque


@transaction.atomic
def ecrire(conversation, auteur, role, texte):
    texte = (texte or "").strip()
    if not texte:
        raise RegleMetier("Le message est vide.")
    if len(texte) > LONGUEUR_MAX:
        raise RegleMetier(f"Le message dépasse {LONGUEUR_MAX} caractères.")
    if conversation.fermee:
        raise RegleMetier("Cette conversation a été fermée par RohStore.")
    texte, masque = nettoyer(texte)
    m = Message.objects.create(conversation=conversation, auteur=auteur, role=role, texte=texte, coordonnees_masquees=masque)
    champ = "non_lus_vendeur" if role == Message.Role.ACHETEUR else "non_lus_acheteur"
    Conversation.objects.filter(pk=conversation.pk).update(dernier_message_le=timezone.now(), **{champ: F(champ) + 1})
    if role == Message.Role.ACHETEUR:
        destinataires, lien, expediteur = conversation.vendeur.membres_actifs("gerant", "commandes"), \
            f"/espace-vendeur/messages/{conversation.pk}", conversation.acheteur.prenom or "un client"
    else:
        destinataires, lien, expediteur = [conversation.acheteur], f"/messages/{conversation.pk}", conversation.vendeur.nom_commercial
    transaction.on_commit(lambda: notifier("message.nouveau", destinataires,
                                           {"expediteur": expediteur, "sujet": conversation.sujet}, lien=lien))
    return m


def marquer_lu(conversation, role):
    champ = "non_lus_acheteur" if role == Message.Role.ACHETEUR else "non_lus_vendeur"
    Conversation.objects.filter(pk=conversation.pk).update(**{champ: 0})
