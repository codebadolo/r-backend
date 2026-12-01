"""Mise en production : double authentification du personnel, sonde de santé, initialisation, contrôles."""
import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.core.tests import fabrique as f


@override_settings(ROHSTORE_2FA_PERSONNEL=True, DEBUG=True, ROHSTORE_EXPOSER_CODE_DEV=True)
class DoubleAuthentificationPersonnel(TestCase):
    def setUp(self):
        self.agent = f.personnel("comptable")
        self.c = f.client()
        self.ident = {"identifiant": self.agent.email, "mot_de_passe": "MotDePasse123"}

    def test_mot_de_passe_seul_demande_un_code(self):
        r = self.c.post("/api/comptes/connexion/", self.ident, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["double_authentification"])
        self.assertNotIn("token", r.json())
        self.assertTrue(r.json()["destination"].startswith(self.agent.email[0] + "***@"))

    def test_mot_de_passe_puis_code_ouvre_la_session(self):
        code = self.c.post("/api/comptes/connexion/", self.ident, format="json").json()["code_dev"]
        r = self.c.post("/api/comptes/connexion/", {**self.ident, "code_2fa": code}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("token", r.json())

    def test_mauvais_code_refuse(self):
        self.c.post("/api/comptes/connexion/", self.ident, format="json")
        r = self.c.post("/api/comptes/connexion/", {**self.ident, "code_2fa": "000000"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_mauvais_mot_de_passe_ne_declenche_pas_d_envoi(self):
        r = self.c.post("/api/comptes/connexion/", {**self.ident, "mot_de_passe": "faux"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("double_authentification", r.json())

    def test_acheteur_non_concerne(self):
        u = f.utilisateur(email="acheteur@test.bf")
        r = self.c.post("/api/comptes/connexion/", {"identifiant": u.email, "mot_de_passe": "MotDePasse123"}, format="json")
        self.assertIn("token", r.json())


class Sante(TestCase):
    def test_sonde(self):
        r = f.client().get("/api/sante/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"statut": "ok", "base": "ok", "cache": "ok"})


class InitialisationProduction(TestCase):
    def test_cree_l_administrateur_une_seule_fois(self):
        env = {"ROHSTORE_ADMIN_EMAIL": "Direction@RohStore.bf", "ROHSTORE_ADMIN_MOT_DE_PASSE": "Burkina2026solide"}
        with mock.patch.dict(os.environ, env):
            call_command("initialiser_production", verbosity=0)
            call_command("initialiser_production", verbosity=0)
        from apps.catalogue.models import Caracteristique, Categorie

        self.assertGreater(Categorie.objects.count(), 0)  # référentiel du catalogue chargé
        self.assertGreater(Caracteristique.objects.count(), 0)
        admins = get_user_model().objects.filter(is_superuser=True)
        self.assertEqual([a.email for a in admins], ["direction@rohstore.bf"])
        self.assertTrue(admins[0].groups.filter(name="admin").exists())

    def test_refuse_sans_identifiants(self):
        with mock.patch.dict(os.environ, {"ROHSTORE_ADMIN_EMAIL": "", "ROHSTORE_ADMIN_MOT_DE_PASSE": ""}):
            with self.assertRaises(CommandError):
                call_command("initialiser_production", verbosity=0)


class ControlesDeploiement(TestCase):
    def test_services_simules_signales(self):
        ids = {m.id for m in run_checks(include_deployment_checks=True)}
        self.assertTrue({"rohstore.W001", "rohstore.W003", "rohstore.W005"} <= ids)


class CodesRecette(TestCase):
    @override_settings(DEBUG=False, ROHSTORE_CODES_RECETTE=True)
    def test_code_rendu_en_recette(self):
        r = f.client().post("/api/comptes/code/", {"destination": "70 55 66 77", "but": "inscription"}, format="json")
        self.assertEqual(len(r.json()["code_dev"]), 6)

    @override_settings(DEBUG=False, ROHSTORE_CODES_RECETTE=False)
    def test_jamais_en_production(self):
        r = f.client().post("/api/comptes/code/", {"destination": "70 55 66 78", "but": "inscription"}, format="json")
        self.assertNotIn("code_dev", r.json())


class Demonstration(TestCase):
    @override_settings(DEBUG=False, ROHSTORE_CODES_RECETTE=False)
    def test_refusee_en_production(self):
        with self.assertRaises(CommandError):
            call_command("charger_demonstration", commandes=5, verbosity=0)

    @override_settings(DEBUG=False, ROHSTORE_CODES_RECETTE=True)
    def test_recette_mots_de_passe_forts(self):
        import tempfile

        from django.contrib.auth import authenticate

        from apps.catalogue.models import Produit
        from apps.core.management.commands.seed_demo import MOT_DE_PASSE as PUBLIC

        with tempfile.TemporaryDirectory() as d:
            fichier = f"{d}/ids.txt"
            call_command("charger_demonstration", commandes=6, fichier=fichier, stdout=open(os.devnull, "w"))
            mdp = open(fichier).read().split("Mot de passe commun : ")[1].split()[0]
            self.assertEqual(oct(os.stat(fichier).st_mode)[-3:], "600")
        self.assertGreater(Produit.objects.filter(statut="publiee").count(), 10)
        self.assertNotEqual(mdp, "Demo2026rohstore")
        self.assertIsNone(authenticate(identifiant="gerant-techburkina@demo.bf", password="Demo2026rohstore"))
        self.assertIsNotNone(authenticate(identifiant="gerant-techburkina@demo.bf", password=mdp))
