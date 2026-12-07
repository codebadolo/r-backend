from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.commandes.creation import creer_commande
from apps.commandes.models import StatutSC
from apps.core.models import JournalAudit
from apps.core.tests import fabrique as f
from apps.comptes.models import DemandeDonnees, Utilisateur
from apps.notifications.models import AbonnementNewsletter

URL = "/api/admin/demandes-donnees/"


class DemandesClient(TestCase):
    def setUp(self):
        self.user = f.utilisateur()
        self.c = f.client(self.user)

    def test_depot_echeance_et_doublon_refuse(self):
        r = self.c.post("/api/comptes/moi/demandes-donnees/", {"type": "suppression", "message": "Fermez mon compte"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        d = DemandeDonnees.objects.get()
        self.assertEqual(d.echeance, timezone.localdate() + timedelta(days=30))
        self.assertEqual(d.contact, self.user.email)
        self.assertEqual(self.c.post("/api/comptes/moi/demandes-donnees/", {"type": "suppression"}, format="json").status_code, 400)
        self.assertEqual(len(self.c.get("/api/comptes/moi/demandes-donnees/").json()), 1)
        # Une autre personne ne voit pas cette demande
        self.assertEqual(f.client(f.utilisateur()).get("/api/comptes/moi/demandes-donnees/").json(), [])

    def test_export_client_complet_sans_secrets(self):
        f.adresse(self.user)
        d = self.c.get("/api/comptes/moi/donnees/").json()
        self.assertEqual(d["profil"]["email"], self.user.email)
        self.assertNotIn("password", d["profil"])
        self.assertEqual(len(d["adresses"]), 1)
        self.assertIn("commandes", d)


class FileBackOffice(TestCase):
    def setUp(self):
        self.user = f.utilisateur(email="awa@exemple.bf")
        f.adresse(self.user)
        AbonnementNewsletter.objects.create(canal="email", contact="awa@exemple.bf", jeton="j", statut="confirme")
        self.admin = f.client(f.personnel("admin"))
        self.sc = f.client(f.personnel("service_client"))
        self.demande = f.client(self.user).post("/api/comptes/moi/demandes-donnees/", {"type": "suppression"}, format="json").json()

    def test_file_compteurs_et_droits(self):
        r = self.sc.get(URL).json()
        self.assertEqual(r["compteurs"], {"ouvertes": 1, "en_retard": 0})
        self.assertEqual(r["results"][0]["utilisateur"], self.user.pk)
        self.assertEqual(f.client(f.personnel("marketing")).get(URL).status_code, 403)
        # Export et anonymisation : administrateur seulement
        self.assertEqual(self.sc.get(f"{URL}{self.demande['id']}/export/").status_code, 403)
        self.assertEqual(self.sc.post(f"{URL}{self.demande['id']}/anonymiser/").status_code, 403)

    def test_demande_par_telephone_et_retard(self):
        r = self.sc.post(URL, {"type": "acces", "contact": "+22670999999", "canal": "telephone"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        DemandeDonnees.objects.filter(pk=r.json()["id"]).update(echeance=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self.sc.get(URL).json()["compteurs"]["en_retard"], 1)

    def test_export_journalise(self):
        r = self.admin.get(f"{URL}{self.demande['id']}/export/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"awa@exemple.bf", r.content)
        self.assertTrue(JournalAudit.objects.filter(action="donnees.export").exists())

    def test_anonymisation_conserve_les_commandes_puis_cloture(self):
        vendeur = f.vendeur("A", frais=0)
        cde = creer_commande(self.user, [(f.offre(vendeur, f.produit(), 50000, stock=5), 1)], self.user.adresses.first(),
                             "mobile_money", accepte_cgv=True)
        # Commande en cours : anonymisation bloquée, avec la raison
        r = self.admin.post(f"{URL}{self.demande['id']}/anonymiser/")
        self.assertEqual(r.status_code, 400)
        self.assertIn(cde.numero, r.json()["detail"])
        self.assertTrue(self.admin.get(f"{URL}{self.demande['id']}/obstacles/").json()["obstacles"])
        cde.sous_commandes.update(statut=StatutSC.CLOTUREE)

        r = self.admin.post(f"{URL}{self.demande['id']}/anonymiser/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["anonymise"])
        u = Utilisateur.objects.get(pk=self.user.pk)
        self.assertEqual((u.email, u.telephone, u.prenom, u.is_active), (None, None, "Utilisateur", False))
        self.assertFalse(u.has_usable_password())
        self.assertFalse(u.adresses.exists())
        self.assertFalse(AbonnementNewsletter.objects.exists())
        self.assertTrue(u.commandes.filter(pk=cde.pk).exists())  # conservée (obligation comptable)
        self.assertEqual(self.admin.post(f"{URL}{self.demande['id']}/anonymiser/").status_code, 400)  # déjà fait

        self.assertEqual(self.admin.post(f"{URL}{self.demande['id']}/cloturer/", {"statut": "traitee", "reponse": ""}, format="json").status_code, 400)
        r = self.admin.post(f"{URL}{self.demande['id']}/cloturer/",
                            {"statut": "traitee", "reponse": "Compte anonymisé ; factures conservées 10 ans."}, format="json")
        self.assertEqual(r.json()["statut"], "traitee")
        self.assertEqual(self.sc.get(URL).json()["compteurs"]["ouvertes"], 0)

    def test_personnel_et_vendeur_non_anonymisables(self):
        vendeur = f.vendeur("B")
        d = f.client(vendeur.gerant).post("/api/comptes/moi/demandes-donnees/", {"type": "suppression"}, format="json").json()
        r = self.admin.post(f"{URL}{d['id']}/anonymiser/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("équipe d'un vendeur", r.json()["detail"])
