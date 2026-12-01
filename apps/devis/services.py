from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core import montants, parametres
from apps.core.exceptions import RegleMetier
from apps.core.numerotation import prochain
from apps.notifications.services import notifier

from .models import DemandeDevis, Devis, LigneDevis


def _destinataires_equipe():
    from django.contrib.auth import get_user_model

    return list(get_user_model().objects.filter(is_staff=True, is_active=True, groups__name="commercial"))


@transaction.atomic
def envoyer(demande):
    """DEM-05 : répartition automatique entre vendeurs ou vers l'équipe commerciale."""
    from apps.offres.services import meilleure_offre

    if demande.statut != DemandeDevis.Statut.BROUILLON:
        raise RegleMetier("Cette demande a déjà été envoyée.")
    lignes = list(demande.lignes.select_related("offre__vendeur", "produit"))
    if not lignes:
        raise RegleMetier("Ajoutez au moins une ligne à votre demande.")
    demande.numero = demande.numero or f"DV{timezone.localdate():%y%m}-{prochain('devis'):05d}"
    echeance = timezone.now() + timedelta(hours=parametres.get("delai_reponse_devis_heures"))
    a_rohstore = demande.confier_rohstore or any(l.est_libre for l in lignes)
    par_vendeur = {}
    for l in lignes:
        if a_rohstore:
            l.transmise_rohstore = True
        else:
            vendeur = (l.offre.vendeur if l.offre_id else None) or l.vendeur_souhaite
            if vendeur is None and l.produit_id:
                best = meilleure_offre(l.produit, demande.ville)
                vendeur = best["offre"].vendeur if best else None
            if vendeur is None:
                l.transmise_rohstore = True
            else:
                l.transmise_a = vendeur
                par_vendeur.setdefault(vendeur, []).append(l)
        l.save()
    if a_rohstore or any(l.transmise_rohstore for l in lignes):
        restantes = [l for l in lignes if l.transmise_rohstore]
        d = Devis.objects.create(demande=demande, vendeur=None, echeance_reponse=echeance)
        _initialiser_lignes(d, restantes)
        transaction.on_commit(lambda: notifier("devis.nouvelle_demande", _destinataires_equipe(), {"numero": demande.numero}))
    for vendeur, ls in par_vendeur.items():
        d = Devis.objects.create(demande=demande, vendeur=vendeur, echeance_reponse=echeance)
        _initialiser_lignes(d, ls)
        transaction.on_commit(lambda v=vendeur: notifier("devis.nouvelle_demande", v.membres_actifs("gerant", "commandes"),
                                                         {"numero": demande.numero}))
    demande.statut, demande.envoyee_le = DemandeDevis.Statut.ENVOYEE, timezone.now()
    demande.save()
    return demande


def _offre_du_vendeur(vendeur, produit):
    """Offre que le vendeur propose sur ce produit (neuve d'abord) : la ligne du devis doit pouvoir être commandée."""
    from apps.offres.models import Offre

    offres = Offre.objects.achetables().filter(vendeur=vendeur, produit=produit)
    return offres.filter(etat="neuf").first() or offres.first()


def _initialiser_lignes(devis, lignes):
    for l in lignes:
        offre = l.offre if l.offre_id else None
        if offre is None and devis.vendeur_id and l.produit_id:
            # Demande sur un produit sans offre précise, attribuée à ce vendeur (meilleure offre ou vendeur souhaité)
            offre = _offre_du_vendeur(devis.vendeur, l.produit)
        LigneDevis.objects.create(
            devis=devis, ligne_demande=l, offre=offre, quantite=l.quantite,
            prix_unitaire_ht=offre.prix_ht if offre else None,  # point de départ : le prix public du vendeur
            designation=l.produit.titre if l.produit_id else (l.designation or l.reference),
            taux_tva=offre.taux_tva if offre else 18,
        )


def maj_statut_demande(demande):
    statuts = list(demande.devis.exclude(statut__in=[Devis.Statut.REMPLACE, Devis.Statut.REPRIS]).values_list("statut", flat=True))
    if not statuts or demande.statut in (DemandeDevis.Statut.ANNULEE,):
        return
    if all(s == Devis.Statut.ACCEPTE for s in statuts) or (Devis.Statut.ACCEPTE in statuts and
                                                            all(s in (Devis.Statut.ACCEPTE, Devis.Statut.REFUSE) for s in statuts)):
        nouveau = DemandeDevis.Statut.ACCEPTEE
    elif all(s == Devis.Statut.REFUSE for s in statuts):
        nouveau = DemandeDevis.Statut.REFUSEE
    elif all(s == Devis.Statut.EXPIRE for s in statuts):
        nouveau = DemandeDevis.Statut.EXPIREE
    elif all(s in (Devis.Statut.ENVOYE, Devis.Statut.ACCEPTE, Devis.Statut.REFUSE) for s in statuts):
        nouveau = DemandeDevis.Statut.DEVIS_RECU
    elif any(s == Devis.Statut.ENVOYE for s in statuts):
        nouveau = DemandeDevis.Statut.PARTIELLEMENT_REPONDUE
    else:
        nouveau = DemandeDevis.Statut.EN_COURS
    DemandeDevis.objects.filter(pk=demande.pk).update(statut=nouveau)


@transaction.atomic
def emettre(devis, auteur):
    """VDV-03 : envoi au client (aucune ligne non chiffrée sauf déclinée)."""
    if devis.statut not in (Devis.Statut.A_REPONDRE, Devis.Statut.MODIFICATION_DEMANDEE):
        raise RegleMetier("Ce devis ne peut plus être envoyé.")
    for l in devis.lignes.all():
        if not l.declinee and not l.prix_unitaire_ht:
            raise RegleMetier(f"Indiquez un prix pour « {l.designation} » ou déclinez la ligne.")
        if not l.declinee and devis.vendeur_id and l.offre_id is None:
            raise RegleMetier(f"« {l.designation} » ne correspond à aucune de vos offres : créez l'offre ou déclinez la ligne.")
        if l.declinee and not l.motif_declin:
            raise RegleMetier("Le motif est obligatoire pour une ligne déclinée.")
    if devis.statut == Devis.Statut.MODIFICATION_DEMANDEE:
        devis = nouvelle_version(devis)
    devis.statut, devis.envoye_le = Devis.Statut.ENVOYE, timezone.now()
    devis.valide_jusqu_au = devis.valide_jusqu_au or timezone.localdate() + timedelta(days=parametres.get("validite_devis_jours"))
    devis.save()
    maj_statut_demande(devis.demande)
    transaction.on_commit(lambda: notifier("devis.recu", [devis.demande.acheteur], {"numero": devis.demande.numero}))
    return devis


@transaction.atomic
def nouvelle_version(devis):
    """DEM-09 / VDV-05 : les versions sont numérotées et l'historique conservé."""
    nouveau = Devis.objects.create(
        demande=devis.demande, vendeur=devis.vendeur, version=devis.version + 1, precedent=devis,
        frais_livraison_ttc=devis.frais_livraison_ttc, conditions_paiement=devis.conditions_paiement,
        message=devis.message, valide_jusqu_au=None,
    )
    for l in devis.lignes.all():
        l.pk = None
        l.devis = nouveau
        l.save()
    devis.statut = Devis.Statut.REMPLACE
    devis.save(update_fields=["statut"])
    return nouveau


def demander_modification(devis, message, prix_cibles=None):
    if devis.statut != Devis.Statut.ENVOYE:
        raise RegleMetier("Seul un devis reçu peut faire l'objet d'une demande de modification.")
    devis.statut, devis.demande_modification, devis.prix_cibles = Devis.Statut.MODIFICATION_DEMANDEE, message, prix_cibles or {}
    devis.save()
    destinataires = devis.vendeur.membres_actifs("gerant", "commandes") if devis.vendeur else _destinataires_equipe()
    notifier("devis.decision", destinataires, {"numero": devis.demande.numero, "decision": "modification demandée"})


def refuser(devis, motif):
    if devis.statut != Devis.Statut.ENVOYE:
        raise RegleMetier("Seul un devis reçu peut être refusé.")
    if not motif:
        raise RegleMetier("Le motif de refus est obligatoire.")
    devis.statut, devis.motif_refus = Devis.Statut.REFUSE, motif
    devis.save()
    maj_statut_demande(devis.demande)
    destinataires = devis.vendeur.membres_actifs("gerant", "commandes") if devis.vendeur else _destinataires_equipe()
    notifier("devis.decision", destinataires, {"numero": devis.demande.numero, "decision": "refusé"})


@transaction.atomic
def accepter(devis, acheteur, lignes_ids, adresse_livraison, moyen_paiement, accepte_cgv, adresse_facturation=None,
             reference_client=""):
    """
    DEM-10 : acceptation totale ou partielle ; crée une commande au prix négocié, sans recalcul au prix public.
    Le prix est garanti jusqu'à la date de validité, dans la limite de la quantité devisée.
    """
    from apps.commandes.creation import creer_commande

    if devis.statut != Devis.Statut.ENVOYE:
        raise RegleMetier("Ce devis ne peut pas être accepté.")
    if devis.valide_jusqu_au and devis.valide_jusqu_au < timezone.localdate():
        raise RegleMetier("Ce devis a expiré : redemandez-le.", "devis_expire")
    if devis.vendeur is None:
        raise RegleMetier("Ce devis consolidé doit être transformé par l'équipe commerciale en offres vendeurs.")
    lignes = devis.lignes.filter(declinee=False, offre__isnull=False)
    if lignes_ids:
        lignes = lignes.filter(pk__in=lignes_ids)
    lignes = list(lignes.select_related("offre__vendeur", "offre__produit"))
    if not lignes:
        raise RegleMetier("Aucune ligne acceptable sélectionnée.")
    prix = {l.offre_id: l.prix_net_ht for l in lignes}
    cde = creer_commande(
        acheteur, [(l.offre, l.quantite) for l in lignes], adresse_livraison, moyen_paiement, adresse_facturation,
        reference_client=reference_client, accepte_cgv=accepte_cgv, prix_negocies=prix, devis=devis,
        entreprise=devis.demande.entreprise,
    )
    if devis.frais_livraison_ttc:
        # Les frais du devis remplacent ceux du barème
        sc = cde.sous_commandes.get()
        ecart = devis.frais_livraison_ttc - sc.frais_livraison_ttc
        sc.frais_livraison_ttc = devis.frais_livraison_ttc
        sc.total_ttc += ecart
        sc.save()
        cde.total_livraison += ecart
        cde.total_ttc += ecart
        cde.save()
    devis.statut = Devis.Statut.ACCEPTE
    devis.save(update_fields=["statut"])
    maj_statut_demande(devis.demande)
    transaction.on_commit(lambda: notifier("devis.decision", devis.vendeur.membres_actifs("gerant", "commandes"),
                                           {"numero": devis.demande.numero, "decision": "accepté"}))
    return cde


def traiter_echeances_devis(maintenant=None):
    """Expiration, relance 2 jours avant (DEM-13), reprise par RohStore après délai de réponse."""
    maintenant = maintenant or timezone.now()
    aujourd_hui = timezone.localdate()
    for d in Devis.objects.filter(statut=Devis.Statut.ENVOYE, valide_jusqu_au__lt=aujourd_hui):
        d.statut = Devis.Statut.EXPIRE
        d.save(update_fields=["statut"])
        maj_statut_demande(d.demande)
    for d in Devis.objects.filter(statut=Devis.Statut.ENVOYE, relance_expiration_envoyee=False,
                                  valide_jusqu_au__lte=aujourd_hui + timedelta(days=2)):
        notifier("devis.expire_bientot", [d.demande.acheteur], {"numero": d.demande.numero, "date": f"{d.valide_jusqu_au:%d/%m/%Y}"})
        Devis.objects.filter(pk=d.pk).update(relance_expiration_envoyee=True)
    for d in Devis.objects.filter(statut=Devis.Statut.A_REPONDRE, vendeur__isnull=False, echeance_reponse__lt=maintenant):
        d.statut = Devis.Statut.REPRIS
        d.save(update_fields=["statut"])
        repris = Devis.objects.create(demande=d.demande, vendeur=None, precedent=d)
        for l in d.lignes.all():
            l.pk, l.devis = None, repris
            l.save()
        notifier("devis.nouvelle_demande", _destinataires_equipe(), {"numero": f"{d.demande.numero} (repris)"})


def total(devis):
    ht = sum((l.prix_net_ht or 0) * l.quantite for l in devis.lignes.all() if not l.declinee)
    ttc = sum(montants.ttc((l.prix_net_ht or 0) * l.quantite, l.taux_tva) for l in devis.lignes.all() if not l.declinee)
    return {"ht": ht, "ttc": ttc + devis.frais_livraison_ttc}
