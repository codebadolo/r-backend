from django.db import transaction
from django.utils import timezone

from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier
from apps.core.models import DocumentLegal
from apps.notifications.services import notifier

from .models import (
    Candidature, CompteReversement, DocumentVendeur, HistoriqueCandidature, MembreVendeur, Vendeur,
)

DOCUMENTS_OBLIGATOIRES = {
    DocumentVendeur.Type.RCCM, DocumentVendeur.Type.IFU, DocumentVendeur.Type.ID_RECTO,
    DocumentVendeur.Type.ID_VERSO, DocumentVendeur.Type.JUSTIF_REVERSEMENT,
}
CONTRATS_OBLIGATOIRES = {
    DocumentLegal.Type.CGV_VENDEURS, DocumentLegal.Type.CHARTE_QUALITE, DocumentLegal.Type.GRILLE_COMMISSIONS,
}


def _historiser(candidature, auteur, commentaire=""):
    HistoriqueCandidature.objects.create(
        candidature=candidature, statut=candidature.statut, auteur=auteur, commentaire=commentaire)


@transaction.atomic
def creer_candidature(utilisateur, **donnees):
    """VKY-02 : le compte reste en mode « candidature » jusqu'à validation."""
    vendeur = Vendeur.objects.create(statut=Vendeur.Statut.CANDIDATURE, **donnees)
    MembreVendeur.objects.create(vendeur=vendeur, utilisateur=utilisateur, role=MembreVendeur.Role.GERANT)
    cand = Candidature.objects.create(vendeur=vendeur)
    _historiser(cand, utilisateur, "Création du dossier")
    return vendeur


def manques_dossier(vendeur):
    manques = []
    types = set(vendeur.documents.exclude(statut__in=["refuse", "remplace"]).values_list("type", flat=True))
    for t in DOCUMENTS_OBLIGATOIRES - types:
        manques.append(f"Document manquant : {DocumentVendeur.Type(t).label}")
    acceptes = set(vendeur.contrats.values_list("document__type", flat=True))
    for t in CONTRATS_OBLIGATOIRES - acceptes:
        manques.append(f"Contrat à accepter : {DocumentLegal.Type(t).label}")
    for champ, libelle in [("raison_sociale", "Raison sociale"), ("rccm", "RCCM"), ("ifu", "IFU"), ("ville", "Ville")]:
        if not getattr(vendeur, champ):
            manques.append(f"Champ obligatoire : {libelle}")
    if not vendeur.comptes_reversement.exclude(statut="refuse").exists():
        manques.append("Compte de reversement à renseigner")
    return manques


def soumettre(vendeur, auteur):
    cand = vendeur.candidature
    if cand.statut not in (Candidature.Statut.BROUILLON, Candidature.Statut.COMPLEMENTS):
        raise RegleMetier("Ce dossier a déjà été envoyé.")
    manques = manques_dossier(vendeur)
    if manques:
        raise RegleMetier("Dossier incomplet : " + " ; ".join(manques), "dossier_incomplet")
    cand.statut = Candidature.Statut.ENVOYEE
    cand.envoyee_le = timezone.now()
    cand.save()
    _historiser(cand, auteur, "Dossier envoyé")
    notifier("vendeur.candidature", vendeur.membres_actifs("gerant"), {"statut": "reçue"})
    return cand


def doublons(vendeur):
    """ADM-VEN-02 : même RCCM, IFU, téléphone ou compte de reversement qu'un autre vendeur."""
    autres = Vendeur.objects.exclude(pk=vendeur.pk)
    res = {}
    if vendeur.rccm:
        res["rccm"] = list(autres.filter(rccm=vendeur.rccm).values("id", "nom_commercial", "statut"))
    if vendeur.ifu:
        res["ifu"] = list(autres.filter(ifu=vendeur.ifu).values("id", "nom_commercial", "statut"))
    numeros = list(vendeur.comptes_reversement.exclude(numero="").values_list("numero", flat=True))
    if numeros:
        res["compte_reversement"] = list(
            CompteReversement.objects.filter(numero__in=numeros).exclude(vendeur=vendeur)
            .values("vendeur_id", "vendeur__nom_commercial"))
    return {k: v for k, v in res.items() if v}


@transaction.atomic
def decider(vendeur, decision, auteur, message="", points=None, definitif=False):
    """ADM-VEN-03 : valider, demander des compléments, refuser."""
    cand = vendeur.candidature
    if cand.statut not in (Candidature.Statut.ENVOYEE, Candidature.Statut.EXAMEN):
        raise RegleMetier("Seul un dossier envoyé ou en examen peut faire l'objet d'une décision.")
    cand.examinateur = auteur
    cand.decide_le = timezone.now()
    if decision == "valider":
        actifs = Vendeur.objects.exclude(pk=vendeur.pk).exclude(statut__in=[Vendeur.Statut.CANDIDATURE, Vendeur.Statut.FERME])
        if actifs.filter(rccm=vendeur.rccm).exists() or actifs.filter(ifu=vendeur.ifu).exists():
            raise RegleMetier("Ce RCCM ou cet IFU est déjà rattaché à un vendeur actif.", "doublon_kyc")
        cand.statut = Candidature.Statut.VALIDEE
        vendeur.statut = Vendeur.Statut.ESSAI
        vendeur.save(update_fields=["statut", "modifie_le"])
        vendeur.documents.filter(statut="en_attente").update(statut="valide")
        vendeur.comptes_reversement.filter(statut="en_validation").update(statut="actif", valide_par=auteur)
    elif decision == "complements":
        cand.statut = Candidature.Statut.COMPLEMENTS
        cand.points_a_corriger = points or []
        cand.message_operateur = message
    elif decision == "refuser":
        cand.statut = Candidature.Statut.REFUSEE
        cand.motif_refus = message
        cand.refus_definitif = definitif
    else:
        raise RegleMetier("Décision inconnue.")
    cand.save()
    _historiser(cand, auteur, message)
    journaliser(f"vendeur.candidature.{decision}", vendeur, auteur=auteur, motif=message)
    notifier("vendeur.candidature", vendeur.membres_actifs("gerant"), {"statut": cand.get_statut_display()})
    return cand


def changer_statut(vendeur, statut, auteur, motif, fin=None):
    """ADM-VEN-07 : motif obligatoire, notification au vendeur."""
    if not motif:
        raise RegleMetier("Le motif est obligatoire.")
    if statut not in Vendeur.Statut.values or statut == Vendeur.Statut.CANDIDATURE:
        raise RegleMetier("Statut invalide.")
    ancien = vendeur.statut
    vendeur.statut, vendeur.statut_motif, vendeur.statut_fin = statut, motif, fin
    vendeur.save(update_fields=["statut", "statut_motif", "statut_fin", "modifie_le"])
    journaliser("vendeur.statut", vendeur, auteur=auteur, motif=motif, avant=ancien, apres=statut)
    notifier("vendeur.statut", vendeur.membres_actifs(), {"statut": vendeur.get_statut_display(), "motif": motif})


@transaction.atomic
def valider_compte_reversement(compte, auteur, accepte=True):
    if compte.statut != CompteReversement.Statut.EN_VALIDATION:
        raise RegleMetier("Ce compte n'est pas en validation.")
    if accepte and not compte.confirme_par_code:
        raise RegleMetier("Le gérant doit d'abord confirmer le changement par code.")
    if accepte:
        compte.vendeur.comptes_reversement.filter(statut="actif").update(statut="remplace")
        compte.statut = CompteReversement.Statut.ACTIF
    else:
        compte.statut = CompteReversement.Statut.REFUSE
    compte.valide_par = auteur
    compte.save()
    journaliser("vendeur.compte_reversement." + ("valide" if accepte else "refuse"), compte.vendeur, auteur=auteur)
