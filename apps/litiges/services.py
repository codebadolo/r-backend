from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.commandes.cycle import transitionner
from apps.commandes.models import StatutSC
from apps.core import parametres
from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier
from apps.core.numerotation import prochain
from apps.notifications.services import notifier

from .models import LigneReclamation, Reclamation


def _vendeurs(r):
    return r.sous_commande.vendeur.membres_actifs("gerant", "commandes")


@transaction.atomic
def ouvrir(sous_commande, acheteur, motif, description, solution, lignes):
    """RET-01/02 : pendant le délai de réclamation, ou pour non-réception après la date estimée + N jours."""
    sc = sous_commande
    if sc.commande.acheteur_id != acheteur.id:
        raise RegleMetier("Cette commande ne vous appartient pas.")
    maintenant = timezone.now()
    if motif == Reclamation.Motif.NON_RECU:
        limite = sc.date_livraison_max and sc.date_livraison_max + timedelta(days=parametres.get("delai_non_reception_jours"))
        if sc.statut not in (StatutSC.EXPEDIEE, StatutSC.EN_LIVRAISON, StatutSC.ECHEC_LIVRAISON, StatutSC.ACCEPTEE, StatutSC.LIVREE) \
                or (sc.statut != StatutSC.LIVREE and (not limite or timezone.localdate() <= limite)):
            raise RegleMetier("Une réclamation pour non-réception est possible après la date de livraison estimée.")
    elif sc.statut != StatutSC.LIVREE or (sc.cloture_prevue_le and sc.cloture_prevue_le < maintenant):
        raise RegleMetier("Le délai de réclamation est écoulé : utilisez la demande de garantie.", "delai_reclamation")
    if motif == Reclamation.Motif.RETRACTATION and sc.vendeur.politique_retour_jours <= 0:
        raise RegleMetier("La politique de ce vendeur ne prévoit pas de rétractation.")
    ouvertes = LigneReclamation.objects.filter(reclamation__sous_commande=sc,
                                               reclamation__statut__in=Reclamation.STATUTS_OUVERTS)
    for ligne, q in lignes:
        if ligne.sous_commande_id != sc.pk or q < 1 or q > ligne.quantite_effective:
            raise RegleMetier("Article ou quantité invalide.")
        if ouvertes.filter(ligne_commande=ligne).exists():
            raise RegleMetier(f"Une réclamation est déjà ouverte pour « {ligne.titre} ».")
    r = Reclamation.objects.create(
        numero=f"RC{timezone.localdate():%y%m}-{prochain('reclamation'):05d}", sous_commande=sc, acheteur=acheteur,
        motif=motif, description=description, solution_souhaitee=solution,
        echeance_reponse=maintenant + timedelta(hours=parametres.get("delai_reponse_reclamation_heures")),
    )
    for ligne, q in lignes:
        LigneReclamation.objects.create(reclamation=r, ligne_commande=ligne, quantite=q)
    if sc.statut == StatutSC.LIVREE:
        transitionner(sc, StatutSC.EN_LITIGE, acheteur, f"Réclamation {r.numero}")  # montant bloqué
    transaction.on_commit(lambda: notifier("reclamation.nouvelle", _vendeurs(r), {"numero": r.numero}))
    return r


def demander_mediation(r, auteur):
    """RET-06 : vendeur sans réponse dans le délai, ou proposition refusée."""
    if r.statut not in (Reclamation.Statut.ATTENTE_VENDEUR, Reclamation.Statut.PROPOSITION, Reclamation.Statut.OUVERTE):
        raise RegleMetier("Médiation impossible à ce stade.")
    derniere = r.propositions.order_by("-cree_le").first()
    if r.statut != Reclamation.Statut.PROPOSITION and r.echeance_reponse > timezone.now() and not (derniere and derniere.statut == "refusee"):
        raise RegleMetier("Le vendeur a encore le temps de répondre.")
    r.statut = Reclamation.Statut.MEDIATION
    r.save()
    from django.contrib.auth import get_user_model

    agents = list(get_user_model().objects.filter(is_staff=True, is_active=True, groups__name="service_client"))
    notifier("reclamation.mediation", _vendeurs(r) + agents, {"numero": r.numero})


@transaction.atomic
def appliquer(r, type_solution, montant, auteur, motif, frais_a_charge="vendeur", par_operateur=False):
    """Conséquences d'une solution acceptée ou d'une décision de médiation (ADM-SAV-06)."""
    from apps.paiements.services import rembourser
    from apps.vendeurs.models import IncidentQualite

    sc = r.sous_commande
    reste = sc.total_ttc - sc.montant_rembourse
    if type_solution in ("remboursement_total", "remboursement_partiel"):
        montant = reste if type_solution == "remboursement_total" else min(int(montant), reste)
        if montant <= 0:
            raise RegleMetier("Montant de remboursement invalide.")
        r.montant_rembourse = montant
        rembourser(sc.commande, montant, f"Réclamation {r.numero}", sous_commande=sc, auteur=auteur,
                   moyen="avoir" if r.solution_souhaitee == "avoir" else "origine", impute_vendeur=frais_a_charge != "operateur")
        sc.refresh_from_db()
        if sc.statut == StatutSC.EN_LITIGE:
            vers = StatutSC.REMBOURSEE if sc.montant_rembourse >= sc.total_ttc else StatutSC.CLOTUREE
            transitionner(sc, vers, auteur, f"Réclamation {r.numero} résolue", deja_rembourse=True)
        r.statut = Reclamation.Statut.RESOLUE
    elif type_solution == "rejet":
        r.statut = Reclamation.Statut.REJETEE
        if sc.statut == StatutSC.EN_LITIGE:
            transitionner(sc, StatutSC.CLOTUREE, auteur, f"Réclamation {r.numero} rejetée")
    else:  # échange, réparation : résolution sans flux financier
        r.statut = Reclamation.Statut.RESOLUE
        if sc.statut == StatutSC.EN_LITIGE:
            transitionner(sc, StatutSC.CLOTUREE, auteur, f"Réclamation {r.numero} : {type_solution}")
    r.decision, r.frais_a_charge, r.motif_decision = type_solution, frais_a_charge, motif
    if par_operateur:
        r.decide_par, r.decide_le = auteur, timezone.now()
        if type_solution != "rejet" and frais_a_charge == "vendeur":
            IncidentQualite.objects.create(vendeur=sc.vendeur, type=IncidentQualite.Type.LITIGE_PERDU, sous_commande=sc)
        journaliser("litige.decision", r, auteur=auteur, motif=motif, decision=type_solution, montant=montant)
        notifier("reclamation.decision", [r.acheteur] + _vendeurs(r), {"numero": r.numero})
    r.save()
    return r
