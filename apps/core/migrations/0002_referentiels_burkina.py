"""Référentiels initiaux (Burkina Faso) et rôles opérateur (annexe A). Modifiables ensuite par l'administrateur."""
from datetime import date

from django.db import migrations

VILLES = [
    ("Ouagadougou", "Centre", ["Ouaga 2000", "Patte d'Oie", "Gounghin", "Dassasgho", "Tampouy", "Cissin", "Pissy",
                               "Zogona", "Wemtenga", "Koulouba", "Kalgondin", "Tanghin", "Larlé", "Somgandé", "Karpala"]),
    ("Bobo-Dioulasso", "Hauts-Bassins", ["Koko", "Sarfalao", "Accart-Ville", "Dogona", "Belle-Ville", "Lafiabougou"]),
    ("Koudougou", "Centre-Ouest", []),
    ("Banfora", "Cascades", []),
    ("Ouahigouya", "Nord", []),
    ("Kaya", "Centre-Nord", []),
    ("Tenkodogo", "Centre-Est", []),
    ("Fada N'Gourma", "Est", []),
    ("Dédougou", "Boucle du Mouhoun", []),
    ("Ziniaré", "Plateau-Central", []),
]

FERIES_2026 = [
    (date(2026, 1, 1), "Jour de l'an"),
    (date(2026, 1, 3), "Anniversaire du soulèvement populaire"),
    (date(2026, 3, 8), "Journée internationale de la femme"),
    (date(2026, 3, 20), "Ramadan — Aïd el-Fitr (date à confirmer)"),
    (date(2026, 4, 6), "Lundi de Pâques"),
    (date(2026, 5, 1), "Fête du travail"),
    (date(2026, 5, 14), "Ascension"),
    (date(2026, 5, 27), "Tabaski — Aïd el-Kébir (date à confirmer)"),
    (date(2026, 8, 5), "Fête de l'indépendance"),
    (date(2026, 8, 15), "Assomption"),
    (date(2026, 8, 26), "Maouloud (date à confirmer)"),
    (date(2026, 10, 31), "Anniversaire de l'insurrection populaire"),
    (date(2026, 11, 1), "Toussaint"),
    (date(2026, 12, 11), "Fête nationale"),
    (date(2026, 12, 25), "Noël"),
]

MOTIFS = {
    "refus_commande": [("rupture", "Rupture de stock"), ("erreur_prix", "Erreur de prix"),
                       ("adresse", "Adresse non desservie"), ("autre", "Autre")],
    "refus_devis": [("prix", "Prix trop élevé"), ("delai", "Délai trop long"), ("besoin_annule", "Besoin annulé"),
                    ("autre_fournisseur", "Autre fournisseur"), ("autre", "Autre")],
    "refus_contenu": [("image", "Image non conforme"), ("categorie", "Catégorie erronée"), ("doublon", "Doublon"),
                      ("interdit", "Produit interdit"), ("prix", "Prix anormal"), ("injurieux", "Propos injurieux"),
                      ("donnees_perso", "Données personnelles"), ("publicite", "Publicité"), ("hors_sujet", "Sans rapport")],
    "echec_livraison": [("absent", "Absent"), ("injoignable", "Injoignable"), ("adresse", "Adresse introuvable"),
                        ("refus", "Refus du colis")],
}

ROLES = ["admin", "gestionnaire_vendeurs", "catalogue", "moderateur", "service_client", "comptable", "logistique",
         "marketing", "commercial", "lecture"]


def charger(apps, schema_editor):
    Pays = apps.get_model("core", "Pays")
    Ville = apps.get_model("core", "Ville")
    Quartier = apps.get_model("core", "Quartier")
    Zone = apps.get_model("core", "ZoneTarifaire")
    bf, _ = Pays.objects.get_or_create(code="BF", defaults={"nom": "Burkina Faso"})
    for code, nom in [("CI", "Côte d'Ivoire"), ("ML", "Mali"), ("NE", "Niger"), ("GH", "Ghana"), ("TG", "Togo"),
                      ("BJ", "Bénin"), ("SN", "Sénégal"), ("FR", "France")]:
        Pays.objects.get_or_create(code=code, defaults={"nom": nom})
    zone_ouaga, _ = Zone.objects.get_or_create(nom="Ouagadougou")
    zone_grandes, _ = Zone.objects.get_or_create(nom="Grandes villes")
    zone_autres, _ = Zone.objects.get_or_create(nom="Autres villes")
    for i, (nom, _region, quartiers) in enumerate(VILLES):
        zone = zone_ouaga if nom == "Ouagadougou" else (zone_grandes if nom == "Bobo-Dioulasso" else zone_autres)
        ville, _ = Ville.objects.get_or_create(nom=nom, pays=bf, defaults={"zone": zone, "ordre": i})
        for q in quartiers:
            Quartier.objects.get_or_create(ville=ville, nom=q)
    for nom in ["Entreprise individuelle", "SARL", "SARLU", "SA", "SAS", "SASU", "GIE", "Société coopérative",
                "Association", "ONG", "Établissement public"]:
        apps.get_model("core", "FormeJuridique").objects.get_or_create(nom=nom)
    for nom in ["Régime du réel normal d'imposition (RNI)", "Régime du réel simplifié d'imposition (RSI)",
                "Contribution des microentreprises (CME)"]:
        apps.get_model("core", "RegimeFiscal").objects.get_or_create(nom=nom)
    for nom in ["Direction des grandes entreprises (DGE)", "Direction des moyennes entreprises du Centre (DME-C)",
                "Direction des moyennes entreprises des Hauts-Bassins", "Centre des impôts de Ouagadougou",
                "Centre des impôts de Bobo-Dioulasso"]:
        apps.get_model("core", "DivisionFiscale").objects.get_or_create(nom=nom)
    JourFerie = apps.get_model("core", "JourFerie")
    for d, libelle in FERIES_2026:
        JourFerie.objects.get_or_create(date=d, defaults={"libelle": libelle})
    Motif = apps.get_model("core", "Motif")
    for usage, lst in MOTIFS.items():
        for code, libelle in lst:
            Motif.objects.get_or_create(usage=usage, code=code, defaults={"libelle": libelle})
    Group = apps.get_model("auth", "Group")
    for r in ROLES:
        Group.objects.get_or_create(name=r)


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
