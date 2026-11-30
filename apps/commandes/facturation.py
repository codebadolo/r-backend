"""Génération des factures et avoirs (ADM-FAC-01..03)."""
from django.db import transaction

from apps.core import parametres
from apps.core.numerotation import prochain

from .models import Facture


def _identite_vendeur(v):
    return {
        "raison_sociale": v.raison_sociale or v.nom_commercial, "adresse": v.adresse, "rccm": v.rccm, "ifu": v.ifu,
        "regime_fiscal": str(v.regime_fiscal or ""), "assujetti_tva": v.assujetti_tva,
    }


def _numero(vendeur, prefixe):
    cle = f"facture:{vendeur.pk if vendeur else 'rohstore'}"
    from django.utils import timezone

    return f"{prefixe}-{timezone.localdate():%Y}-{prochain(cle):06d}"


@transaction.atomic
def facturer(sc):
    if sc.factures.filter(type=Facture.Type.VENTE).exists():
        return sc.factures.get(type=Facture.Type.VENTE)
    cde = sc.commande
    lignes, tva_par_taux = [], {}
    for l in sc.lignes.all():
        q = l.quantite_effective
        if not q:
            continue
        ratio = q / l.quantite
        ht, tva = round(l.total_ht * ratio), round(l.total_tva * ratio)
        lignes.append({"designation": l.titre, "reference": l.reference_fabricant, "quantite": q,
                       "prix_unitaire_ht": l.prix_unitaire_ht, "remise_unitaire_ht": l.prix_public_ht - l.prix_unitaire_ht,
                       "taux_tva": str(l.taux_tva), "total_ht": ht, "total_tva": tva})
        tva_par_taux[str(l.taux_tva)] = tva_par_taux.get(str(l.taux_tva), 0) + tva
    if sc.frais_livraison_ttc:
        lignes.append({"designation": f"Livraison — {sc.mode_livraison_nom}", "quantite": 1,
                       "prix_unitaire_ht": sc.frais_livraison_ttc, "taux_tva": "0", "total_ht": sc.frais_livraison_ttc,
                       "total_tva": 0})
    if sc.remise_ttc:
        lignes.append({"designation": "Remise (code promo)", "quantite": 1, "prix_unitaire_ht": -sc.remise_ttc,
                       "taux_tva": "0", "total_ht": -sc.remise_ttc, "total_tva": 0})
    total_ht = sum(x["total_ht"] for x in lignes)
    total_tva = sum(x["total_tva"] for x in lignes)
    destinataire = dict(cde.adresse_facturation)
    return Facture.objects.create(
        type=Facture.Type.VENTE, numero=_numero(sc.vendeur, "F"), emetteur_vendeur=sc.vendeur, sous_commande=sc,
        emetteur=_identite_vendeur(sc.vendeur), destinataire=destinataire, lignes=lignes, total_ht=total_ht,
        total_tva=total_tva, total_ttc=total_ht + total_tva,
        tva_par_taux=tva_par_taux, moyen_paiement=cde.get_moyen_paiement_display(), reference_client=cde.reference_client,
    )


def facturer_si_parametre(sc, moment):
    if parametres.get("facturation_moment") == moment:
        facturer(sc)


@transaction.atomic
def emettre_avoir(sc, montant_ttc, motif):
    """ADM-FAC-03 : avoir généré automatiquement pour tout remboursement après facturation."""
    origine = sc.factures.filter(type=Facture.Type.VENTE).first()
    if origine is None:
        return None
    return Facture.objects.create(
        type=Facture.Type.AVOIR, numero=_numero(sc.vendeur, "AV"), emetteur_vendeur=sc.vendeur, sous_commande=sc,
        facture_origine=origine, emetteur=origine.emetteur, destinataire=origine.destinataire,
        lignes=[{"designation": f"Avoir sur {origine.numero} : {motif}", "quantite": 1, "total_ht": -montant_ttc, "total_tva": 0}],
        total_ht=-montant_ttc, total_tva=0, total_ttc=-montant_ttc, moyen_paiement=origine.moyen_paiement,
        reference_client=origine.reference_client,
    )
