"""Jours ouvrés (hors dimanches et jours fériés — VCD-04, VLV-03, ADM-LOG-07)."""
from datetime import date, timedelta


def jours_feries(debut: date, fin: date) -> set:
    from .models import JourFerie

    return set(JourFerie.objects.filter(date__range=(debut, fin)).values_list("date", flat=True))


def est_ouvre(jour: date, feries: set, jours_fermes=(6,)) -> bool:
    return jour.weekday() not in jours_fermes and jour not in feries


def ajouter_jours_ouvres(depart: date, nb_jours: int, jours_fermes=(6,)) -> date:
    feries = jours_feries(depart, depart + timedelta(days=nb_jours * 2 + 14))
    jour = depart
    restants = nb_jours
    while restants > 0:
        jour += timedelta(days=1)
        if est_ouvre(jour, feries, jours_fermes):
            restants -= 1
    return jour
