"""Tunnel de commande de la boutique : panier de l'appareil → préparation → commande → paiement (simulé)."""
from django.test import TestCase, override_settings

from apps.commandes.models import Commande
from apps.core.tests import fabrique as f


class TunnelBoutique(TestCase):
    def setUp(self):
        self.v = f.vendeur("Faso Digital", frais=1500, delai_livraison=1)
        self.p = f.produit()
        self.o = f.offre(self.v, self.p, 100000, stock=5)
        self.acheteur = f.utilisateur("Awa")
        self.adresse = f.adresse(self.acheteur)
        self.c = f.client(self.acheteur)

    def remplir(self, quantite=2):
        return self.c.put("/api/panier/lignes/", {"lignes": [{"offre": self.o.pk, "quantite": quantite}]}, format="json")

    def test_remplacement_du_panier(self):
        self.remplir(1)
        r = self.remplir(2)  # remplace, n'ajoute pas
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["groupes"][0]["lignes"][0]["quantite"], 2)

    def test_remplacement_tout_ou_rien(self):
        self.remplir(1)
        r = self.c.put("/api/panier/lignes/", {"lignes": [{"offre": self.o.pk, "quantite": 99}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Quantité maximale", str(r.json()))
        contenu = self.c.get("/api/panier/").json()
        self.assertEqual(contenu["groupes"][0]["lignes"][0]["quantite"], 1)  # ancien panier conservé

    def test_preparation_avec_modes_de_livraison(self):
        self.remplir(2)
        r = self.c.post("/api/panier/preparer/", {"adresse_livraison": self.adresse.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertTrue(d["commandable"])
        g = d["groupes"][0]
        self.assertEqual(g["vendeur"]["slug"], self.v.slug)
        self.assertEqual(g["articles_ttc"], 236000)
        self.assertEqual(g["options_livraison"][0]["cout_ttc"], 1500)

    def test_adresse_d_un_autre_refusee(self):
        autre = f.adresse(f.utilisateur("Issa"))
        self.remplir()
        r = self.c.post("/api/panier/preparer/", {"adresse_livraison": autre.pk}, format="json")
        self.assertEqual(r.status_code, 404)

    @override_settings(ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE=True)
    def test_commande_puis_paiement_simule(self):
        self.remplir(2)
        mode = self.c.post("/api/panier/preparer/", {"adresse_livraison": self.adresse.pk},
                           format="json").json()["groupes"][0]["options_livraison"][0]["mode_id"]
        r = self.c.post("/api/panier/commander/", {
            "adresse_livraison": self.adresse.pk, "modes": {str(self.v.pk): mode},
            "moyen_paiement": "mobile_money", "accepte_cgv": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        numero = r.json()["numero"]
        self.assertEqual(r.json()["total_ttc"], 236000 + 1500)
        r = self.c.post(f"/api/commandes/{numero}/payer/", {"moyen": "mobile_money", "operateur": "orange",
                                                             "numero": "70 11 22 33"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.c.post("/api/paiements/simulation/", {"paiement": r.json()["paiement"], "statut": "reussi"}, format="json")
        self.assertEqual(r.json()["statut"], "reussi")
        self.assertEqual(Commande.objects.get(numero=numero).statut_paiement, "payee")

    def test_simulation_fermee_par_defaut(self):
        r = self.c.post("/api/paiements/simulation/", {"paiement": "x", "statut": "reussi"}, format="json")
        self.assertEqual(r.status_code, 404)


class PanierConcurrent(TestCase):
    def test_creation_simultanee_du_panier(self):
        """Le panier existe déjà (créé par une requête concurrente) : obtenir() le reprend au lieu d'échouer."""
        from unittest import mock

        from apps.paniers import services
        from apps.paniers.models import Panier

        u = f.utilisateur("Concurrent")
        existant = Panier.objects.create(utilisateur=u)
        requete = mock.Mock(user=u)
        # Simule la course : la lecture initiale ne voit pas encore le panier de l'autre requête
        with mock.patch.object(Panier.objects, "filter", return_value=Panier.objects.none()):
            self.assertEqual(services.obtenir(requete).pk, existant.pk)


class DevisSansOffrePrecise(TestCase):
    """Demande sur un produit (sans offre choisie) : la ligne du devis reprend l'offre du vendeur attribué."""

    def test_devis_commandable_au_prix_negocie(self):
        v = f.vendeur("Faso Devis")
        p = f.produit()
        o = f.offre(v, p, 100000, stock=20)
        acheteur = f.utilisateur("Awa")
        adresse = f.adresse(acheteur)
        c = f.client(acheteur)
        d = c.post("/api/devis/demandes/", {"nom": "Projet", "ville": adresse.ville_id}, format="json").json()
        c.post(f"/api/devis/demandes/{d['id']}/lignes/", {"produit": p.pk, "quantite": 10}, format="json")
        c.post(f"/api/devis/demandes/{d['id']}/envoyer/", format="json")
        cv = f.client(v.gerant)
        devis = cv.get("/api/vendeur/devis/").json()["results"][0]
        ligne = devis["lignes"][0]
        self.assertEqual((ligne["offre"], ligne["prix_unitaire_ht"]), (o.pk, 100000))
        cv.post(f"/api/vendeur/devis/{devis['id']}/lignes/", {"lignes": [{"id": ligne["id"], "remise_pct": 5}]}, format="json")
        r = cv.post(f"/api/vendeur/devis/{devis['id']}/envoyer/", format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = c.post(f"/api/devis/demandes/{d['id']}/accepter-devis/", {"devis": devis["id"], "adresse_livraison": adresse.pk,
                                                                     "moyen_paiement": "mobile_money", "accepte_cgv": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        l = r.json()["sous_commandes"][0]["lignes"][0]
        self.assertEqual((l["prix_unitaire_ht"], l["quantite"]), (95000, 10))

    def test_prix_zero_refuse_a_l_envoi(self):
        v = f.vendeur("Faso Zero")
        p = f.produit()
        f.offre(v, p, 100000)
        acheteur = f.utilisateur("Issa")
        c = f.client(acheteur)
        d = c.post("/api/devis/demandes/", {"nom": "Projet"}, format="json").json()
        c.post(f"/api/devis/demandes/{d['id']}/lignes/", {"produit": p.pk, "quantite": 1}, format="json")
        c.post(f"/api/devis/demandes/{d['id']}/envoyer/", format="json")
        cv = f.client(v.gerant)
        devis = cv.get("/api/vendeur/devis/").json()["results"][0]
        cv.post(f"/api/vendeur/devis/{devis['id']}/lignes/", {"lignes": [{"id": devis["lignes"][0]["id"], "prix_unitaire_ht": 0}]}, format="json")
        r = cv.post(f"/api/vendeur/devis/{devis['id']}/envoyer/", format="json")
        self.assertEqual(r.status_code, 400)


class PiecesJointesDevis(TestCase):
    def test_pieces_de_la_demande_visibles_par_le_vendeur(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        v = f.vendeur("Faso Pièces")
        p = f.produit()
        f.offre(v, p, 100000)
        c = f.client(f.utilisateur("Awa"))
        d = c.post("/api/devis/demandes/", {"nom": "Avec plan"}, format="json").json()
        c.post(f"/api/devis/demandes/{d['id']}/lignes/", {"produit": p.pk, "quantite": 2}, format="json")
        r = c.post(f"/api/devis/demandes/{d['id']}/pieces/", {"fichiers": [SimpleUploadedFile("plan.pdf", b"%PDF-1.4 test")]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["pieces"][0]["nom"], "plan.pdf")
        c.post(f"/api/devis/demandes/{d['id']}/envoyer/", format="json")
        devis = f.client(v.gerant).get("/api/vendeur/devis/").json()["results"][0]
        self.assertEqual(devis["pieces_demande"][0]["nom"], "plan.pdf")
