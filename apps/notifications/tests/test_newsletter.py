from django.test import TestCase, override_settings

from apps.core.tests import fabrique as f
from apps.notifications.models import AbonnementNewsletter


@override_settings(ROHSTORE_CODES_RECETTE=True)
class Newsletter(TestCase):
    def setUp(self):
        self.c = f.client()

    def test_email_double_confirmation_puis_desinscription(self):
        r = self.c.post("/api/newsletter/", {"canal": "email", "contact": "Awa@Exemple.BF", "themes": ["promotions"], "consentement": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a = AbonnementNewsletter.objects.get()
        self.assertEqual((a.contact, a.statut), ("awa@exemple.bf", "en_attente"))
        jeton = r.json()["lien_dev"].split("token=")[1]
        r = self.c.post(f"/api/newsletter/{a.pk}/", {"jeton": jeton}, format="json")
        self.assertEqual(r.json()["statut"], "confirme")
        r = self.c.post(f"/api/newsletter/{a.pk}/", {"jeton": jeton, "desinscrire": True}, format="json")
        self.assertEqual(r.json()["statut"], "desabonne")

    def test_sms_par_code(self):
        r = self.c.post("/api/newsletter/", {"canal": "sms", "contact": "70 11 22 33", "consentement": True}, format="json")
        code = r.json()["code_dev"]
        r = self.c.post(f"/api/newsletter/{r.json()['id']}/", {"code": code}, format="json")
        self.assertEqual(r.json()["statut"], "confirme")

    def test_consentement_obligatoire_et_lien_invalide(self):
        self.assertEqual(self.c.post("/api/newsletter/", {"contact": "a@b.bf"}, format="json").status_code, 400)
        r = self.c.post("/api/newsletter/", {"contact": "a@b.bf", "consentement": True}, format="json")
        self.assertEqual(self.c.post(f"/api/newsletter/{r.json()['id']}/", {"jeton": "faux"}, format="json").status_code, 400)

    @override_settings(ROHSTORE_CODES_RECETTE=False, DEBUG=False)
    def test_lien_jamais_rendu_en_production(self):
        r = self.c.post("/api/newsletter/", {"contact": "b@b.bf", "consentement": True}, format="json")
        self.assertNotIn("lien_dev", r.json())


class NewsletterBackOffice(TestCase):
    def setUp(self):
        A = AbonnementNewsletter
        A.objects.create(canal="email", contact="awa@exemple.bf", jeton="j1", themes=["promotions", "nouveautes"], statut=A.Statut.CONFIRME)
        A.objects.create(canal="sms", contact="+22670112233", jeton="j2", statut=A.Statut.EN_ATTENTE)
        A.objects.create(canal="email", contact="ali@exemple.bf", jeton="j3", themes=["conseils"], statut=A.Statut.DESABONNE)
        self.marketing = f.client(f.personnel("marketing"))

    def test_liste_compteurs_et_filtres(self):
        r = self.marketing.get("/api/admin/newsletter/abonnes/")
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d["compteurs"], {"en_attente": 1, "confirme": 1, "desabonne": 1})
        self.assertEqual(d["par_theme"]["promotions"], 1)
        self.assertEqual(d["par_theme"]["conseils"], 0)  # désabonné : non compté
        r = self.marketing.get("/api/admin/newsletter/abonnes/?canal=sms")
        self.assertEqual([a["contact"] for a in r.json()["results"]], ["+22670112233"])

    def test_export_confirmes_seulement_et_reserve_au_marketing(self):
        r = self.marketing.get("/api/admin/newsletter/abonnes/export/")
        self.assertEqual(r.status_code, 200)
        texte = r.content.decode()
        self.assertIn("awa@exemple.bf", texte)
        self.assertNotIn("ali@exemple.bf", texte)
        self.assertNotIn("+22670112233", texte)
        lecteur = f.client(f.personnel("lecture"))
        self.assertEqual(lecteur.get("/api/admin/newsletter/abonnes/").status_code, 200)
        self.assertEqual(lecteur.get("/api/admin/newsletter/abonnes/export/").status_code, 403)
        self.assertEqual(f.client(f.personnel("comptable")).get("/api/admin/newsletter/abonnes/").status_code, 403)

    def test_desinscription_par_le_personnel(self):
        a = AbonnementNewsletter.objects.get(contact="awa@exemple.bf")
        r = self.marketing.post(f"/api/admin/newsletter/abonnes/{a.pk}/desinscrire/", {"motif": "Demande par téléphone"}, format="json")
        self.assertEqual(r.json()["statut"], "desabonne")
        self.assertEqual(f.client(f.personnel("lecture")).post(f"/api/admin/newsletter/abonnes/{a.pk}/desinscrire/").status_code, 403)
