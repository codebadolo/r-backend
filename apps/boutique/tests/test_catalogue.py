"""Export du catalogue au format de la boutique Projet-RohStore (forme de CATALOGUE_EXEMPLE)."""
from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.boutique.adaptateur import chemin_categorie, description_en_blocs
from apps.catalogue.models import Caracteristique, ValeurCaracteristique
from apps.core.tests import fabrique as f
from apps.vendeurs.models import Vendeur


class CatalogueBoutique(TestCase):
    def setUp(self):
        cache.clear()
        self.v = f.vendeur("Faso Digital", frais=1500, delai_livraison=1)
        self.p = f.produit()
        self.cat = self.p.categorie
        for code, valeur in (("ports", {"valeur_nombre": 24}), ("poe", {"valeur_booleen": True})):
            ValeurCaracteristique.objects.create(
                produit=self.p, caracteristique=Caracteristique.objects.get(code=code), **valeur)
        self.o = f.offre(self.v, self.p, 285000, stock=4, paliers={10: 270000}, reference_vendeur="FD-SW-24")

    def lire(self):
        r = f.client().get("/api/boutique/catalogue/")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_forme_du_catalogue(self):
        d = self.lire()
        for cle in ("categories", "marques", "vendeurs", "produits", "quartiers", "villes", "libellesCaracteristiques"):
            self.assertIn(cle, d)
        p = next(x for x in d["produits"] if x["id"] == self.p.id)
        self.assertEqual(p["nom"], self.p.titre)
        self.assertEqual(p["marque"], "ubiquiti")
        self.assertEqual(p["ref"], "USW-PRO-24")
        self.assertEqual(p["categorie"], "reseau/switches")
        # Carte et facettes : valeurs affichées ; curseurs : mesures numériques
        self.assertEqual(p["caracteristiques"], {"ports": "24", "poe": "Oui"})
        self.assertEqual(p["mesures"], {"ports": 24})
        self.assertEqual(d["libellesCaracteristiques"]["ports"], "Nombre de ports")

    def test_offre_au_format_boutique(self):
        o = next(x for x in self.lire()["produits"] if x["id"] == self.p.id)["offres"][0]
        self.assertEqual(o["id"], self.v.slug)  # offre neuve : identifiant = slug du vendeur
        self.assertEqual(o["idServeur"], self.o.pk)
        self.assertEqual((o["vendeur"], o["etat"], o["prixHT"], o["stock"]), (self.v.slug, "neuf", 285000, 4))
        self.assertEqual(o["paliers"], [{"aPartirDe": 10, "prixHT": 270000}])
        self.assertEqual(o["refVendeur"], "FD-SW-24")

    def test_vendeur_et_grille_de_livraison(self):
        v = next(x for x in self.lire()["vendeurs"] if x["slug"] == self.v.slug)
        self.assertEqual(v["statut"], "actif")
        self.assertEqual(v["tarifs"]["Ouagadougou"]["domicile"], [1500, 1, 3])
        self.assertIn("Ouagadougou", v["villesLivrees"])

    def test_vendeur_suspendu_non_exporte(self):
        self.v.statut = Vendeur.Statut.SUSPENDU
        self.v.save()
        d = self.lire()
        self.assertNotIn(self.v.slug, [x["slug"] for x in d["vendeurs"]])
        p = next(x for x in d["produits"] if x["id"] == self.p.id)
        self.assertEqual(p["offres"], [])  # produit publié mais indisponible

    def test_chemin_boutique_prioritaire(self):
        self.cat.chemin_boutique = "reseau/switches/switches-poe"
        self.cat.save()
        self.assertEqual(chemin_categorie(self.cat), "reseau/switches/switches-poe")
        p = next(x for x in self.lire()["produits"] if x["id"] == self.p.id)
        self.assertEqual(p["categorie"], "reseau/switches/switches-poe")

    def test_filtres_techniques_du_type_produit(self):
        cat = next(c for c in self.lire()["categories"] if c["slug"] == "reseau/switches")
        types = {x["id"]: x["type"] for x in cat["filtresTechniques"]}
        self.assertEqual(types, {"ports": "curseur", "poe": "oui"})

    def test_description_en_blocs(self):
        blocs = description_en_blocs("## Titre\nUn **switch** PoE.\n\n- un\n- deux")
        self.assertEqual(blocs[0], {"type": "titre", "texte": "Titre"})
        self.assertEqual(blocs[1]["contenu"], [{"texte": "Un "}, {"texte": "switch", "gras": True}, {"texte": " PoE."}])
        self.assertEqual(blocs[2]["type"], "liste")


class CodeDeveloppement(TestCase):
    @override_settings(DEBUG=True, ROHSTORE_EXPOSER_CODE_DEV=True)
    def test_code_rendu_en_developpement(self):
        r = f.client().post("/api/comptes/code/", {"destination": "70 44 55 66", "but": "inscription"}, format="json")
        self.assertEqual(len(r.json()["code_dev"]), 6)

    @override_settings(DEBUG=False, ROHSTORE_EXPOSER_CODE_DEV=True)
    def test_code_jamais_rendu_hors_debug(self):
        r = f.client().post("/api/comptes/code/", {"destination": "70 44 55 67", "but": "inscription"}, format="json")
        self.assertNotIn("code_dev", r.json())


@override_settings(CORS_ALLOWED_ORIGINS=["http://boutique.test"])
class EntetesCORS(TestCase):
    def test_en_tetes_de_l_api_autorises(self):
        r = f.client().options("/api/vendeur/sous-commandes/", HTTP_ORIGIN="http://boutique.test",
                               HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
                               HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,x-vendeur,x-panier")
        autorises = r.headers.get("access-control-allow-headers", "")
        self.assertIn("x-vendeur", autorises)
        self.assertIn("x-panier", autorises)


class InvalidationCache(TestCase):
    def test_changement_de_prix_visible_immediatement(self):
        cache.clear()
        v = f.vendeur("Kaya Énergie")
        o = f.offre(v, f.produit(), 50000)
        lire = lambda: next(x for x in f.client().get("/api/boutique/catalogue/").json()["produits"] if x["id"] == o.produit_id)
        self.assertEqual(lire()["offres"][0]["prixHT"], 50000)
        o.prix_ht = 45000
        o.save()
        self.assertEqual(lire()["offres"][0]["prixHT"], 45000)

    def test_inventaire_visible_immediatement(self):
        from apps.offres import services
        from apps.offres.models import MouvementStock

        cache.clear()
        v = f.vendeur("Sahel Stock")
        o = f.offre(v, f.produit(), 30000, stock=7)
        lire = lambda: next(x for x in f.client().get("/api/boutique/catalogue/").json()["produits"] if x["id"] == o.produit_id)
        self.assertEqual(lire()["offres"][0]["stock"], 7)
        with self.captureOnCommitCallbacks(execute=True):
            services.mouvement_manuel(o.stocks.first(), MouvementStock.Type.CORRECTION, -2, v.gerant, "Inventaire")
        self.assertEqual(lire()["offres"][0]["stock"], 5)
