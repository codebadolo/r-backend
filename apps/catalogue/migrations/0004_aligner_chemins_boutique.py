"""Aligne les catégories existantes sur l'arborescence du méga-menu de la boutique (Projet-RohStore,
src/donnees/arborescence.js). Seules les catégories présentes sont touchées ; les nouvelles
catégories se règlent dans le back-office (champ « chemin boutique »)."""
from django.db import migrations

CHEMINS = {
    "ordinateurs-portables": "informatique/ordinateurs/ordinateurs-portables",
    "points-dacces-wi-fi": "reseau/wi-fi/points-d-acces",
    "routeurs-et-passerelles": "reseau/routage-et-securite",
    "batteries-donduleur": "energie-et-onduleurs/batteries/batteries-onduleur",
}


def aligner(apps, schema_editor):
    Categorie = apps.get_model("catalogue", "Categorie")
    for slug, chemin in CHEMINS.items():
        Categorie.objects.filter(slug=slug, chemin_boutique="").update(chemin_boutique=chemin)


def annuler(apps, schema_editor):
    Categorie = apps.get_model("catalogue", "Categorie")
    Categorie.objects.filter(slug__in=CHEMINS, chemin_boutique__in=CHEMINS.values()).update(chemin_boutique="")


class Migration(migrations.Migration):
    dependencies = [("catalogue", "0003_categorie_chemin_boutique")]
    operations = [migrations.RunPython(aligner, annuler)]
