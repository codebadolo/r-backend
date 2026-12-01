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
