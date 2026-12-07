"""Données personnelles (CPT-13, ADM-USR-07, loi n° 001-2021/AN) : export complet, file des demandes, anonymisation.

L'anonymisation efface ce qui identifie la personne et conserve ce que la loi impose de garder : commandes,
factures, paiements et réclamations restent en base (obligations comptables et fiscales), rattachés à un compte
devenu anonyme. Les adresses figées dans les commandes et factures déjà émises ne sont pas modifiées.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core import parametres
from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier
from apps.core.numerotation import prochain

from .models import CodeVerification, DemandeDonnees

# Champs jamais exportés : secrets et données techniques
_EXCLUS = {"password", "code_hash", "jeton", "echecs_connexion", "bloque_jusqu_au"}


def _lignes(qs):
    champs = [f.attname for f in qs.model._meta.concrete_fields if f.attname not in _EXCLUS]
    return list(qs.values(*champs))


def exporter(user):
    """Copie de toutes les données rattachées au compte (droit d'accès / portabilité)."""
    from apps.avis.models import AvisProduit
    from apps.catalogue.models import AlerteProduit, Favori
    from apps.devis.models import DemandeDevis
    from apps.litiges.models import Reclamation, Ticket
    from apps.messagerie.models import Message
    from apps.notifications.models import AbonnementNewsletter

    contacts = [c for c in (user.email, user.telephone) if c]
    return {
        "genere_le": timezone.now(),
        "profil": _lignes(type(user).objects.filter(pk=user.pk))[0],
        "adresses": _lignes(user.adresses.all()),
        "consentements": _lignes(user.consentements.all()),
        "acceptations_documents_legaux": _lignes(user.acceptations.all()),
        "entreprises": _lignes(user.entreprises.all()),
        "commandes": _lignes(user.commandes.all()),
        "demandes_devis": _lignes(DemandeDevis.objects.filter(acheteur=user)),
        "reclamations": _lignes(Reclamation.objects.filter(acheteur=user)),
        "tickets": _lignes(Ticket.objects.filter(demandeur=user)),
        "avis": _lignes(AvisProduit.objects.filter(auteur=user)),
        "messages": _lignes(Message.objects.filter(auteur=user)),
        "favoris": _lignes(Favori.objects.filter(utilisateur=user)),
        "alertes_produit": _lignes(AlerteProduit.objects.filter(utilisateur=user)),
        "avoirs": _lignes(user.avoirs.all()),
        "newsletter": _lignes(AbonnementNewsletter.objects.filter(contact__in=[c.lower() for c in contacts] + contacts)),
        "demandes_donnees": _lignes(user.demandes_donnees.all()),
    }


def obstacles_anonymisation(user):
    """Ce qui empêche d'anonymiser maintenant (à régler avant, ou motif de refus partiel)."""
    from apps.commandes.cycle import FINAUX
    from apps.litiges.models import Reclamation

    raisons = []
    if user.is_staff or user.is_superuser:
        raisons.append("Compte du personnel : le désactiver depuis Utilisateurs → Personnel.")
    if user.membres_vendeur.filter(actif=True).exists():
        raisons.append("Membre actif de l'équipe d'un vendeur : le retirer de l'équipe d'abord.")
    # Une commande livrée reste « en cours » jusqu'à sa clôture (délai de réclamation)
    en_cours = (user.commandes.filter(sous_commandes__isnull=False).exclude(sous_commandes__statut__in=FINAUX)
                .values_list("numero", flat=True).distinct())
    if en_cours:
        raisons.append("Commandes en cours : " + ", ".join(list(en_cours)[:10]) + ".")
    ouvertes = Reclamation.objects.filter(acheteur=user, statut__in=Reclamation.STATUTS_OUVERTS).values_list("numero", flat=True)
    if ouvertes:
        raisons.append("Réclamations ouvertes : " + ", ".join(list(ouvertes)[:10]) + ".")
    if user.avoirs.filter(solde__gt=0, expire_le__gte=timezone.localdate()).exists():
        raisons.append("Avoir non utilisé : le rembourser ou obtenir l'accord écrit de la personne pour y renoncer.")
    return raisons


@transaction.atomic
def anonymiser(user, auteur=None, motif=""):
    if user.anonymise_le:
        raise RegleMetier("Ce compte est déjà anonymisé.")
    raisons = obstacles_anonymisation(user)
    if raisons:
        raise RegleMetier("Anonymisation impossible pour l'instant. " + " ".join(raisons), code="anonymisation_bloquee")

    from rest_framework.authtoken.models import Token

    from apps.catalogue.models import AlerteProduit, Favori
    from apps.litiges.models import Ticket
    from apps.notifications.models import AbonnementNewsletter, Notification
    from apps.paniers.models import Panier

    contacts = [c for c in (user.email, user.telephone) if c]
    AbonnementNewsletter.objects.filter(contact__in=[c.lower() for c in contacts] + contacts).delete()
    CodeVerification.objects.filter(Q(utilisateur=user) | Q(destination__in=contacts)).delete()
    Ticket.objects.filter(demandeur=user).update(nom="", contact="")
    for qs in (user.adresses.all(), user.consentements.all(), user.entreprises.all(), Favori.objects.filter(utilisateur=user),
               AlerteProduit.objects.filter(utilisateur=user), Notification.objects.filter(destinataire=user),
               Panier.objects.filter(utilisateur=user), Token.objects.filter(user=user)):
        qs.delete()
    if user.photo:
        user.photo.delete(save=False)
    user.email = user.telephone = None
    user.prenom, user.nom = "Utilisateur", "anonymisé"
    user.email_verifie = user.telephone_verifie = False
    user.is_active = False
    user.set_unusable_password()
    user.anonymise_le = timezone.now()
    user.save()
    journaliser("donnees.anonymisation", user, auteur=auteur, motif=motif)
    return user


def creer_demande(type_, utilisateur=None, contact="", message="", canal="espace_client", auteur=None):
    if type_ not in DemandeDonnees.Type.values:
        raise RegleMetier("Type de demande inconnu.")
    if utilisateur and DemandeDonnees.objects.filter(utilisateur=utilisateur, type=type_,
                                                     statut__in=DemandeDonnees.STATUTS_OUVERTS).exists():
        raise RegleMetier("Une demande du même type est déjà en cours de traitement.", code="demande_en_cours")
    contact = contact or (utilisateur and (utilisateur.email or utilisateur.telephone)) or ""
    if not utilisateur and not contact:
        raise RegleMetier("Indiquer l'e-mail ou le téléphone de la personne.")
    d = DemandeDonnees.objects.create(
        numero=f"DP{timezone.localdate():%y%m}-{prochain('demande_donnees'):05d}", type=type_, utilisateur=utilisateur,
        contact=contact, message=message, canal=canal,
        echeance=timezone.localdate() + timedelta(days=int(parametres.get("rgpd_delai_reponse_jours"))))
    journaliser("donnees.demande", d, auteur=auteur or utilisateur, type=type_, canal=canal)
    return d


def cloturer(demande, statut, reponse, auteur):
    from apps.notifications.services import envoyer_direct

    if demande.statut not in DemandeDonnees.STATUTS_OUVERTS:
        raise RegleMetier("Cette demande est déjà close.")
    if statut not in (DemandeDonnees.Statut.TRAITEE, DemandeDonnees.Statut.REFUSEE):
        raise RegleMetier("Statut de clôture invalide.")
    if not reponse.strip():
        raise RegleMetier("La réponse communiquée à la personne est obligatoire.")
    demande.statut, demande.reponse, demande.traitee_le = statut, reponse.strip(), timezone.now()
    demande.agent = demande.agent or auteur
    demande.save()
    journaliser("donnees.cloture", demande, auteur=auteur, statut=statut)
    if demande.contact:
        canal = "email" if "@" in demande.contact else "sms"
        envoyer_direct(canal, demande.contact,
                       f"RohStore — votre demande {demande.numero} ({demande.get_type_display().lower()}) : "
                       f"{demande.get_statut_display().lower()}. {demande.reponse}", "donnees.cloture")
    return demande
