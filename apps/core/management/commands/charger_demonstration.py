"""
Données de démonstration sur un site de RECETTE (présentation), jamais en production ouverte au public.

    python manage.py charger_demonstration [--commandes 180]

- refuse de s'exécuter si le site n'est ni en développement (DEBUG) ni en recette (ROHSTORE_CODES_RECETTE) ;
- réutilise seed_demo, seed_activite et enrichir_catalogue (catalogue, vendeurs, offres, stock, ~45 jours
  de commandes, réclamations, avis, tickets) ;
- remplace le mot de passe public de développement par un mot de passe fort généré, commun aux comptes
  de démonstration, écrit dans --fichier (permissions 600) et jamais affiché dans les journaux.
Idempotent : ne recrée pas l'activité si elle existe déjà.
"""
import os
import secrets
import string
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.test.utils import override_settings

from . import seed_activite, seed_demo

COMPTES_CLES = [
    ("Personnel — administrateur", "admin@rohstore.bf"),
    ("Personnel — comptable", "comptable@rohstore.bf"),
    ("Personnel — service client", "service_client@rohstore.bf"),
    ("Personnel — catalogue", "catalogue@rohstore.bf"),
    ("Personnel — commercial", "commercial@rohstore.bf"),
    ("Acheteur", "acheteur@demo.bf"),
    ("Vendeur RohStore", "gerant-rohstore@demo.bf"),
    ("Vendeur TechBurkina", "gerant-techburkina@demo.bf"),
    ("Vendeur Bobo Informatique", "gerant-bobo-informatique@demo.bf"),
]


class Command(BaseCommand):
    help = "Charge des données de démonstration sur un site de recette (mots de passe forts générés)."

    def add_arguments(self, parser):
        parser.add_argument("--commandes", type=int, default=seed_activite.NB_COMMANDES)
        parser.add_argument("--fichier", default="/tmp/identifiants-demonstration.txt",
                            help="Fichier (600) où écrire les identifiants des comptes de démonstration")

    def handle(self, *args, **options):
        if not (settings.DEBUG or getattr(settings, "ROHSTORE_CODES_RECETTE", False)):
            raise CommandError("Réservé au développement ou à un site de recette (RECETTE=true) : refusé en production.")
        from apps.comptes.models import Utilisateur

        deja = Utilisateur.objects.filter(email="acheteur@demo.bf").exists()
        alphabet = string.ascii_letters + string.digits
        mot_de_passe = "Demo" + "".join(secrets.choice(alphabet) for _ in range(14)) + "26"
        # Les générateurs lisent la constante de module au moment de créer chaque compte
        seed_demo.MOT_DE_PASSE = seed_activite.MOT_DE_PASSE = mot_de_passe
        with open(os.devnull, "w") as muet, override_settings(DEBUG=True):
            call_command("seed_activite", commandes=options["commandes"], stdout=muet)
            call_command("enrichir_catalogue", stdout=muet)
        # Comptes déjà présents (relance) : on ne change pas un mot de passe déjà communiqué
        if deja:
            self.stdout.write("Données de démonstration déjà présentes : rien de recréé, mots de passe inchangés.")
            return
        demo = Utilisateur.objects.filter(email__endswith="@demo.bf") | Utilisateur.objects.filter(email__endswith="@rohstore.bf")
        for u in demo:
            u.set_password(mot_de_passe)
            u.save(update_fields=["password"])
        chemin = Path(options["fichier"]).resolve()
        chemin.parent.mkdir(parents=True, exist_ok=True)
        lignes = ["RohStore — comptes de démonstration (site de recette)", f"Mot de passe commun : {mot_de_passe}", ""]
        lignes += [f"{role:30} {email}" for role, email in COMPTES_CLES]
        chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        chemin.chmod(0o600)
        from apps.commandes.models import Commande
        from apps.catalogue.models import Produit
        self.stdout.write(self.style.SUCCESS(
            f"Démonstration chargée : {Produit.objects.filter(statut='publiee').count()} produits, {Commande.objects.count()} commandes, "
            f"{demo.count()} comptes. Identifiants : {chemin}"))
