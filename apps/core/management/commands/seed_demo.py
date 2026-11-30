"""Données de démonstration (développement uniquement) : catalogue, vendeurs, offres, comptes."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.catalogue.models import Caracteristique, Categorie, Marque, Produit, TypeProduit, ValeurAutorisee, ValeurCaracteristique
from apps.comptes.models import Utilisateur
from apps.core.models import DocumentLegal, Ville
from apps.finances.models import TauxCommission
from apps.livraisons.models import ModeLivraison, TrancheTarif
from apps.offres import services
from apps.offres.models import MouvementStock, Offre, PrixDegressif, Stock
from apps.vendeurs.models import CompteReversement, Entrepot, MembreVendeur, Vendeur

MOT_DE_PASSE = "Demo2026rohstore"

TYPES = {
    "Switch": [("ports", "Nombre de ports", "Connectivité", "nombre", "", True), ("poe", "PoE", "Alimentation", "booleen", "", True),
               ("niveau", "Niveau", "Généralités", "liste", "", True)],
    "Ordinateur portable": [("processeur", "Processeur", "Performances", "texte", "", False),
                            ("memoire", "Mémoire vive", "Performances", "liste", "", True),
                            ("ecran", "Taille d'écran", "Généralités", "nombre", "pouces", True)],
    "Onduleur": [("puissance", "Puissance", "Alimentation", "nombre", "VA", True),
                 ("technologie", "Technologie", "Généralités", "liste", "", True)],
}
LISTES = {"niveau": ["L2", "L3"], "memoire": ["8 Go", "16 Go", "32 Go"], "technologie": ["Off-line", "Line-interactive", "On-line"]}

PRODUITS = [
    ("Switch", "Switches", "Ubiquiti", "UniFi Switch Pro 24 PoE", "USW-PRO-24-POE", {"ports": 24, "poe": True, "niveau": "L3"}, 420000),
    ("Switch", "Switches", "TP-Link", "Switch TL-SG1016D 16 ports Gigabit", "TL-SG1016D", {"ports": 16, "poe": False, "niveau": "L2"}, 38000),
    ("Ordinateur portable", "Ordinateurs portables", "HP", "HP ProBook 450 G10 i5 16 Go 512 Go", "85B70EA", {"processeur": "Intel Core i5-1335U", "memoire": "16 Go", "ecran": 15.6}, 520000),
    ("Ordinateur portable", "Ordinateurs portables", "Lenovo", "Lenovo ThinkPad E14 Gen 5 i7 16 Go", "21JK0083FR", {"processeur": "Intel Core i7-1355U", "memoire": "16 Go", "ecran": 14}, 640000),
    ("Onduleur", "Onduleurs", "APC", "APC Back-UPS 1400 VA", "BX1400MI", {"puissance": 1400, "technologie": "Line-interactive"}, 95000),
    ("Onduleur", "Onduleurs", "Eaton", "Eaton 5E 2000 VA", "5E2000IUSB", {"puissance": 2000, "technologie": "Line-interactive"}, 145000),
]
CATEGORIES = {"Switches": ("Réseau", "Switch"), "Ordinateurs portables": ("Informatique", "Ordinateur portable"),
              "Onduleurs": ("Énergie et onduleurs", "Onduleur")}


class Command(BaseCommand):
    help = "Charge des données de démonstration (refusé si DEBUG est désactivé)."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo est réservé au développement (DEBUG=True).")
        ouaga, bobo = Ville.objects.get(nom="Ouagadougou"), Ville.objects.get(nom="Bobo-Dioulasso")
        TauxCommission.objects.get_or_create(categorie=None, date_effet=timezone.localdate() - timedelta(days=1), defaults={"taux": 10})
        for t, v in [("cgv", "1.0"), ("confidentialite", "1.0"), ("cgv_vendeurs", "1.0"), ("charte_qualite", "1.0"),
                     ("grille_commissions", "1.0")]:
            DocumentLegal.objects.get_or_create(type=t, version=v, defaults={"contenu": "À rédiger.", "en_vigueur_le": timezone.now()})
        defaut, _ = ModeLivraison.objects.get_or_create(vendeur=None, type="standard", defaults={
            "nom": "Livraison standard", "type_tarif": "montant", "tarif_fixe": 2500, "gratuit_a_partir_de": 500000, "delai_jours": 2})
        if not defaut.tranches.exists():
            TrancheTarif.objects.create(mode=defaut, borne_min=0, borne_max=100000, prix=2500)
            TrancheTarif.objects.create(mode=defaut, borne_min=100000, borne_max=None, prix=1500)

        types = {}
        for nom, caracs in TYPES.items():
            t, _ = TypeProduit.objects.get_or_create(nom=nom)
            for i, (code, libelle, groupe, fmt, unite, filtrable) in enumerate(caracs):
                c, _ = Caracteristique.objects.get_or_create(type_produit=t, code=code, defaults={
                    "nom": libelle, "groupe": groupe, "format": fmt, "unite": unite, "filtrable": filtrable,
                    "sur_carte": True, "ordre": i, "obligatoire": filtrable})
                for v in LISTES.get(code, []):
                    ValeurAutorisee.objects.get_or_create(caracteristique=c, valeur=v)
            types[nom] = t
        cats = {}
        for i, (nom, (famille, type_nom)) in enumerate(CATEGORIES.items()):
            fam, _ = Categorie.objects.get_or_create(nom=famille, parent=None, defaults={"ordre": i})
            cats[nom], _ = Categorie.objects.get_or_create(nom=nom, parent=fam, defaults={"type_produit": types[type_nom]})

        admin = self._compte("admin@rohstore.bf", "Admin", "RohStore", is_staff=True, is_superuser=True)
        for role in ("comptable", "service_client", "catalogue", "commercial"):
            u = self._compte(f"{role}@rohstore.bf", role.replace("_", " ").title(), "RohStore", is_staff=True)
            u.groups.add(Group.objects.get(name=role))
        self._compte("acheteur@demo.bf", "Awa", "Ouédraogo", telephone="+22670000001")

        vendeurs = [self._vendeur("RohStore", ouaga, est_operateur=True), self._vendeur("TechBurkina", ouaga),
                    self._vendeur("Bobo Informatique", bobo)]
        for i, (type_nom, cat, marque, titre, ref, valeurs, prix) in enumerate(PRODUITS):
            m, _ = Marque.objects.get_or_create(nom=marque)
            p, cree = Produit.objects.get_or_create(reference_fabricant=ref, marque=m, defaults={
                "titre": f"{marque} {titre}", "categorie": cats[cat], "statut": "publiee",
                "points_forts": ["Garantie constructeur", "Livraison à Ouagadougou et Bobo-Dioulasso"],
                "description": f"{marque} {titre} — fiche de démonstration.", "cree_par": admin})
            if cree:
                for code, val in valeurs.items():
                    c = Caracteristique.objects.get(type_produit=types[type_nom], code=code)
                    vc = ValeurCaracteristique.objects.create(produit=p, caracteristique=c)
                    if c.format == "nombre":
                        vc.valeur_nombre = val
                    elif c.format == "booleen":
                        vc.valeur_booleen = val
                    elif c.format == "liste":
                        vc.save()
                        vc.valeurs_liste.set([ValeurAutorisee.objects.get(caracteristique=c, valeur=val)])
                    else:
                        vc.valeur_texte = val
                    vc.save()
                p.reindexer()
            for j, v in enumerate(vendeurs):
                if (i + j) % 3 == 2:
                    continue
                o, cree = Offre.objects.get_or_create(vendeur=v, produit=p, etat="neuf", defaults={
                    "prix_ht": int(prix * (1 + 0.03 * j)), "statut": "active", "reference_vendeur": f"{v.slug[:4].upper()}-{ref}",
                    "garantie_mois": 12, "delai_expedition_jours": 1 + j, "paiement_livraison": j == 1})
                if cree:
                    s = Stock.objects.create(offre=o, entrepot=v.entrepots.first(), seuil_alerte=3)
                    services.mouvement_manuel(s, MouvementStock.Type.ENTREE, 5 + 7 * j, admin, "Stock de démonstration")
                    services.enregistrer_prix(o)
                    if j == 0:
                        PrixDegressif.objects.create(offre=o, quantite_min=10, prix_ht=int(prix * 0.93))
        self.stdout.write(self.style.SUCCESS(
            f"Démo chargée. Comptes (mot de passe « {MOT_DE_PASSE} ») : admin@rohstore.bf, comptable@rohstore.bf, "
            f"service_client@rohstore.bf, catalogue@rohstore.bf, commercial@rohstore.bf, acheteur@demo.bf, "
            f"gerant-rohstore@demo.bf, gerant-techburkina@demo.bf, gerant-bobo-informatique@demo.bf"))

    def _compte(self, email, prenom, nom, **extra):
        u = Utilisateur.objects.filter(email=email).first()
        if u is None:
            u = Utilisateur.objects.create_user(email=email, password=MOT_DE_PASSE, prenom=prenom, nom=nom,
                                                email_verifie=True, **extra)
        return u

    def _vendeur(self, nom, ville, est_operateur=False):
        from django.utils.text import slugify

        v, cree = Vendeur.objects.get_or_create(nom_commercial=nom, defaults={
            "raison_sociale": f"{nom} SARL", "rccm": f"BF-{slugify(nom)[:6].upper()}-2026-B-001", "ifu": f"000{len(nom)}1234X",
            "ville": ville, "statut": "actif", "est_operateur": est_operateur, "adresse": f"{ville.nom}, Burkina Faso",
            "accepte_paiement_livraison": True})
        if cree:
            gerant = self._compte(f"gerant-{slugify(nom)}@demo.bf", "Gérant", nom)
            MembreVendeur.objects.create(vendeur=v, utilisateur=gerant, role="gerant")
            Entrepot.objects.create(vendeur=v, nom=f"Entrepôt {ville.nom}", ville=ville, par_defaut=True)
            CompteReversement.objects.create(vendeur=v, type="mobile_money", operateur_mobile="orange",
                                             numero="+22670000099", titulaire=nom, statut="actif", confirme_par_code=True)
        return v
