"""Non-régression des failles constatées dans l'ancien backend + cloisonnement SEC-04."""
from django.test import TestCase

from apps.commandes.models import Commande
from apps.paiements.passerelles import Simulation

from . import fabrique as f


class FaillesCorrigees(TestCase):
    def setUp(self):
        self.acheteur = f.utilisateur()
        self.autre = f.utilisateur("Autre")
        self.c = f.client(self.acheteur)

    def test_acheteur_ne_peut_pas_se_donner_les_droits_personnel(self):
        r = self.c.patch("/api/comptes/moi/modifier/", {"is_staff": True, "prenom": "Awa"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.acheteur.refresh_from_db()
        self.assertFalse(self.acheteur.is_staff)

    def test_acheteur_ne_liste_pas_les_utilisateurs(self):
        self.assertEqual(self.c.get("/api/admin/vendeurs/").status_code, 403)
        self.assertEqual(self.c.get("/api/comptes/admin/utilisateurs/").status_code, 403)

    def test_acheteur_ne_modifie_pas_le_catalogue(self):
        self.assertEqual(self.c.post("/api/catalogue/categories/", {"nom": "X"}, format="json").status_code, 403)
        self.assertEqual(self.c.post("/api/catalogue/marques/", {"nom": "X"}, format="json").status_code, 403)

    def test_role_catalogue_peut_modifier_le_catalogue(self):
        c = f.client(f.personnel("catalogue"))
        self.assertEqual(c.post("/api/catalogue/categories/", {"nom": "Informatique"}, format="json").status_code, 201)

    def test_commande_avec_adresse_d_autrui_refusee(self):
        v = f.vendeur()
        o = f.offre(v, f.produit(), 10000)
        self.c.post("/api/panier/lignes/", {"offre": o.id, "quantite": 1}, format="json")
        adr_autre = f.adresse(self.autre)
        r = self.c.post("/api/panier/commander/", {"adresse_livraison": adr_autre.id, "moyen_paiement": "mobile_money",
                                                   "accepte_cgv": True}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_webhook_sans_signature_refuse(self):
        r = f.client().post("/api/paiements/webhook/", {"reference": "x", "transaction": "t", "montant": 1,
                                                         "statut": "reussi"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_commande_d_autrui_introuvable(self):
        v = f.vendeur()
        o = f.offre(v, f.produit(), 10000)
        from apps.commandes.creation import creer_commande

        cde = creer_commande(self.autre, [(o, 1)], f.adresse(self.autre), "mobile_money", accepte_cgv=True)
        self.assertEqual(self.c.get(f"/api/commandes/{cde.numero}/").status_code, 404)

    def test_vendeur_ne_voit_pas_les_sous_commandes_d_un_autre(self):
        va, vb = f.vendeur("A"), f.vendeur("B")
        o = f.offre(va, f.produit(), 10000)
        from apps.commandes.creation import creer_commande

        cde = creer_commande(self.acheteur, [(o, 1)], f.adresse(self.acheteur), "mobile_money", accepte_cgv=True)
        p = cde.paiements.create(moyen="mobile_money", montant=cde.total_ttc, statut="en_attente")
        from apps.paiements.services import confirmer

        confirmer(p.reference_interne, "TX1", cde.total_ttc)
        sc = cde.sous_commandes.get()
        self.assertEqual(f.client(va.gerant).get(f"/api/vendeur/sous-commandes/{sc.id}/").status_code, 200)
        self.assertEqual(f.client(vb.gerant).get(f"/api/vendeur/sous-commandes/{sc.id}/").status_code, 404)

    def test_aucun_endpoint_ne_permet_a_l_acheteur_de_marquer_paye(self):
        v = f.vendeur()
        o = f.offre(v, f.produit(), 10000)
        self.c.post("/api/panier/lignes/", {"offre": o.id, "quantite": 1}, format="json")
        r = self.c.post("/api/panier/commander/", {"adresse_livraison": f.adresse(self.acheteur).id,
                                                   "moyen_paiement": "mobile_money", "accepte_cgv": True}, format="json")
        numero, total = r.json()["numero"], r.json()["total_ttc"]
        self.assertEqual(total, 11800 + 2000)  # TTC + livraison
        r = self.c.post(f"/api/commandes/{numero}/payer/", {"moyen": "mobile_money", "operateur": "orange",
                                                             "numero": "70112233"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Commande.objects.get(numero=numero).statut_paiement, "en_attente")
        # Une signature valide de la passerelle est indispensable
        payload = {"reference": r.json()["paiement"], "transaction": "OM-1", "montant": total, "statut": "reussi"}
        r2 = f.client().post("/api/paiements/webhook/", payload, format="json", HTTP_X_SIGNATURE=Simulation.signer(payload))
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(Commande.objects.get(numero=numero).statut_paiement, "payee")


class Authentification(TestCase):
    def test_inscription_avec_code_sms_puis_connexion_par_telephone(self):
        from apps.notifications.canaux import BOITE_SMS

        c = f.client()
        BOITE_SMS.clear()
        c.post("/api/comptes/code/", {"destination": "70 11 22 33", "but": "inscription"}, format="json")
        code = BOITE_SMS[-1][1].split(": ")[1].split(".")[0]
        r = c.post("/api/comptes/inscription/", {"prenom": "Issa", "nom": "Ouédraogo", "telephone": "70112233", "code": code,
                                                 "mot_de_passe": "Burkina2026"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = c.post("/api/comptes/connexion/", {"identifiant": "+226 70 11 22 33", "mot_de_passe": "Burkina2026"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("token", r.json())

    def test_mot_de_passe_sans_chiffre_refuse(self):
        from apps.comptes.models import CodeVerification

        _, code = CodeVerification.generer("+22670999999", "inscription")
        r = f.client().post("/api/comptes/inscription/", {"prenom": "A", "nom": "B", "telephone": "70999999", "code": code,
                                                          "mot_de_passe": "seulementdeslettres"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_blocage_apres_cinq_echecs(self):
        u = f.utilisateur(email="bloque@test.bf")
        c = f.client()
        for _ in range(5):
            c.post("/api/comptes/connexion/", {"identifiant": "bloque@test.bf", "mot_de_passe": "faux"}, format="json")
        r = c.post("/api/comptes/connexion/", {"identifiant": "bloque@test.bf", "mot_de_passe": "MotDePasse123"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("bloqué", str(r.json()))
        u.refresh_from_db()
        self.assertTrue(u.est_bloque())
