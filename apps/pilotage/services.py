"""
Tableau de bord opérateur (CDC §5.1, ADM-TB-01 à ADM-TB-05).

Définitions retenues (à valider avec le métier) :
- Une « vente » est une sous-commande dont la commande est payée (ou acceptée en paiement à la livraison)
  et qui n'est ni annulée, ni refusée, ni expirée, ni remboursée. Sa date est la date de paiement
  (à défaut, la date de création pour le paiement à la livraison).
- Volume d'affaires = somme des TTC des sous-commandes (articles + livraison - remises), tous vendeurs.
- Commissions = somme des commissions figées sur les sous-commandes.
- Les indicateurs « du jour » couvrent minuit → maintenant et sont comparés à la même tranche horaire
  de J-1, S-1 (même jour de la semaine précédente) et M-1 (même jour du mois précédent).
"""
from calendar import monthrange
from datetime import datetime, time, timedelta

from django.db.models import Count, F, Q, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from apps.avis.models import AvisProduit, Moderation, NoteVendeur, Question, Reponse, Signalement
from apps.catalogue.models import Produit
from apps.commandes.models import Commande, LigneCommande, SousCommande, StatutSC
from apps.comptes.models import Utilisateur
from apps.core.permissions import a_role, roles_de
from apps.finances.models import CycleReversement
from apps.litiges.models import Reclamation, Ticket
from apps.offres.models import Offre
from apps.paiements.models import Paiement
from apps.vendeurs.models import Candidature

PAIEMENTS_VALIDES = (
    Commande.StatutPaiement.PAYEE,
    Commande.StatutPaiement.A_LA_LIVRAISON,
    Commande.StatutPaiement.PARTIELLEMENT_REMBOURSEE,
)
STATUTS_EXCLUS = (
    StatutSC.ATTENTE_PAIEMENT, StatutSC.ANNULEE, StatutSC.REFUSEE, StatutSC.EXPIREE, StatutSC.REMBOURSEE,
)
# Même délai que ADM-CDE-07 (CommandeAdminViewSet.alertes)
HEURES_ECHEANCE_PROCHE = 4


# --------------------------------------------------------------------------- utilitaires de période
def debut_du_jour(moment=None):
    moment = timezone.localtime(moment)
    return timezone.make_aware(datetime.combine(moment.date(), time.min), moment.tzinfo)


def mois_precedent(moment):
    """Même jour du mois précédent (borné au dernier jour du mois, ex. 31 mars → 28/29 février)."""
    annee, mois = (moment.year, moment.month - 1) if moment.month > 1 else (moment.year - 1, 12)
    jour = min(moment.day, monthrange(annee, mois)[1])
    return moment.replace(year=annee, month=mois, day=jour)


def variation(actuel, reference):
    """Variation en % (None si la référence est nulle : pas de base de comparaison)."""
    if reference in (None, 0) or actuel is None:
        return None
    return round((actuel - reference) * 100 / reference, 1)


# --------------------------------------------------------------------------- jeux de données
def ventes():
    """Sous-commandes comptées dans le volume d'affaires, annotées de leur date de vente."""
    return (SousCommande.objects
            .filter(commande__statut_paiement__in=PAIEMENTS_VALIDES)
            .exclude(statut__in=STATUTS_EXCLUS)
            .annotate(date_vente=Coalesce("commande__paye_le", "commande__cree_le")))


def lignes_vendues():
    return (LigneCommande.objects
            .filter(sous_commande__commande__statut_paiement__in=PAIEMENTS_VALIDES)
            .exclude(sous_commande__statut__in=STATUTS_EXCLUS)
            .annotate(date_vente=Coalesce("sous_commande__commande__paye_le", "sous_commande__commande__cree_le")))


# --------------------------------------------------------------------------- ADM-TB-01
def mesures(debut, fin):
    """Indicateurs bruts sur [debut, fin[."""
    scs = ventes().filter(date_vente__gte=debut, date_vente__lt=fin)
    agg = scs.aggregate(volume=Sum("total_ttc"), commissions=Sum("commission_montant"))
    nb_commandes = scs.values("commande_id").distinct().count()
    volume = agg["volume"] or 0
    return {
        "volume_affaires": volume,
        "commandes": nb_commandes,
        "panier_moyen": round(volume / nb_commandes) if nb_commandes else 0,
        "commissions": agg["commissions"] or 0,
        "nouveaux_acheteurs": Utilisateur.objects.filter(
            is_staff=False, date_joined__gte=debut, date_joined__lt=fin).count(),
        # Pas encore de mesure d'audience (visites) : le taux de conversion sera branché avec ADM-RAP « Conversion ».
        "taux_conversion": None,
    }


def indicateurs_du_jour(maintenant=None):
    maintenant = timezone.localtime(maintenant)
    debut = debut_du_jour(maintenant)
    actuel = mesures(debut, maintenant)
    references = {
        "j1": (debut - timedelta(days=1), maintenant - timedelta(days=1)),
        "s1": (debut - timedelta(days=7), maintenant - timedelta(days=7)),
        "m1": (mois_precedent(debut), mois_precedent(maintenant)),
    }
    mesures_ref = {cle: mesures(d, f) for cle, (d, f) in references.items()}
    resultat = []
    for code, libelle, unite in (
        ("volume_affaires", "Volume d'affaires", "fcfa"),
        ("commandes", "Commandes", "nombre"),
        ("panier_moyen", "Panier moyen", "fcfa"),
        ("commissions", "Commissions", "fcfa"),
        ("nouveaux_acheteurs", "Nouveaux acheteurs", "nombre"),
        ("taux_conversion", "Taux de conversion", "pourcentage"),
    ):
        valeur = actuel[code]
        resultat.append({
            "code": code, "libelle": libelle, "unite": unite, "valeur": valeur,
            "comparaisons": {
                cle: {"valeur": m[code], "variation": variation(valeur, m[code])} for cle, m in mesures_ref.items()
            },
        })
    return {"periode": {"debut": debut, "fin": maintenant}, "indicateurs": resultat}


# --------------------------------------------------------------------------- ADM-TB-02 / ADM-TB-05
def _actions():
    """(code, libellé, rôles concernés, lien back-office, fonction de comptage)."""
    maintenant = timezone.now()
    return [
        ("candidatures", "Candidatures vendeurs à examiner", ("gestionnaire_vendeurs",), "/vendeurs?file=candidatures",
         lambda: Candidature.objects.filter(statut__in=[Candidature.Statut.ENVOYEE, Candidature.Statut.EXAMEN]).count()),
        ("fiches", "Fiches produits à modérer", ("catalogue", "moderateur"), "/moderation/fiches",
         lambda: Produit.objects.filter(statut=Produit.Statut.MODERATION).count()),
        ("offres", "Offres à modérer", ("catalogue", "moderateur"), "/moderation/offres",
         lambda: Offre.objects.filter(statut=Offre.Statut.EN_ATTENTE).count()),
        ("avis", "Avis et questions à modérer", ("moderateur", "catalogue", "service_client"), "/moderation/avis",
         lambda: (AvisProduit.objects.filter(statut=Moderation.EN_ATTENTE).count()
                  + AvisProduit.objects.filter(reponse_statut=Moderation.EN_ATTENTE).count()
                  + NoteVendeur.objects.filter(statut=Moderation.EN_ATTENTE).count()
                  + Question.objects.filter(statut=Moderation.EN_ATTENTE).count()
                  + Reponse.objects.filter(statut=Moderation.EN_ATTENTE).count()
                  + Signalement.objects.filter(traite=False).count())),
        ("acceptation_proche", "Sous-commandes non acceptées proches de l'échéance", ("service_client", "logistique"),
         "/commandes?file=acceptation_proche",
         lambda: SousCommande.objects.filter(
             statut=StatutSC.PAYEE, echeance_acceptation__lt=maintenant + timedelta(hours=HEURES_ECHEANCE_PROCHE)).count()),
        ("retard_expedition", "Sous-commandes en retard d'expédition", ("service_client", "logistique"),
         "/commandes?file=retard_expedition",
         lambda: SousCommande.objects.filter(
             statut=StatutSC.ACCEPTEE, date_expedition_promise__lt=timezone.localdate()).count()),
        ("mediations", "Réclamations en médiation", ("service_client",), "/reclamations?statut=mediation",
         lambda: Reclamation.objects.filter(statut=Reclamation.Statut.MEDIATION).count()),
        ("paiements_a_rapprocher", "Paiements à rapprocher", ("comptable",), "/paiements?file=a_rapprocher",
         lambda: Paiement.objects.filter(
             moyen__in=[Paiement.Moyen.VIREMENT, Paiement.Moyen.DEPOT],
             statut__in=[Paiement.Statut.INITIE, Paiement.Statut.EN_ATTENTE]).count()),
        ("reversements", "Cycles de reversement à valider", ("comptable",), "/finances/reversements?statut=calcule",
         lambda: CycleReversement.objects.filter(statut=CycleReversement.Statut.CALCULE).count()),
        ("tickets", "Tickets service client ouverts", ("service_client",), "/service-client/tickets",
         lambda: Ticket.objects.exclude(statut__in=[Ticket.Statut.RESOLU, Ticket.Statut.FERME]).count()),
        # « Alertes de fraude » : pas encore de moteur de détection → voir alertes() pour les anomalies.
    ]


def file_actions(user):
    """Compteurs cliquables visibles selon le rôle (Administrateur et Lecture seule voient tout)."""
    voit_tout = a_role(user) or "lecture" in roles_de(user)
    return [
        {"code": code, "libelle": libelle, "nombre": compter(), "lien": lien, "roles": list(roles)}
        for code, libelle, roles, lien, compter in _actions()
        if voit_tout or a_role(user, *roles)
    ]


# --------------------------------------------------------------------------- ADM-TB-03
def graphiques(jours=30, maintenant=None, limite=8):
    maintenant = timezone.localtime(maintenant)
    debut = debut_du_jour(maintenant) - timedelta(days=jours - 1)
    scs = ventes().filter(date_vente__gte=debut, date_vente__lte=maintenant)
    lignes = lignes_vendues().filter(date_vente__gte=debut, date_vente__lte=maintenant)

    par_jour = {
        r["jour"]: r for r in scs.annotate(jour=TruncDate("date_vente"))
        .values("jour").annotate(volume=Sum("total_ttc"), commissions=Sum("commission_montant"),
                                 commandes=Count("commande_id", distinct=True))
    }
    evolution = []
    for i in range(jours):
        jour = (debut + timedelta(days=i)).date()
        r = par_jour.get(jour, {})
        evolution.append({"date": jour, "volume": r.get("volume") or 0, "commissions": r.get("commissions") or 0,
                          "commandes": r.get("commandes") or 0})

    commandes = Commande.objects.filter(id__in=scs.values("commande_id"))
    return {
        "periode": {"debut": debut, "fin": maintenant, "jours": jours},
        "evolution": evolution,
        "categories": list(
            lignes.values(nom=F("produit__categorie__nom"))
            .annotate(montant=Sum("total_ttc"), quantite=Sum("quantite")).order_by("-montant")[:limite]),
        "top_vendeurs": list(
            scs.values("vendeur_id", nom=F("vendeur__nom_commercial"))
            .annotate(montant=Sum("total_ttc"), commandes=Count("id"), commissions=Sum("commission_montant"))
            .order_by("-montant")[:limite]),
        "top_produits": list(
            lignes.values("produit_id", nom=F("produit__titre"))
            .annotate(montant=Sum("total_ttc"), quantite=Sum("quantite")).order_by("-montant")[:limite]),
        "moyens_paiement": [
            {**r, "libelle": Commande.MoyenPaiement(r["moyen"]).label if r["moyen"] in Commande.MoyenPaiement.values
             else r["moyen"]}
            for r in commandes.values(moyen=F("moyen_paiement"))
            .annotate(commandes=Count("id"), montant=Sum("total_ttc")).order_by("-montant")
        ],
        "villes": list(
            commandes.values(ville=KeyTextTransform("ville", "adresse_livraison"))
            .annotate(commandes=Count("id"), montant=Sum("total_ttc")).order_by("-montant")[:limite]),
    }


# --------------------------------------------------------------------------- ADM-TB-04 (P2)
def alertes(maintenant=None):
    """Anomalies simples sur fenêtres glissantes. Seuils provisoires, à passer dans ADM-PAR."""
    maintenant = maintenant or timezone.now()
    resultat = []

    # Pic d'échecs de paiement : 24 h glissantes vs moyenne journalière des 7 jours précédents
    echecs = Paiement.objects.filter(statut=Paiement.Statut.ECHOUE)
    recents = echecs.filter(cree_le__gte=maintenant - timedelta(hours=24)).count()
    moyenne = echecs.filter(cree_le__gte=maintenant - timedelta(days=8),
                            cree_le__lt=maintenant - timedelta(hours=24)).count() / 7
    if recents >= 5 and recents >= 2 * max(moyenne, 1):
        resultat.append({"code": "echecs_paiement", "niveau": "erreur",
                         "message": f"{recents} échecs de paiement en 24 h (moyenne {moyenne:.1f}/jour).",
                         "lien": "/paiements?statut=echoue"})

    # Chute des commandes : 24 h glissantes vs les mêmes 24 h la semaine précédente
    base = ventes()
    n = base.filter(date_vente__gte=maintenant - timedelta(hours=24)).values("commande_id").distinct().count()
    n_ref = base.filter(date_vente__gte=maintenant - timedelta(days=8),
                        date_vente__lt=maintenant - timedelta(days=7)).values("commande_id").distinct().count()
    if n_ref >= 5 and n < n_ref / 2:
        resultat.append({"code": "chute_commandes", "niveau": "avertissement",
                         "message": f"Commandes en baisse : {n} en 24 h contre {n_ref} il y a une semaine.",
                         "lien": "/commandes"})

    # Vendeurs avec forte hausse d'annulations / refus : 7 derniers jours vs 7 précédents
    annul = SousCommande.objects.filter(statut__in=[StatutSC.ANNULEE, StatutSC.REFUSEE])
    semaine = maintenant - timedelta(days=7)
    for r in (annul.values("vendeur_id", nom=F("vendeur__nom_commercial"))
              .annotate(recent=Count("id", filter=Q(modifie_le__gte=semaine)),
                        avant=Count("id", filter=Q(modifie_le__gte=semaine - timedelta(days=7), modifie_le__lt=semaine)))
              .filter(recent__gte=3)):
        if r["recent"] >= 2 * max(r["avant"], 1):
            resultat.append({"code": "annulations_vendeur", "niveau": "avertissement",
                             "message": f"{r['nom']} : {r['recent']} annulations/refus en 7 jours ({r['avant']} la semaine d'avant).",
                             "lien": f"/vendeurs?id={r['vendeur_id']}"})

    # Prix anormaux retenus en modération (règles VOF)
    retenues = Offre.objects.filter(statut=Offre.Statut.EN_ATTENTE).exclude(motif_retenue="").count()
    if retenues:
        resultat.append({"code": "prix_anormaux", "niveau": "info",
                         "message": f"{retenues} offre(s) retenue(s) pour prix anormal ou règle de publication.",
                         "lien": "/moderation/offres"})

    # Ruptures sur les meilleures ventes (30 jours) : aucune offre active restante
    top = (lignes_vendues().filter(date_vente__gte=maintenant - timedelta(days=30))
           .values("produit_id", nom=F("produit__titre")).annotate(q=Sum("quantite")).order_by("-q")[:20])
    for r in top:
        if not Offre.objects.filter(produit_id=r["produit_id"], statut=Offre.Statut.ACTIVE).exists():
            resultat.append({"code": "rupture_top", "niveau": "avertissement",
                             "message": f"Rupture sur une meilleure vente : {r['nom']}.",
                             "lien": f"/catalogue/produits?id={r['produit_id']}"})
    return resultat


def tableau_de_bord(user, jours=30):
    return {
        **indicateurs_du_jour(),
        "file_actions": file_actions(user),
        "graphiques": graphiques(jours),
        "alertes": alertes(),
    }
