"""Calcul des modes, coûts et dates de livraison (FIC-08, CDE-07, VLV-02/03)."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.dates import ajouter_jours_ouvres

from .models import ModeLivraison, TypeMode


def _modes_applicables(vendeur, ville, quartier=None):
    qs = ModeLivraison.objects.filter(actif=True).prefetch_related("tranches", "villes")
    propres = qs.filter(vendeur=vendeur)
    modes = propres if propres.exists() else qs.filter(vendeur__isnull=True)
    modes = modes.filter(Q(villes__isnull=True) | Q(villes=ville)).distinct()
    if quartier is not None:
        modes = modes.exclude(quartiers_exclus=quartier)
    if vendeur is not None and not vendeur.adresse_retrait:
        modes = modes.exclude(type=TypeMode.RETRAIT)
    return modes


def cout(mode, montant_ttc, poids_kg=None):
    if mode.gratuit_a_partir_de is not None and montant_ttc >= mode.gratuit_a_partir_de:
        return 0
    if mode.type == TypeMode.RETRAIT:
        return 0
    if mode.type_tarif == ModeLivraison.TypeTarif.FIXE:
        return mode.tarif_fixe
    base = Decimal(montant_ttc) if mode.type_tarif == ModeLivraison.TypeTarif.MONTANT else Decimal(poids_kg or 0)
    for t in mode.tranches.all():
        if base >= t.borne_min and (t.borne_max is None or base < t.borne_max):
            return t.prix
    return mode.tarif_fixe


def dates_estimees(mode, delai_expedition_jours, maintenant=None):
    maintenant = timezone.localtime(maintenant or timezone.now())
    depart = maintenant.date()
    if mode.heure_limite and maintenant.time() > mode.heure_limite:
        depart += timedelta(days=1)
    expedition = ajouter_jours_ouvres(depart, delai_expedition_jours) if delai_expedition_jours else depart
    date_min = ajouter_jours_ouvres(expedition, mode.delai_jours) if mode.delai_jours else expedition
    return expedition, date_min, ajouter_jours_ouvres(date_min, 2)


def options_livraison(vendeur, ville, montant_ttc, poids_kg=None, quartier=None, delai_expedition_jours=1):
    if ville is None:
        return []
    options = []
    for mode in _modes_applicables(vendeur, ville, quartier):
        expedition, dmin, dmax = dates_estimees(mode, delai_expedition_jours)
        options.append({
            "mode_id": mode.id, "type": mode.type, "nom": mode.nom or mode.get_type_display(),
            "cout_ttc": cout(mode, montant_ttc, poids_kg), "delai_jours": mode.delai_jours,
            "expedition_prevue": expedition, "date_min": dmin, "date_max": dmax,
        })
    options.sort(key=lambda o: (o["cout_ttc"], o["delai_jours"]))
    return options


def meilleure_option_livraison(vendeur, ville, montant_ttc, quantite=1, poids_kg=None):
    """Option la moins chère (présélectionnée — CDE-07), hors retrait si une livraison existe."""
    options = options_livraison(vendeur, ville, montant_ttc, poids_kg)
    livrees = [o for o in options if o["type"] != TypeMode.RETRAIT]
    return (livrees or options or [None])[0]
