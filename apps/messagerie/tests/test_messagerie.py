from django.test import TestCase

from apps.core.tests import fabrique as f
from apps.messagerie.services import MASQUE, nettoyer


class Masquage(TestCase):
    def test_coordonnees_retirees(self):
        for texte in ("Appelez-moi au 70 11 22 33", "+226 70112233 svp", "écrivez à vente@exemple.bf", "wa.me/22670112233"):
            propre, masque = nettoyer(texte)
            self.assertTrue(masque, texte)
            self.assertIn(MASQUE, propre)

    def test_texte_normal_intact(self):
        self.assertEqual(nettoyer("Le switch 24 ports est-il disponible ? Livraison en 48 h ?"),
                         ("Le switch 24 ports est-il disponible ? Livraison en 48 h ?", False))


class Echanges(TestCase):
    def setUp(self):
        self.v = f.vendeur("Faso Messages")
        self.p = f.produit()
        self.acheteur = f.utilisateur("Awa")
        self.ca, self.cv = f.client(self.acheteur), f.client(self.v.gerant)

    def ouvrir(self, texte="Ce switch est-il compatible PoE+ ?"):
        r = self.ca.post("/api/messages/conversations/", {"vendeur": self.v.slug, "produit": self.p.pk, "texte": texte}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_question_puis_reponse(self):
        conv = self.ouvrir()
        self.assertEqual(conv["sujet"], self.p.titre[:200])
        liste = self.cv.get("/api/vendeur/conversations/").json()["results"]
        self.assertEqual((liste[0]["id"], liste[0]["non_lus_vendeur"]), (conv["id"], 1))
        self.assertEqual(liste[0]["acheteur_nom"], "Awa T.")
        r = self.cv.post(f"/api/vendeur/conversations/{conv['id']}/messages/", {"texte": "Oui, 802.3at."}, format="json")
        self.assertEqual(r.status_code, 201)
        d = self.ca.get(f"/api/messages/conversations/{conv['id']}/").json()
        self.assertEqual([m["role"] for m in d["messages"]], ["acheteur", "vendeur"])
        self.assertEqual(d["non_lus_acheteur"], 1)
        self.ca.post(f"/api/messages/conversations/{conv['id']}/lire/")
        self.assertEqual(self.ca.get(f"/api/messages/conversations/{conv['id']}/").json()["non_lus_acheteur"], 0)

    def test_meme_objet_meme_conversation(self):
        a, b = self.ouvrir(), self.ouvrir("Et le délai ?")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(b["messages"]), 2)

    def test_coordonnees_masquees_a_l_envoi(self):
        conv = self.ouvrir("Mon numéro : 70 11 22 33")
        self.assertTrue(conv["messages"][0]["coordonnees_masquees"])
        self.assertNotIn("70 11 22 33", conv["messages"][0]["texte"])

    def test_cloisonnement(self):
        conv = self.ouvrir()
        autre = f.client(f.utilisateur("Issa"))
        self.assertEqual(autre.get(f"/api/messages/conversations/{conv['id']}/").status_code, 404)
        autre_vendeur = f.client(f.vendeur("Autre boutique").gerant)
        self.assertEqual(autre_vendeur.get(f"/api/vendeur/conversations/{conv['id']}/").status_code, 404)

    def test_signalement_puis_moderation(self):
        conv = self.ouvrir()
        r = self.cv.post(f"/api/vendeur/conversations/{conv['id']}/messages/", {"texte": "Payez-moi hors plateforme."}, format="json")
        msg = r.json()["messages"][-1]
        self.ca.post(f"/api/messages/conversations/{conv['id']}/signaler/", {"message": msg["id"], "motif": "Contournement"}, format="json")
        agent = f.client(f.personnel("service_client"))
        signales = agent.get("/api/admin/messages-signales/").json()
        self.assertEqual(signales[0]["motif_signalement"], "Contournement")
        agent.post(f"/api/admin/messages-signales/{msg['id']}/moderer/", {"masquer": True}, format="json")
        d = self.ca.get(f"/api/messages/conversations/{conv['id']}/").json()
        self.assertEqual(d["messages"][-1]["texte"], "Message masqué par RohStore.")


class ModerationQuestions(TestCase):
    def test_question_listee_puis_publiee(self):
        p = f.produit()
        c = f.client(f.utilisateur("Awa"))
        c.post("/api/avis/questions/", {"produit": p.pk, "texte": "Ce switch gère-t-il les VLAN ?"}, format="json")
        self.assertEqual(f.client().get(f"/api/avis/questions/?produit={p.pk}").json()["results"], [])  # pas encore publiée
        agent = f.client(f.personnel("moderateur"))
        file = agent.get("/api/admin/moderation/questions-en-attente/").json()
        self.assertEqual(file[0]["type"], "question")
        agent.post("/api/admin/moderation/decider/", {"type": "question", "id": file[0]["id"], "decision": "publier"}, format="json")
        self.assertEqual(len(f.client().get(f"/api/avis/questions/?produit={p.pk}").json()["results"]), 1)
