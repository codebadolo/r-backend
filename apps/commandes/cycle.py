"""
Cycle de vie d'une sous-commande (section 6.1 du CDC).

Toute modification de statut passe par `transitionner` : seules les transitions du tableau sont possibles,
les statuts Clôturée, Annulée, Refusée, Expirée et Remboursée sont définitifs (même pour l'opérateur).
"""
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core import montants, parametres
from apps.core.dates import ajouter_jours_ouvres, est_ouvre, jours_feries
from apps.core.exceptions import RegleMetier
from apps.notifications.services import notifier

from .models import HistoriqueStatut, SousCommande, StatutSC

S = StatutSC

TRANSITIONS = {
    S.ATTENTE_PAIEMENT: {S.PAYEE, S.ANNULEE},
    S.PAYEE: {S.ACCEPTEE, S.REFUSEE, S.EXPIREE, S.ANNULEE},
    S.ACCEPTEE: {S.EXPEDIEE, S.ANNULEE},
    S.EXPEDIEE: {S.EN_LIVRAISON, S.DISPONIBLE_RETRAIT},
    S.EN_LIVRAISON: {S.LIVREE, S.ECHEC_LIVRAISON},
    S.ECHEC_LIVRAISON: {S.EN_LIVRAISON, S.REMBOURSEE},
    S.DISPONIBLE_RETRAIT: {S.LIVREE},
    S.LIVREE: {S.CLOTUREE, S.EN_LITIGE},
    S.EN_LITIGE: {S.CLOTUREE, S.REMBOURSEE},
}
FINAUX = {S.CLOTUREE, S.ANNULEE, S.REFUSEE, S.EXPIREE, S.REMBOURSEE}


def transition_possible(de, vers):
    return vers in TRANSITIONS.get(de, set())


def _echeance_acceptation(depart):
    """VCD-04 : délai en heures, hors dimanches et jours fériés."""
    heures = parametres.get("delai_acceptation_vendeur_heures")
    echeance = depart + timedelta(hours=heures)
    feries = jours_feries(depart.date(), depart.date() + timedelta(days=heures // 24 + 15))
    jour = depart.date()
    while jour <= timezone.localtime(echeance).date():
        if not est_ouvre(jour, feries):
            echeance += timedelta(days=1)
        jour += timedelta(days=1)
    return echeance


def _acheteur(sc):
    return sc.commande.acheteur


def _vendeurs(sc, *roles):
    return sc.vendeur.membres_actifs(*(roles or ("gerant", "commandes")))


@transaction.atomic
def transitionner(sc, vers, auteur=None, motif="", **kw):
    sc = SousCommande.objects.select_for_update().select_related("commande", "vendeur").get(pk=sc.pk)
    de = sc.statut
    if de in FINAUX:
        raise RegleMetier(f"Le statut « {sc.get_statut_display()} » est définitif.", "statut_final")
    if not transition_possible(de, vers):
        raise RegleMetier(
            f"Passage de « {StatutSC(de).label} » à « {StatutSC(vers).label} » impossible.", "transition_interdite")
    effet = EFFETS.get(vers)
    if effet:
        effet(sc, de=de, auteur=auteur, motif=motif, **kw)
    sc.statut = vers
    sc.save()
    HistoriqueStatut.objects.create(sous_commande=sc, de=de, vers=vers, auteur=auteur, motif=motif)
    return sc


# ----------------------------------------------------------------------------- Effets
def _payee(sc, **kw):
    from apps.finances.services import comptabiliser_vente

    sc.echeance_acceptation = _echeance_acceptation(timezone.now())
    comptabiliser_vente(sc)
    transaction.on_commit(lambda: notifier(
        "sous_commande.nouvelle", _vendeurs(sc), {"numero": sc.numero}, lien=f"/vendeur/commandes/{sc.pk}",
        reference=sc.numero))


def _acceptee(sc, auteur=None, refus=None, **kw):
    """VCD-04/05 : acceptation totale ou partielle ; le stock est décrémenté."""
    from apps.offres.services import decrementer, liberer

    refus = refus or {}
    a_rembourser = 0
    for ligne in sc.lignes.select_related("offre"):
        q_refus = min(int(refus.get(str(ligne.pk), refus.get(ligne.pk, 0)) or 0), ligne.quantite)
        allocation = dict(ligne.allocation)
        if q_refus:
            a_liberer, reste = {}, q_refus
            for stock_id, q in list(allocation.items()):
                prise = min(q, reste)
                if prise:
                    a_liberer[stock_id] = prise
                    allocation[stock_id] = q - prise
                    reste -= prise
            liberer(a_liberer, sc.numero, auteur, "Refus partiel")
            ligne.quantite_refusee = q_refus
            a_rembourser += montants.arrondir(ligne.total_ttc * q_refus / ligne.quantite)
            ligne.allocation = {k: v for k, v in allocation.items() if v}
            ligne.save(update_fields=["quantite_refusee", "allocation"])
        decrementer(ligne.allocation, sc.numero, auteur)
    if a_rembourser and a_rembourser >= sc.total_articles_ttc:
        raise RegleMetier("Tous les articles sont refusés : utilisez le refus de la sous-commande.")
    sc.acceptee_le = timezone.now()
    sc.code_livraison = f"{secrets.randbelow(1_000_000):06d}"
    delai = max((l.offre.delai_expedition_jours for l in sc.lignes.all()), default=1)
    sc.date_expedition_promise = ajouter_jours_ouvres(timezone.localdate(), delai)
    if a_rembourser:
        from apps.paiements.services import rembourser
        from apps.vendeurs.models import IncidentQualite

        IncidentQualite.objects.create(vendeur=sc.vendeur, type=IncidentQualite.Type.REFUS, sous_commande=sc,
                                       commentaire=kw.get("motif") or "Refus partiel")
        transaction.on_commit(lambda: rembourser(sc.commande, a_rembourser, "Articles refusés par le vendeur",
                                                 sous_commande=sc, automatique=True))
    transaction.on_commit(lambda: notifier("sous_commande.acceptee", [_acheteur(sc)], {"numero": sc.numero},
                                           reference=sc.numero))


def _liberer_tout(sc, auteur, motif):
    from apps.offres.services import liberer

    for ligne in sc.lignes.all():
        liberer(ligne.allocation, sc.numero, auteur, motif)


def _remettre_tout(sc, auteur, motif):
    from apps.offres.services import remettre_en_stock

    for ligne in sc.lignes.all():
        remettre_en_stock(ligne.allocation, sc.numero, auteur, motif)


def _rembourser_reste(sc, motif):
    from apps.paiements.services import rembourser

    if sc.commande.statut_paiement in ("payee", "partiellement_remboursee") and not sc.paiement_a_la_livraison:
        reste = sc.total_ttc - sc.montant_rembourse
        if reste > 0:
            transaction.on_commit(lambda: rembourser(sc.commande, reste, motif, sous_commande=sc, automatique=True))


def _refus_ou_expiration(type_incident, evenement):
    def effet(sc, auteur=None, motif="", **kw):
        from apps.finances.services import annuler_ecritures
        from apps.vendeurs.models import IncidentQualite

        _liberer_tout(sc, auteur, motif or type_incident)
        sc.motif_refus = motif
        IncidentQualite.objects.create(vendeur=sc.vendeur, type=type_incident, sous_commande=sc, commentaire=motif)
        annuler_ecritures(sc)
        _rembourser_reste(sc, "Commande refusée par le vendeur" if type_incident == "refus" else "Commande non acceptée dans le délai")
        transaction.on_commit(lambda: notifier(evenement, [_acheteur(sc)], {"numero": sc.numero}, reference=sc.numero))

    return effet


def _annulee(sc, de=None, auteur=None, motif="", **kw):
    from apps.finances.services import annuler_ecritures

    if de == S.ACCEPTEE:
        _remettre_tout(sc, auteur, motif or "Annulation")
    else:
        _liberer_tout(sc, auteur, motif or "Annulation")
    annuler_ecritures(sc)
    if de != S.ATTENTE_PAIEMENT:
        _rembourser_reste(sc, motif or "Annulation")


def _expediee(sc, auteur=None, **kw):
    from apps.vendeurs.models import IncidentQualite

    sc.expediee_le = timezone.now()
    for champ in ("transporteur", "transporteur_nom", "numero_suivi", "nb_colis", "livreur", "entrepot"):
        if kw.get(champ) is not None:
            setattr(sc, champ, kw[champ])
    if sc.date_expedition_promise and timezone.localdate() > sc.date_expedition_promise:
        IncidentQualite.objects.create(vendeur=sc.vendeur, type=IncidentQualite.Type.RETARD_EXPEDITION, sous_commande=sc)
    suivi = f"{sc.transporteur_nom} {sc.numero_suivi}".strip() or "—"
    transaction.on_commit(lambda: notifier("sous_commande.expediee", [_acheteur(sc)],
                                           {"numero": sc.numero, "suivi": suivi}, reference=sc.numero))
    from apps.commandes.facturation import facturer_si_parametre

    transaction.on_commit(lambda: facturer_si_parametre(sc, "expedition"))


def _en_livraison(sc, **kw):
    transaction.on_commit(lambda: notifier("sous_commande.en_livraison", [_acheteur(sc)],
                                           {"numero": sc.numero, "code": sc.code_livraison}, reference=sc.numero))


def _disponible_retrait(sc, **kw):
    transaction.on_commit(lambda: notifier("sous_commande.disponible_retrait", [_acheteur(sc)],
                                           {"numero": sc.numero, "code": sc.code_livraison}, reference=sc.numero))


def _livree(sc, code=None, par_acheteur=False, par_operateur=False, **kw):
    """VCD-09 : confirmation par le code de livraison, l'acheteur, le transporteur ou l'opérateur."""
    if not par_acheteur and not par_operateur and not kw.get("preuve"):
        if not code or not secrets.compare_digest(str(code), sc.code_livraison):
            raise RegleMetier("Code de livraison incorrect.", "code_livraison")
    if kw.get("preuve"):
        sc.preuve_livraison = kw["preuve"]
    sc.livree_le = timezone.now()
    sc.cloture_prevue_le = sc.livree_le + timedelta(days=parametres.get("delai_reclamation_jours"))
    from django.db.models import F

    type(sc.vendeur).objects.filter(pk=sc.vendeur_id).update(nb_ventes=F("nb_ventes") + 1)
    transaction.on_commit(lambda: notifier("sous_commande.livree", [_acheteur(sc)], {"numero": sc.numero},
                                           reference=sc.numero))
    from apps.commandes.facturation import facturer_si_parametre

    transaction.on_commit(lambda: facturer_si_parametre(sc, "livraison"))


def _echec(sc, motif="", **kw):
    transaction.on_commit(lambda: notifier("sous_commande.echec_livraison", [_acheteur(sc)] + _vendeurs(sc),
                                           {"numero": sc.numero, "motif": motif}, reference=sc.numero))


def _cloturee(sc, **kw):
    from apps.finances.services import rendre_disponible

    rendre_disponible(sc)


def _en_litige(sc, **kw):
    from apps.finances.services import bloquer

    bloquer(sc)


def _remboursee(sc, de=None, auteur=None, motif="", **kw):
    """Remboursement total ; le débit du vendeur est fait par paiements.services.rembourser."""
    from apps.finances.services import annuler_ecritures, rendre_disponible

    if de == S.EN_LITIGE:
        rendre_disponible(sc)  # débloque les écritures (le remboursement y figure déjà en débit)
    if de == S.ECHEC_LIVRAISON:
        _remettre_tout(sc, auteur, "Retour après échecs de livraison")
        annuler_ecritures(sc)
    _rembourser_reste(sc, motif or "Remboursement total")


EFFETS = {
    S.PAYEE: _payee,
    S.ACCEPTEE: _acceptee,
    S.REFUSEE: _refus_ou_expiration("refus", "sous_commande.refusee"),
    S.EXPIREE: _refus_ou_expiration("expiration", "sous_commande.refusee"),
    S.ANNULEE: _annulee,
    S.EXPEDIEE: _expediee,
    S.EN_LIVRAISON: _en_livraison,
    S.DISPONIBLE_RETRAIT: _disponible_retrait,
    S.LIVREE: _livree,
    S.ECHEC_LIVRAISON: _echec,
    S.CLOTUREE: _cloturee,
    S.EN_LITIGE: _en_litige,
    S.REMBOURSEE: _remboursee,
}


# ----------------------------------------------------------------------------- Tâches périodiques
def traiter_echeances(maintenant=None):
    """
    À lancer régulièrement (cron / `manage.py traiter_echeances`) :
    - commandes non payées dans le délai -> annulées, stock libéré ;
    - sous-commandes non acceptées -> expirées (remboursement + incident) ; relance à mi-délai ;
    - livraisons non confirmées -> confirmées automatiquement après délai ;
    - délai de réclamation écoulé -> clôturées (net disponible).
    """
    from .models import Commande

    maintenant = maintenant or timezone.now()
    bilan = {"commandes_expirees": 0, "sc_expirees": 0, "relances": 0, "livrees_auto": 0, "cloturees": 0}
    for cde in Commande.objects.filter(statut_paiement="en_attente", expire_le__lt=maintenant):
        with transaction.atomic():
            for sc in cde.sous_commandes.filter(statut=S.ATTENTE_PAIEMENT):
                transitionner(sc, S.ANNULEE, motif="Délai de paiement dépassé")
            cde.statut_paiement = Commande.StatutPaiement.EXPIREE
            cde.save(update_fields=["statut_paiement", "modifie_le"])
            cde.paiements.filter(statut__in=["initie", "en_attente"]).update(statut="expire")
        bilan["commandes_expirees"] += 1
    for sc in SousCommande.objects.filter(statut=S.PAYEE, echeance_acceptation__lt=maintenant):
        transitionner(sc, S.EXPIREE, motif="Non acceptée dans le délai")
        bilan["sc_expirees"] += 1
    delai = timedelta(hours=parametres.get("delai_acceptation_vendeur_heures") / 2)
    for sc in SousCommande.objects.filter(statut=S.PAYEE, relance_envoyee=False, echeance_acceptation__lt=maintenant + delai):
        notifier("sous_commande.relance", _vendeurs(sc), {"numero": sc.numero, "echeance": f"{sc.echeance_acceptation:%d/%m %H:%M}"})
        SousCommande.objects.filter(pk=sc.pk).update(relance_envoyee=True)
        bilan["relances"] += 1
    limite = maintenant - timedelta(days=parametres.get("delai_confirmation_auto_livraison_jours"))
    for sc in SousCommande.objects.filter(statut=S.DISPONIBLE_RETRAIT, modifie_le__lt=limite):
        pass  # un retrait exige la présence de l'acheteur : pas de confirmation automatique
    for sc in SousCommande.objects.filter(statut=S.EN_LIVRAISON, modifie_le__lt=limite):
        transitionner(sc, S.LIVREE, motif="Confirmation automatique après délai", par_operateur=True)
        bilan["livrees_auto"] += 1
    for sc in SousCommande.objects.filter(statut=S.LIVREE, cloture_prevue_le__lt=maintenant):
        transitionner(sc, S.CLOTUREE, motif="Délai de réclamation écoulé")
        bilan["cloturees"] += 1
    return bilan
