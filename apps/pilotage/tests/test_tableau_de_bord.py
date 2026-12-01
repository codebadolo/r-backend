"""ADM-TB : indicateurs, comparaisons, file d'actions par rôle, graphiques, droits."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.commandes.models import Commande, SousCommande, StatutSC
from apps.core.tests import fabrique as f
from apps.litiges.models import Ticket
from apps.pilotage import services
from apps.vendeurs.models import Candidature


def vente(vendeur, acheteur, ttc, commission, paye_le, statut=StatutSC.PAYEE, moyen="mobile_money", ville="Ouagadougou"):
    n = Commande.objects.count() + 1
    cde = Commande.objects.create(
        numero=f"RS-T{n:05d}", acheteur=acheteur, adresse_livraison={"ville": ville}, adresse_facturation={},
        moyen_paiement=moyen, statut_paiement=Commande.StatutPaiement.PAYEE, total_ttc=ttc, paye_le=paye_le)
    return SousCommande.objects.create(commande=cde, vendeur=vendeur, numero=f"{cde.numero}-1", statut=statut,
                                       total_ttc=ttc, commission_montant=commission)


class Indicateurs(TestCase):
    def setUp(self):
        self.v = f.vendeur()
        self.acheteur = f.utilisateur()
        # Midi : les ventes « début du jour + n minutes » sont toujours passées (le test échouait juste après minuit)
        self.maintenant = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0)

    def test_volume_commandes_panier_et_commissions_du_jour(self):
        debut = services.debut_du_jour(self.maintenant)
        vente(self.v, self.acheteur, 100_000, 10_000, debut + timedelta(minutes=1))
        vente(self.v, self.acheteur, 50_000, 5_000, debut + timedelta(minutes=2))
        vente(self.v, self.acheteur, 999_999, 99_999, debut + timedelta(minutes=3), statut=StatutSC.ANNULEE)
        m = services.mesures(debut, self.maintenant + timedelta(seconds=1))
        self.assertEqual(m["volume_affaires"], 150_000)
        self.assertEqual(m["commandes"], 2)
        self.assertEqual(m["panier_moyen"], 75_000)
        self.assertEqual(m["commissions"], 15_000)

    def test_commande_non_payee_exclue(self):
        sc = vente(self.v, self.acheteur, 80_000, 8_000, self.maintenant)
        Commande.objects.filter(pk=sc.commande_id).update(statut_paiement=Commande.StatutPaiement.EN_ATTENTE)
        m = services.mesures(services.debut_du_jour(self.maintenant), self.maintenant + timedelta(seconds=1))
        self.assertEqual(m["volume_affaires"], 0)

    def test_comparaison_j1(self):
        hier = self.maintenant - timedelta(days=1)
        vente(self.v, self.acheteur, 40_000, 4_000, services.debut_du_jour(hier))
        r = services.indicateurs_du_jour(self.maintenant)
        volume = next(i for i in r["indicateurs"] if i["code"] == "volume_affaires")
        self.assertEqual(volume["comparaisons"]["j1"]["valeur"], 40_000)
        self.assertEqual(volume["comparaisons"]["j1"]["variation"], -100.0)

    def test_variation_sans_base(self):
        self.assertIsNone(services.variation(10, 0))
        self.assertEqual(services.variation(150, 100), 50.0)

    def test_mois_precedent_borne(self):
        d = timezone.localtime().replace(year=2026, month=3, day=31)
        self.assertEqual(services.mois_precedent(d).day, 28)


class FileActionsEtDroits(TestCase):
    def setUp(self):
        v = f.vendeur("Candidat")
        Candidature.objects.create(vendeur=v, statut=Candidature.Statut.ENVOYEE)
        Ticket.objects.create(numero="T-1", motif="Livraison", statut=Ticket.Statut.NOUVEAU)

    def test_admin_voit_toutes_les_files(self):
        codes = {a["code"]: a["nombre"] for a in services.file_actions(f.personnel("admin"))}
        self.assertEqual(codes["candidatures"], 1)
        self.assertEqual(codes["tickets"], 1)
        self.assertIn("reversements", codes)

    def test_comptable_ne_voit_que_ses_files(self):
        codes = {a["code"] for a in services.file_actions(f.personnel("comptable"))}
        self.assertEqual(codes, {"paiements_a_rapprocher", "reversements"})

    def test_endpoint_reserve_au_personnel(self):
        self.assertEqual(f.client(f.utilisateur()).get("/api/admin/tableau-de-bord/").status_code, 403)
        r = f.client(f.personnel("service_client")).get("/api/admin/tableau-de-bord/?jours=7")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["graphiques"]["evolution"]), 7)
        self.assertEqual({i["code"] for i in r.data["indicateurs"]} >= {"volume_affaires", "commissions"}, True)
        self.assertNotIn("candidatures", {a["code"] for a in r.data["file_actions"]})


class Graphiques(TestCase):
    def test_repartitions(self):
        v = f.vendeur("Top Vendeur")
        a = f.utilisateur()
        vente(v, a, 30_000, 3_000, timezone.now(), moyen="carte", ville="Bobo-Dioulasso")
        g = services.graphiques(jours=7)
        self.assertEqual(g["top_vendeurs"][0]["nom"], "Top Vendeur")
        self.assertEqual(g["moyens_paiement"][0]["libelle"], "Carte bancaire")
        self.assertEqual(g["villes"][0]["ville"], "Bobo-Dioulasso")
        self.assertEqual(sum(j["volume"] for j in g["evolution"]), 30_000)


class LectureSeule(TestCase):
    def test_lecture_seule_consulte_sans_modifier(self):
        c = f.client(f.personnel("lecture"))
        self.assertEqual(c.get("/api/admin/vendeurs/").status_code, 200)
        self.assertEqual(c.get("/api/admin/commandes/").status_code, 200)
        self.assertEqual(c.post("/api/catalogue/categories/", {"nom": "X"}, format="json").status_code, 403)

    def test_journal_audit_reserve_a_l_administrateur(self):
        self.assertEqual(f.client(f.personnel("lecture")).get("/api/referentiels/journal-audit/").status_code, 403)
        self.assertEqual(f.client(f.personnel("admin")).get("/api/referentiels/journal-audit/").status_code, 200)
