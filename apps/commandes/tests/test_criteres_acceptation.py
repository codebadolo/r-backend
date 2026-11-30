"""
Critères d'acceptation du cahier des charges v0.3 (un test = un critère, référencé par son module).
"""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.commandes.creation import creer_commande
from apps.commandes.cycle import FINAUX, transitionner, traiter_echeances
from apps.commandes.models import StatutSC
from apps.core.exceptions import RegleMetier
from apps.core.tests import fabrique as f
from apps.finances import services as fin
from apps.finances.models import TauxCommission
from apps.offres.models import Offre
from apps.offres.services import meilleure_offre
from apps.paiements.services import confirmer, rembourser

S = StatutSC


def payer(cde, ref="TX"):
    p = cde.paiements.create(moyen="mobile_money", montant=cde.total_ttc, statut="en_attente")
    return confirmer(p.reference_interne, f"{ref}-{cde.pk}", cde.total_ttc)


class FicheProduit(TestCase):
    def test_FIC_meilleure_offre_au_prix_livre(self):
        """A : 50 000 + 2 000 ; B : 49 000 + 5 000 ; C : 51 000 livraison gratuite → C meilleure offre."""
        p = f.produit()
        a, b, c = f.vendeur("A", frais=2000), f.vendeur("B", frais=5000), f.vendeur("C", frais=0)
        for v, prix in ((a, 50000), (b, 49000), (c, 51000)):
            f.offre(v, p, prix, taux_tva=0)
        best = meilleure_offre(p, f.ouaga())
        self.assertEqual(best["offre"].vendeur, c)
        r = f.client().get(f"/api/catalogue/produits/{p.slug}/offres/?ville={f.ouaga().id}").json()
        self.assertEqual({o["vendeur"]["nom"]: o["prix_livre"] for o in r}, {"B": 54000, "A": 52000, "C": 51000})

    def test_FIC_prix_degressif(self):
        """10 unités avec « 10+ : 45 000 HT » → 45 000 HT l'unité."""
        o = f.offre(f.vendeur(), f.produit(), 50000, paliers={10: 45000})
        self.assertEqual(o.prix_unitaire_ht(10), 45000)
        self.assertEqual(o.prix_unitaire_ht(9), 50000)

    def test_FIC_alerte_retour_en_stock(self):
        from apps.catalogue.models import AlerteProduit
        from apps.offres import services
        from apps.offres.models import MouvementStock

        acheteur = f.utilisateur()
        v = f.vendeur()
        o = f.offre(v, f.produit(), 10000, stock=0)
        self.assertEqual(Offre.objects.get(pk=o.pk).statut, "rupture")
        AlerteProduit.objects.create(utilisateur=acheteur, produit=o.produit, type="retour_stock")
        with self.captureOnCommitCallbacks(execute=True):
            services.mouvement_manuel(o.stocks.first(), MouvementStock.Type.ENTREE, 5, v.gerant)
        self.assertEqual(Offre.objects.get(pk=o.pk).statut, "active")
        self.assertFalse(AlerteProduit.objects.get().active)


class Recherche(TestCase):
    def test_RCH_reference_approximative(self):
        """« usw pro 24 » propose la fiche « USW-PRO-24 » en première suggestion."""
        p = f.produit()
        f.offre(f.vendeur(), p, 100000)
        f.produit(titre="Ubiquiti UniFi Switch Lite 8", ref="USW-LITE-8-POE")
        r = f.client().get("/api/catalogue/recherche/suggestions/?q=usw pro 24").json()
        self.assertEqual(r.get("fiche"), p.slug)

    def test_RCH_ean_ouvre_la_fiche(self):
        p = f.produit(ean="0810010071234")
        r = f.client().get("/api/catalogue/recherche/suggestions/?q=0810010071234").json()
        self.assertEqual(r["fiche"], p.slug)

    def test_RCH_accents_et_pluriels(self):
        cat, marque = f.catalogue_switch()
        p = f.produit(titre="Onduleur APC Back-UPS 1400 VA", ref="BX1400", categorie=cat, marque=marque)
        f.offre(f.vendeur(), p, 80000)
        r = f.client().get("/api/catalogue/produits/?q=onduleurs").json()
        self.assertEqual([x["slug"] for x in r["results"]], [p.slug])

    def test_RCH_recherche_sans_resultat_enregistree(self):
        from apps.catalogue.models import RechercheSansResultat

        f.client().get("/api/catalogue/produits/?q=introuvable")
        self.assertTrue(RechercheSansResultat.objects.filter(terme="introuvable").exists())


class Panier(TestCase):
    def test_PAN_regroupement_par_vendeur(self):
        """2 articles du vendeur A et 1 du vendeur B → 2 groupes, chacun ses frais, un seul total TTC."""
        a, b = f.vendeur("A", frais=1000), f.vendeur("B", frais=1500)
        p1, p2, p3 = f.produit(ref="R1"), f.produit(titre="Switch 2", ref="R2"), f.produit(titre="Switch 3", ref="R3")
        oa1, oa2, ob = f.offre(a, p1, 10000), f.offre(a, p2, 20000), f.offre(b, p3, 5000)
        acheteur = f.utilisateur()
        c = f.client(acheteur)
        c.patch("/api/panier/", {"ville": f.ouaga().id}, format="json")
        for o in (oa1, oa2, ob):
            c.post("/api/panier/lignes/", {"offre": o.id, "quantite": 1}, format="json")
        r = c.get("/api/panier/").json()
        self.assertEqual(len(r["groupes"]), 2)
        frais = sorted(g["frais_livraison_estimes"] for g in r["groupes"])
        self.assertEqual(frais, [1000, 1500])
        self.assertEqual(r["totaux"]["ttc"], 11800 + 23600 + 5900 + 1000 + 1500)

    def test_PAN_changement_de_prix_signale(self):
        acheteur = f.utilisateur()
        o = f.offre(f.vendeur(), f.produit(), 10000)
        c = f.client(acheteur)
        c.post("/api/panier/lignes/", {"offre": o.id, "quantite": 1}, format="json")
        Offre.objects.filter(pk=o.pk).update(prix_ht=9000)
        r = c.get("/api/panier/").json()
        self.assertTrue(any("est passé de" in a for a in r["alertes"]))

    def test_FIC_quantite_superieure_au_stock_refusee(self):
        o = f.offre(f.vendeur(), f.produit(), 10000, stock=3)
        r = f.client(f.utilisateur()).post("/api/panier/lignes/", {"offre": o.id, "quantite": 5}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("3", r.json()["detail"])


class ParcoursCommande(TestCase):
    def setUp(self):
        TauxCommission.objects.create(categorie=None, taux=10, date_effet=timezone.localdate() - timedelta(days=1))
        self.vendeur = f.vendeur("A", frais=0)
        self.offre = f.offre(self.vendeur, f.produit(), 100000, taux_tva=0, stock=5)
        self.acheteur = f.utilisateur()
        self.adresse = f.adresse(self.acheteur)

    def commande(self, quantite=1, **kw):
        return creer_commande(self.acheteur, [(self.offre, quantite)], self.adresse, "mobile_money", accepte_cgv=True, **kw)

    def test_parcours_complet_et_VFI_disponible(self):
        """Sous-commande de 100 000 TTC, commission 10 %, livrée depuis 7 jours sans réclamation → 90 000 disponible."""
        cde = self.commande()
        sc = cde.sous_commandes.get()
        stock = self.offre.stocks.first()
        stock.refresh_from_db()
        self.assertEqual(stock.quantite_reservee, 1)  # réservé à la création
        with self.captureOnCommitCallbacks(execute=True):
            payer(cde)
        sc.refresh_from_db()
        self.assertEqual(sc.statut, S.PAYEE)
        self.assertTrue(self.vendeur.gerant.notifications.filter(evenement="sous_commande.nouvelle").exists())
        transitionner(sc, S.ACCEPTEE, self.vendeur.gerant)
        stock.refresh_from_db()
        self.assertEqual((stock.quantite_physique, stock.quantite_reservee), (4, 0))  # décrémenté à l'acceptation
        transitionner(sc, S.EXPEDIEE, self.vendeur.gerant)
        transitionner(sc, S.EN_LIVRAISON, self.vendeur.gerant)
        sc.refresh_from_db()
        with self.assertRaises(RegleMetier):
            transitionner(sc, S.LIVREE, self.vendeur.gerant, code="000000" if sc.code_livraison != "000000" else "111111")
        transitionner(sc, S.LIVREE, self.vendeur.gerant, code=sc.code_livraison)
        self.assertEqual(fin.soldes(self.vendeur)["disponible"], 0)
        traiter_echeances(timezone.now() + timedelta(days=7, minutes=1))
        sc.refresh_from_db()
        self.assertEqual(sc.statut, S.CLOTUREE)
        self.assertEqual(fin.soldes(self.vendeur)["disponible"], 90000)

    def test_6_1_statuts_definitifs_et_transitions_interdites(self):
        cde = self.commande()
        sc = cde.sous_commandes.get()
        with self.assertRaises(RegleMetier):
            transitionner(sc, S.EXPEDIEE)  # en attente de paiement -> expédiée : interdit
        transitionner(sc, S.ANNULEE)
        for vers in S.values:
            with self.assertRaises(RegleMetier):
                transitionner(sc, vers)
        self.assertIn(S.ANNULEE, FINAUX)

    def test_CDE_expiration_du_delai_de_paiement_libere_le_stock(self):
        cde = self.commande(quantite=2)
        traiter_echeances(timezone.now() + timedelta(minutes=31))
        cde.refresh_from_db()
        self.assertEqual(cde.statut_paiement, "expiree")
        self.assertEqual(cde.sous_commandes.get().statut, S.ANNULEE)
        self.assertEqual(self.offre.stocks.first().quantite_reservee, 0)

    def test_6_1_derniere_unite_jamais_payee_deux_fois(self):
        Offre.objects.filter(pk=self.offre.pk).update(vente_sur_commande=False)
        self.commande(quantite=5)
        autre = f.utilisateur()
        with self.assertRaises(RegleMetier):
            creer_commande(autre, [(self.offre, 1)], f.adresse(autre), "mobile_money", accepte_cgv=True)

    def test_PAI_08_paiement_en_double_rembourse(self):
        cde = self.commande()
        payer(cde, "A")
        p2 = cde.paiements.create(moyen="mobile_money", montant=cde.total_ttc, statut="en_attente")
        confirmer(p2.reference_interne, "B-2", cde.total_ttc)
        self.assertEqual(cde.remboursements.filter(motif="Paiement en double", statut="execute").count(), 1)

    def test_VCD_expiration_sans_acceptation_rembourse_et_incident(self):
        cde = self.commande()
        payer(cde)
        with self.captureOnCommitCallbacks(execute=True):
            traiter_echeances(timezone.now() + timedelta(days=4))
        sc = cde.sous_commandes.get()
        self.assertEqual(sc.statut, S.EXPIREE)
        self.assertEqual(cde.remboursements.get().montant, 100000)
        self.assertTrue(self.vendeur.incidents.filter(type="expiration").exists())
        self.assertEqual(self.offre.stocks.first().quantite_reservee, 0)

    def test_VCD_acceptation_partielle(self):
        cde = self.commande(quantite=2)
        payer(cde)
        sc = cde.sous_commandes.get()
        ligne = sc.lignes.get()
        with self.captureOnCommitCallbacks(execute=True):
            transitionner(sc, S.ACCEPTEE, self.vendeur.gerant, "Rupture", refus={str(ligne.pk): 1})
        self.assertEqual(cde.remboursements.get().montant, 100000)
        stock = self.offre.stocks.first()
        self.assertEqual((stock.quantite_physique, stock.quantite_reservee), (4, 0))

    def test_ADM_FIN_remboursement_apres_reversement_deduit(self):
        """Un remboursement de 20 000 après reversement apparaît en débit et est déduit du reversement suivant."""
        cde = self.commande()
        payer(cde)
        sc = cde.sous_commandes.get()
        for vers in (S.ACCEPTEE, S.EXPEDIEE, S.EN_LIVRAISON):
            transitionner(sc, vers)
        sc.refresh_from_db()
        transitionner(sc, S.LIVREE, code=sc.code_livraison)
        transitionner(sc, S.CLOTUREE)
        comptable = f.personnel("comptable")
        cycle = fin.calculer_cycle()
        fin.valider_cycle(cycle, comptable)
        fin.executer_cycle(cycle, comptable)
        self.assertEqual(fin.soldes(self.vendeur), {"en_attente": 0, "bloque": 0, "disponible": 0, "reverse": 90000})
        sc.refresh_from_db()
        rembourser(cde, 20000, "Geste commercial vendeur", sous_commande=sc)
        self.assertEqual(fin.soldes(self.vendeur)["disponible"], -20000 + 2000)  # commission restituée
        self.assertTrue(sc.factures.filter(type="avoir").exists() or not sc.factures.exists())

    def test_ADM_FIN_cycle_valide_avant_execution_et_execution_unique(self):
        comptable = f.personnel("comptable")
        cycle = fin.calculer_cycle()
        with self.assertRaises(RegleMetier):
            fin.executer_cycle(cycle, comptable)
        fin.valider_cycle(cycle, comptable)
        fin.executer_cycle(cycle, comptable)
        with self.assertRaises(RegleMetier):
            fin.executer_cycle(cycle, comptable)

    def test_paiement_livraison_refuse_si_vendeur_ne_l_accepte_pas(self):
        with self.assertRaises(RegleMetier):
            creer_commande(self.acheteur, [(self.offre, 1)], self.adresse, "livraison", accepte_cgv=True)

    def test_cgv_obligatoires(self):
        with self.assertRaises(RegleMetier):
            creer_commande(self.acheteur, [(self.offre, 1)], self.adresse, "mobile_money", accepte_cgv=False)


class Devis(TestCase):
    def test_DEM_repartition_par_vendeur(self):
        """3 lignes (2 du vendeur A, 1 du vendeur B) → 2 devis vendeurs, visibles par l'acheteur sur une même page."""
        from apps.devis.models import DemandeDevis, LigneDemande
        from apps.devis.services import emettre, envoyer

        a, b = f.vendeur("A"), f.vendeur("B")
        oa1 = f.offre(a, f.produit(ref="X1"), 10000)
        oa2 = f.offre(a, f.produit(titre="Switch Y", ref="X2"), 10000)
        ob = f.offre(b, f.produit(titre="Switch Z", ref="X3"), 10000)
        acheteur = f.utilisateur()
        d = DemandeDevis.objects.create(acheteur=acheteur, nom="Salle informatique")
        for o in (oa1, oa2, ob):
            LigneDemande.objects.create(demande=d, produit=o.produit, offre=o, quantite=2)
        envoyer(d)
        self.assertEqual(d.devis.count(), 2)
        for dv in d.devis.all():
            emettre(dv, None)
        r = f.client(acheteur).get(f"/api/devis/demandes/{d.id}/").json()
        self.assertEqual(len(r["devis"]), 2)
        self.assertEqual(r["statut"], "devis_recu")

    def test_DEM_acceptation_au_prix_negocie(self):
        """Devis de 1 200 000 FCFA TTC accepté → commande de ce montant, sans recalcul au prix public."""
        from apps.devis.models import DemandeDevis, LigneDemande
        from apps.devis.services import accepter, emettre, envoyer

        v = f.vendeur("A", frais=0)
        o = f.offre(v, f.produit(), 150000, taux_tva=0, stock=20)
        acheteur = f.utilisateur()
        d = DemandeDevis.objects.create(acheteur=acheteur)
        LigneDemande.objects.create(demande=d, produit=o.produit, offre=o, quantite=10)
        envoyer(d)
        dv = d.devis.get()
        dv.lignes.update(prix_unitaire_ht=120000)
        emettre(dv, v.gerant)
        cde = accepter(dv, acheteur, None, f.adresse(acheteur), "virement", True)
        self.assertEqual(cde.total_ttc, 1200000)
        dv.refresh_from_db()
        self.assertEqual(dv.statut, "accepte")


class OffresVendeur(TestCase):
    def test_VOF_ean_existant_redirige_vers_la_fiche(self):
        p = f.produit(ean="3760000000001")
        v = f.vendeur()
        cat, marque = f.catalogue_switch()
        r = f.client(v.gerant).post("/api/vendeur/fiches/", {
            "titre": "Doublon", "marque": marque.id, "categorie": cat.id, "reference_fabricant": "AUTRE",
            "eans": ["3760000000001"], "valeurs": []}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["fiche_existante"], [p.slug])

    def test_VOF_une_offre_par_fiche_et_par_etat(self):
        v = f.vendeur()
        p = f.produit()
        f.offre(v, p, 10000)
        r = f.client(v.gerant).post("/api/vendeur/offres/", {"produit": p.id, "prix_ht": 9000, "etat": "neuf"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_VOF_prix_anormal_retenu(self):
        p = f.produit()
        f.offre(f.vendeur("A"), p, 100000)
        f.offre(f.vendeur("B"), p, 102000)
        v = f.vendeur("C")
        r = f.client(v.gerant).post("/api/vendeur/offres/", {"produit": p.id, "prix_ht": 10000}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["statut"], "en_attente")

    def test_VOF_import_avec_rapport_ligne_par_ligne(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        v = f.vendeur()
        for i in range(8):
            f.offre(v, f.produit(titre=f"Switch {i}", ref=f"SW-{i}"), 10000, reference_vendeur=f"REF{i}")
        lignes = ["reference_vendeur;prix_ht;stock"] + [f"REF{i};{11000 + i};{i + 1}" for i in range(8)]
        lignes += ["INCONNUE;5000;1", "REF1;pas-un-prix;2"]
        fichier = SimpleUploadedFile("offres.csv", "\n".join(lignes).encode(), content_type="text/csv")
        r = f.client(v.gerant).post("/api/vendeur/offres/import/", {"fichier": fichier}, format="multipart").json()
        self.assertEqual((r["mises_a_jour"], r["erreurs"]), (8, 2))
        self.assertEqual(Offre.objects.get(reference_vendeur="REF3").prix_ht, 11003)


class Avis(TestCase):
    def test_AVI_avis_reserve_aux_acheteurs_livres(self):
        v = f.vendeur(frais=0)
        o = f.offre(v, f.produit(), 10000)
        acheteur = f.utilisateur()
        cde = creer_commande(acheteur, [(o, 1)], f.adresse(acheteur), "mobile_money", accepte_cgv=True)
        payer(cde)
        ligne = cde.sous_commandes.get().lignes.get()
        donnees = {"ligne_commande": ligne.id, "note": 5, "titre": "Parfait", "commentaire": "Très bon switch, livré vite."}
        self.assertEqual(f.client(acheteur).post("/api/avis/produits/", donnees, format="json").status_code, 400)
        sc = cde.sous_commandes.get()
        for vers in (S.ACCEPTEE, S.EXPEDIEE, S.EN_LIVRAISON):
            transitionner(sc, vers)
        sc.refresh_from_db()
        transitionner(sc, S.LIVREE, code=sc.code_livraison)
        self.assertEqual(f.client(acheteur).post("/api/avis/produits/", donnees, format="json").status_code, 201)
        self.assertEqual(f.client(acheteur).post("/api/avis/produits/", donnees, format="json").status_code, 400)


class Litiges(TestCase):
    def test_RET_reclamation_bloque_puis_decision_rembourse(self):
        v = f.vendeur(frais=0)
        o = f.offre(v, f.produit(), 50000, taux_tva=0)
        acheteur = f.utilisateur()
        cde = creer_commande(acheteur, [(o, 1)], f.adresse(acheteur), "mobile_money", accepte_cgv=True)
        payer(cde)
        sc = cde.sous_commandes.get()
        for vers in (S.ACCEPTEE, S.EXPEDIEE, S.EN_LIVRAISON):
            transitionner(sc, vers)
        sc.refresh_from_db()
        transitionner(sc, S.LIVREE, code=sc.code_livraison)
        c = f.client(acheteur)
        r = c.post("/api/reclamations/", {"sous_commande": sc.id, "motif": "defectueux", "description": "Ne s'allume pas",
                                          "solution_souhaitee": "remboursement",
                                          "lignes": [{"ligne": sc.lignes.get().id, "quantite": 1}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sc.refresh_from_db()
        self.assertEqual(sc.statut, S.EN_LITIGE)
        self.assertEqual(fin.soldes(v)["bloque"], 45000)
        rec_id = r.json()["id"]
        # Vendeur sans réponse dans le délai → médiation → décision de l'opérateur
        with mock.patch("apps.litiges.services.timezone.now", return_value=timezone.now() + timedelta(days=3)):
            self.assertEqual(c.post(f"/api/reclamations/{rec_id}/mediation/").status_code, 200)
        agent = f.client(f.personnel("service_client"))
        r = agent.post(f"/api/admin/reclamations/{rec_id}/decider/", {"decision": "remboursement_total",
                                                                      "motif": "Produit défectueux avéré"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        sc.refresh_from_db()
        self.assertEqual(sc.statut, S.REMBOURSEE)
        self.assertEqual(fin.soldes(v)["disponible"] + fin.soldes(v)["bloque"] + fin.soldes(v)["en_attente"], 0)
        self.assertTrue(v.incidents.filter(type="litige_perdu").exists())
