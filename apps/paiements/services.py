from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.comptes.telephone import masquer_telephone, normaliser_telephone
from apps.core import montants, parametres
from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier
from apps.notifications.services import notifier

from .models import Avoir, Paiement, Remboursement
from .passerelles import passerelle


def initier(commande, moyen, operateur="", numero=""):
    """PAI-01..03 / PAI-07 : (re)lancer un paiement tant que la commande n'est pas expirée."""
    from apps.commandes.models import Commande

    if commande.statut_paiement != Commande.StatutPaiement.EN_ATTENTE:
        raise RegleMetier("Cette commande n'est pas en attente de paiement.", "commande_non_payable")
    if commande.expire_le and commande.expire_le < timezone.now():
        raise RegleMetier("Le délai de paiement est dépassé : la commande a expiré.", "commande_expiree")
    if commande.approbation == Commande.Approbation.EN_ATTENTE:
        raise RegleMetier("Cette commande attend l'approbation de votre entreprise.", "approbation")
    if moyen == Paiement.Moyen.MOBILE_MONEY and not (operateur and numero):
        raise RegleMetier("Choisissez l'opérateur et saisissez le numéro Mobile Money.")
    commande.paiements.filter(statut__in=["initie", "en_attente"]).update(statut=Paiement.Statut.ECHOUE,
                                                                          motif_echec="Remplacé par une nouvelle tentative")
    p = Paiement.objects.create(
        commande=commande, moyen=moyen, operateur=operateur, montant=commande.total_ttc,
        numero_masque=masquer_telephone(normaliser_telephone(numero)) if numero else "", statut=Paiement.Statut.EN_ATTENTE,
    )
    if moyen == Paiement.Moyen.VIREMENT:
        p.reference_virement = f"VIR-{commande.numero}"
        p.save(update_fields=["reference_virement"])
        return p, {"reference_virement": p.reference_virement, "montant": commande.total_ttc,
                   "instructions": "Indiquez cette référence sur votre ordre de virement."}
    infos = passerelle().initier(p, numero)
    p.donnees_passerelle = infos
    p.save(update_fields=["donnees_passerelle"])
    return p, infos


@transaction.atomic
def confirmer(reference_interne, reference_transaction, montant, succes=True, motif="", donnees=None):
    """
    ADM-FIN-02 : appelée uniquement par le webhook signé de la passerelle. Idempotente.
    PAI-08 : un second paiement réussi sur une commande déjà payée est remboursé automatiquement.
    """
    from apps.commandes.cycle import transitionner
    from apps.commandes.models import Commande, StatutSC

    p = Paiement.objects.select_for_update().select_related("commande").filter(reference_interne=reference_interne).first()
    if p is None:
        raise RegleMetier("Paiement inconnu.", "paiement_inconnu")
    if p.statut == Paiement.Statut.REUSSI and p.reference_transaction == reference_transaction:
        return p  # notification rejouée
    if Paiement.objects.filter(reference_transaction=reference_transaction).exclude(pk=p.pk).exists():
        return p  # même transaction déjà comptée
    p.reference_transaction = reference_transaction
    p.donnees_passerelle = {**p.donnees_passerelle, "confirmation": donnees or {}}
    cde = Commande.objects.select_for_update().get(pk=p.commande_id)
    if not succes:
        p.statut, p.motif_echec = Paiement.Statut.ECHOUE, motif or "Paiement refusé"
        p.save()
        transaction.on_commit(lambda: notifier("paiement.echoue", [cde.acheteur],
                                               {"numero": cde.numero, "lien": f"/commandes/{cde.numero}/payer"}))
        return p
    if int(montant) != p.montant:
        p.statut, p.motif_echec = Paiement.Statut.ECHOUE, f"Écart de montant ({montant} reçu, {p.montant} attendu)"
        p.save()
        journaliser("paiement.ecart_montant", p, montant_recu=montant)
        return p
    p.statut, p.confirme_le = Paiement.Statut.REUSSI, timezone.now()
    p.save()
    if cde.statut_paiement == Commande.StatutPaiement.PAYEE:
        rembourser(cde, p.montant, "Paiement en double", paiement=p, automatique=True, impute_vendeur=False)
        return p
    if cde.statut_paiement != Commande.StatutPaiement.EN_ATTENTE:
        # commande expirée entre-temps : on rembourse plutôt que de vendre un stock libéré
        rembourser(cde, p.montant, "Paiement reçu après expiration de la commande", paiement=p, automatique=True,
                   impute_vendeur=False)
        return p
    cde.statut_paiement, cde.paye_le = Commande.StatutPaiement.PAYEE, timezone.now()
    cde.save(update_fields=["statut_paiement", "paye_le", "modifie_le"])
    for sc in cde.sous_commandes.filter(statut=StatutSC.ATTENTE_PAIEMENT):
        transitionner(sc, StatutSC.PAYEE, motif="Paiement confirmé")
    transaction.on_commit(lambda: notifier("commande.payee", [cde.acheteur],
                                           {"numero": cde.numero, "montant": montants.format_fcfa(cde.total_ttc)},
                                           reference=cde.numero))
    return p


@transaction.atomic
def enregistrer_hors_ligne(commande, montant, reference, banque, saisi_par, controle_par=None, justificatif=None):
    """ADM-FIN-03 : virement ou dépôt ; contrôle à deux personnes au-delà du seuil."""
    if montant >= parametres.get("double_validation_seuil") and (controle_par is None or controle_par == saisi_par):
        raise RegleMetier("Au-delà du seuil, une seconde personne doit contrôler la saisie.", "double_controle")
    p = commande.paiements.filter(moyen=Paiement.Moyen.VIREMENT, statut=Paiement.Statut.EN_ATTENTE).first() or \
        Paiement.objects.create(commande=commande, moyen=Paiement.Moyen.VIREMENT, montant=commande.total_ttc,
                                statut=Paiement.Statut.EN_ATTENTE)
    p.banque, p.saisi_par, p.controle_par = banque, saisi_par, controle_par
    if justificatif:
        p.justificatif = justificatif
    p.save()
    journaliser("paiement.hors_ligne", p, auteur=saisi_par, montant=montant, reference=reference)
    return confirmer(p.reference_interne, reference, montant, True, donnees={"saisi_par": saisi_par.pk})


@transaction.atomic
def rembourser(commande, montant, motif, sous_commande=None, paiement=None, moyen=Remboursement.Moyen.ORIGINE,
               numero="", auteur=None, automatique=False, impute_vendeur=True):
    """
    ADM-FIN-05 / 6.1 « Remboursements » : exécuté via la passerelle (ou en avoir), imputé au vendeur,
    avoir de facture émis si la sous-commande est déjà facturée.
    """
    from apps.commandes.facturation import emettre_avoir
    from apps.commandes.models import Commande, SousCommande
    from apps.finances.services import debiter_remboursement

    if montant <= 0:
        return None
    paiement = paiement or commande.paiements.filter(statut__in=[Paiement.Statut.REUSSI, Paiement.Statut.REMBOURSE_PARTIEL]).first()
    r = Remboursement.objects.create(
        commande=commande, sous_commande=sous_commande, paiement=paiement, montant=montant, moyen=moyen,
        numero=normaliser_telephone(numero) if numero else "", motif=motif, automatique=automatique,
        impute_vendeur=impute_vendeur, cree_par=auteur,
    )
    if moyen == Remboursement.Moyen.AVOIR:
        Avoir.objects.create(utilisateur=commande.acheteur, montant=montant, solde=montant,
                             expire_le=timezone.localdate() + timedelta(days=365), origine=f"{commande.numero} : {motif}")
        ok, ref = True, "AVOIR"
    else:
        ok, ref = passerelle().rembourser(r)
    r.statut = Remboursement.Statut.EXECUTE if ok else Remboursement.Statut.ECHOUE
    r.reference, r.execute_le = ref, timezone.now() if ok else None
    r.save()
    if sous_commande is not None:
        SousCommande.objects.filter(pk=sous_commande.pk).update(montant_rembourse=F("montant_rembourse") + montant)
        sous_commande.refresh_from_db()
        if impute_vendeur and sous_commande.ecritures.exclude(etat="annule").exists():
            debiter_remboursement(sous_commande, montant, motif)
        emettre_avoir(sous_commande, montant, motif)
    if paiement is not None:
        total_rembourse = sum(paiement.remboursements.filter(statut="execute").values_list("montant", flat=True))
        paiement.statut = Paiement.Statut.REMBOURSE if total_rembourse >= paiement.montant else Paiement.Statut.REMBOURSE_PARTIEL
        paiement.save(update_fields=["statut"])
        if paiement.statut == Paiement.Statut.REMBOURSE and commande.statut_paiement == Commande.StatutPaiement.PAYEE \
                and not commande.sous_commandes.exclude(statut__in=["annulee", "refusee", "expiree", "remboursee"]).exists():
            Commande.objects.filter(pk=commande.pk).update(statut_paiement=Commande.StatutPaiement.REMBOURSEE)
    if ok:
        transaction.on_commit(lambda: notifier("remboursement.effectue", [commande.acheteur],
                                               {"montant": montants.format_fcfa(montant)}, reference=commande.numero))
    journaliser("remboursement", r, auteur=auteur, motif=motif, montant=montant, automatique=automatique)
    return r
