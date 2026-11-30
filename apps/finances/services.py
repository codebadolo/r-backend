from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core import montants, parametres
from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier

from .models import CycleReversement, DerogationCommission, Ecriture, Reversement, TauxCommission

TAUX_DEFAUT = Decimal("10")


def taux_commission(vendeur, categorie, date=None):
    """Dérogation vendeur (catégorie puis toutes) > taux de la catégorie ou d'un ancêtre > défaut."""
    date = date or timezone.localdate()
    chaine = ([categorie] + list(reversed(categorie.ancetres()))) if categorie else []
    derog = DerogationCommission.objects.filter(vendeur=vendeur, debut__lte=date).filter(Q(fin__isnull=True) | Q(fin__gte=date))
    for c in chaine:
        d = derog.filter(categorie=c).order_by("-debut").first()
        if d:
            return d.taux
    d = derog.filter(categorie__isnull=True).order_by("-debut").first()
    if d:
        return d.taux
    for c in chaine:
        t = TauxCommission.objects.filter(categorie=c, date_effet__lte=date).first()
        if t:
            return t.taux
        if c.taux_commission_defaut is not None:
            return c.taux_commission_defaut
    t = TauxCommission.objects.filter(categorie__isnull=True, date_effet__lte=date).first()
    return t.taux if t else TAUX_DEFAUT


def net_unitaire(offre, prix_ht=None):
    """VOF-04 : commission et net par unité, affichés pendant la saisie."""
    prix_ttc = montants.ttc(prix_ht if prix_ht is not None else offre.prix_ht, offre.taux_tva)
    taux = taux_commission(offre.vendeur, offre.produit.categorie)
    commission = montants.pourcentage(prix_ttc, taux)
    return {"prix_ttc": prix_ttc, "taux_commission": taux, "commission": commission, "net": prix_ttc - commission}


@transaction.atomic
def comptabiliser_vente(sc):
    """À la confirmation du paiement : vente et commission en attente (6.1 « Commissions »)."""
    if sc.ecritures.filter(type=Ecriture.Type.VENTE).exists():
        return
    base = sc.total_articles_ttc
    ref = sc.numero
    Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.VENTE, montant=base + sc.frais_livraison_ttc,
                            sous_commande=sc, libelle=f"Vente {ref}")
    if sc.commission_montant:
        Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.COMMISSION, montant=-sc.commission_montant,
                                sous_commande=sc, taux=sc.commission_taux, libelle=f"Commission {ref} ({sc.commission_taux} %)")
    if sc.remise_operateur_ttc:
        # ADM-MKT-03 : une promotion financée par l'opérateur ne réduit pas le montant reversé au vendeur
        Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.AJUSTEMENT, montant=sc.remise_operateur_ttc,
                                sous_commande=sc, libelle=f"Remise financée par RohStore {ref}")
    if sc.paiement_a_la_livraison:
        # VCD-11 : le vendeur encaisse lui-même ; montant déduit des prochains reversements
        Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.ENCAISSEMENT_LIVRAISON,
                                montant=-(base + sc.frais_livraison_ttc), sous_commande=sc,
                                libelle=f"Encaissé à la livraison {ref}")


def _changer_etat(sc, de, vers):
    maj = {"etat": vers}
    if vers == Ecriture.Etat.DISPONIBLE:
        maj["disponible_le"] = timezone.now()
    return Ecriture.objects.filter(sous_commande=sc, etat__in=de).update(**maj)


def rendre_disponible(sc):
    """Clôture de la sous-commande : le net devient disponible."""
    _changer_etat(sc, [Ecriture.Etat.EN_ATTENTE, Ecriture.Etat.BLOQUE], Ecriture.Etat.DISPONIBLE)


def bloquer(sc):
    _changer_etat(sc, [Ecriture.Etat.EN_ATTENTE, Ecriture.Etat.DISPONIBLE], Ecriture.Etat.BLOQUE)


def annuler_ecritures(sc):
    """Sous-commande annulée/refusée avant toute disponibilité : les écritures en attente sont neutralisées."""
    _changer_etat(sc, [Ecriture.Etat.EN_ATTENTE, Ecriture.Etat.BLOQUE], Ecriture.Etat.ANNULE)


def debiter_remboursement(sc, montant_ttc, motif, part_commission_rendue=True):
    """Remboursement : débit du vendeur (commission proportionnelle restituée)."""
    etat = Ecriture.Etat.DISPONIBLE if sc.ecritures.filter(etat=Ecriture.Etat.DISPONIBLE).exists() else \
        (Ecriture.Etat.BLOQUE if sc.ecritures.filter(etat=Ecriture.Etat.BLOQUE).exists() else Ecriture.Etat.EN_ATTENTE)
    Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.REMBOURSEMENT, montant=-montant_ttc, sous_commande=sc,
                            etat=etat, libelle=f"Remboursement {sc.numero} : {motif}")
    if part_commission_rendue and sc.commission_taux:
        Ecriture.objects.create(vendeur=sc.vendeur, type=Ecriture.Type.COMMISSION,
                                montant=montants.pourcentage(montant_ttc, sc.commission_taux), sous_commande=sc,
                                etat=etat, taux=sc.commission_taux, libelle=f"Commission restituée {sc.numero}")


def soldes(vendeur):
    """VFI-01 : en attente, disponible, reversé."""
    e = Ecriture.objects.filter(vendeur=vendeur)
    s = lambda qs: qs.aggregate(t=Sum("montant"))["t"] or 0  # noqa: E731
    return {
        "en_attente": s(e.filter(etat=Ecriture.Etat.EN_ATTENTE)),
        "bloque": s(e.filter(etat=Ecriture.Etat.BLOQUE)),
        "disponible": s(e.filter(etat=Ecriture.Etat.DISPONIBLE)),
        "reverse": -s(e.filter(type=Ecriture.Type.REVERSEMENT)),
    }


@transaction.atomic
def ajustement(vendeur, montant, motif, auteur, valideur):
    """ADM-FIN-10 : motif obligatoire, double validation (deux personnes distinctes)."""
    if not motif:
        raise RegleMetier("Motif obligatoire.")
    if valideur is None or valideur == auteur:
        raise RegleMetier("Un ajustement exige la validation d'une seconde personne.")
    e = Ecriture.objects.create(vendeur=vendeur, type=Ecriture.Type.AJUSTEMENT, montant=montant, etat=Ecriture.Etat.DISPONIBLE,
                                libelle=f"Ajustement : {motif}", auteur=auteur, valide_par=valideur,
                                disponible_le=timezone.now())
    journaliser("finances.ajustement", vendeur, auteur=auteur, motif=motif, montant=montant, valide_par=valideur.pk)
    return e


@transaction.atomic
def calculer_cycle(date=None):
    """ADM-FIN-08 : vendeurs concernés et montants ; exclusion des suspendus et des comptes en cours de changement."""
    from apps.vendeurs.models import Vendeur

    date = date or timezone.localdate()
    cycle, cree = CycleReversement.objects.select_for_update().get_or_create(date=date)
    if not cree and cycle.statut != CycleReversement.Statut.CALCULE:
        raise RegleMetier("Ce cycle a déjà été validé ou exécuté.")
    cycle.reversements.all().delete()
    seuil = parametres.get("reversement_seuil_minimum")
    total = 0
    for v in Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE):
        if v.comptes_reversement.filter(statut="en_validation").exists():
            continue
        compte = v.comptes_reversement.filter(statut="actif").first()
        dispo = soldes(v)["disponible"]
        if compte and dispo >= seuil:
            Reversement.objects.create(cycle=cycle, vendeur=v, montant=dispo, compte=compte)
            total += dispo
    cycle.total = total
    cycle.save()
    return cycle


@transaction.atomic
def valider_cycle(cycle, utilisateur):
    cycle = CycleReversement.objects.select_for_update().get(pk=cycle.pk)
    if cycle.statut != CycleReversement.Statut.CALCULE:
        raise RegleMetier("Ce cycle n'est pas à valider.")
    if cycle.valide_par is None:
        cycle.valide_par = utilisateur
        if cycle.total <= parametres.get("double_validation_seuil"):
            cycle.statut = CycleReversement.Statut.VALIDE
    elif cycle.valide_par == utilisateur:
        raise RegleMetier("La seconde validation doit être faite par une autre personne.")
    else:
        cycle.second_validateur = utilisateur
        cycle.statut = CycleReversement.Statut.VALIDE
    cycle.save()
    journaliser("finances.cycle.validation", cycle, auteur=utilisateur, total=cycle.total)
    return cycle


@transaction.atomic
def executer_cycle(cycle, utilisateur, executeur=None):
    """ADM-FIN-09 : impossible sans validation ; impossible deux fois."""
    from apps.notifications.services import notifier

    cycle = CycleReversement.objects.select_for_update().get(pk=cycle.pk)
    if cycle.statut == CycleReversement.Statut.EXECUTE:
        raise RegleMetier("Ce cycle a déjà été exécuté.")
    if cycle.statut != CycleReversement.Statut.VALIDE:
        raise RegleMetier("Le cycle doit être validé avant exécution.")
    for r in cycle.reversements.select_related("vendeur", "compte"):
        ok, reference, motif = (executeur or _executer_simulation)(r)
        r.statut = Reversement.Statut.PAYE if ok else Reversement.Statut.ECHOUE
        r.reference, r.motif_echec, r.execute_le = reference, motif, timezone.now()
        r.save()
        if ok:
            Ecriture.objects.filter(vendeur=r.vendeur, etat=Ecriture.Etat.DISPONIBLE, reversement__isnull=True) \
                .exclude(type=Ecriture.Type.REVERSEMENT).update(reversement=r)
            Ecriture.objects.create(vendeur=r.vendeur, type=Ecriture.Type.REVERSEMENT, montant=-r.montant,
                                    etat=Ecriture.Etat.DISPONIBLE, reversement=r, libelle=f"Reversement {reference}",
                                    disponible_le=timezone.now())
        notifier("reversement.resultat", r.vendeur.membres_actifs("gerant", "comptabilite"),
                 {"montant": montants.format_fcfa(r.montant), "statut": r.get_statut_display()})
    cycle.statut, cycle.execute_le = CycleReversement.Statut.EXECUTE, timezone.now()
    cycle.save()
    journaliser("finances.cycle.execution", cycle, auteur=utilisateur, total=cycle.total)
    return cycle


def _executer_simulation(reversement):
    return True, f"SIM-{reversement.pk:06d}", ""
