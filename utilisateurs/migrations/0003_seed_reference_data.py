from django.db import migrations


def seed_data(apps, schema_editor):
    Pays = apps.get_model('utilisateurs', 'Pays')
    FormeJuridique = apps.get_model('utilisateurs', 'FormeJuridique')
    RegimeFiscal = apps.get_model('utilisateurs', 'RegimeFiscal')
    DivisionFiscale = apps.get_model('utilisateurs', 'DivisionFiscale')

    for nom, code in [
        ('Bénin', 'BJ'),
        ('Côte d\'Ivoire', 'CI'),
        ('Togo', 'TG'),
        ('Sénégal', 'SN'),
        ('France', 'FR'),
    ]:
        Pays.objects.get_or_create(nom=nom, defaults={'code': code})

    for nom in ['Particulier', 'Entreprise Individuelle', 'SARL', 'SA', 'SAS', 'Auto-entrepreneur']:
        FormeJuridique.objects.get_or_create(nom=nom)

    for nom in ['Régime réel', 'Régime simplifié', 'Franchise de TVA']:
        RegimeFiscal.objects.get_or_create(nom=nom)

    for nom in ['Direction générale des impôts', 'Centre des impôts des moyennes entreprises']:
        DivisionFiscale.objects.get_or_create(nom=nom)


def unseed_data(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('utilisateurs', '0002_divisionfiscale_formejuridique_pays_regimefiscal_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_data, unseed_data),
    ]
