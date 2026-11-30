"""ADM-RAP, ADM-FAC, ADM-USR-02 : nouveaux endpoints du back-office."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.comptes.models import Entreprise
from apps.core.tests import fabrique as f
from apps.pilotage.rapports import RAPPORTS, Periode, periode_depuis

from .test_tableau_de_bord import vente


class Rapports(TestCase):
    def setUp(self):
        self.v = f.vendeur("Vendeur Rapport")
        self.a = f.utilisateur()
        vente(self.v, self.a, 100_000, 10_000, timezone.now() - timedelta(days=2), moyen="carte")
        vente(self.v, self.a, 50_000, 5_000, timezone.now() - timedelta(days=40))
        self.c = f.client(f.personnel("comptable"))

    def test_tous_les_rapports_repondent_avec_le_format_commun(self):
        for code in RAPPORTS:
            r = self.c.get(f"/api/admin/rapports/{code}/")
            self.assertEqual(r.status_code, 200, code)
            for cle in ("titre", "synthese", "graphique", "tableau", "periode", "precedente"):
                self.assertIn(cle, r.data, f"{code} : {cle}")

    def test_ventes_comparees_a_la_periode_precedente(self):
        r = self.c.get("/api/admin/rapports/ventes/")
        volume = next(s for s in r.data["synthese"] if s["code"] == "volume")
        self.assertEqual(volume["valeur"], 100_000)
        self.assertEqual(volume["precedent"], 50_000)
        self.assertEqual(volume["variation"], 100.0)
        self.assertEqual(len(r.data["tableau"]["lignes"]), 30)  # une ligne par jour

    def test_dimensions_ventes(self):
        for dim in ("semaine", "mois", "categorie", "marque", "vendeur", "ville", "type_client", "moyen"):
            r = self.c.get("/api/admin/rapports/ventes/", {"dimension": dim})
            self.assertEqual(r.status_code, 200, dim)
            self.assertEqual(r.data["dimension"], dim)

    def test_periode_precedente_de_meme_duree(self):
        p = periode_depuis({"debut": "2026-11-01", "fin": "2026-11-10"})
        prec = p.precedente()
        self.assertEqual((prec.debut.isoformat(), prec.fin.isoformat()), ("2026-10-22", "2026-10-31"))
        self.assertIsInstance(p, Periode)

    def test_rapport_inconnu_et_acheteur_refuse(self):
        self.assertEqual(self.c.get("/api/admin/rapports/inconnu/").status_code, 404)
        self.assertEqual(f.client(self.a).get("/api/admin/rapports/ventes/").status_code, 403)


class EndpointsBackOffice(TestCase):
    def test_factures_en_lecture_seule(self):
        c = f.client(f.personnel("comptable"))
        self.assertEqual(c.get("/api/admin/factures/").status_code, 200)
        self.assertEqual(c.post("/api/admin/factures/", {}, format="json").status_code, 405)
        self.assertEqual(f.client(f.personnel("marketing")).get("/api/admin/factures/").status_code, 403)

    def test_entreprise_conditions_journalisees(self):
        e = Entreprise.objects.create(raison_sociale="SONABEL")
        c = f.client(f.personnel("commercial"))
        r = c.patch(f"/api/admin/entreprises/{e.id}/", {"verifiee": True, "raison_sociale": "Autre"}, format="json")
        self.assertEqual(r.status_code, 200)
        e.refresh_from_db()
        self.assertTrue(e.verifiee)
        self.assertEqual(e.raison_sociale, "SONABEL")  # identité non modifiable par l'opérateur
        from apps.core.models import JournalAudit

        self.assertTrue(JournalAudit.objects.filter(action="entreprise.conditions").exists())

    def test_annuaire_du_personnel(self):
        f.personnel("comptable")
        r = f.client(f.personnel("service_client")).get("/api/admin/personnel/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(all(set(p) == {"id", "prenom", "nom", "email", "roles"} for p in r.data))
        self.assertEqual(f.client(f.utilisateur()).get("/api/admin/personnel/").status_code, 403)
