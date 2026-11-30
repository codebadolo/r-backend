"""
Enrichit le catalogue de démonstration sur le modèle des fiches d'un distributeur IT (senetic.fr) :
caractéristiques techniques groupées par section avec unités, titres composés, points forts, dimensions,
informations fabricant, EAN, produits liés ; ajoute points d'accès, passerelle et batterie d'onduleur.

    python manage.py enrichir_catalogue       (idempotent, après seed_demo)
"""
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalogue.models import (Caracteristique, Categorie, CodeEAN, Marque, Produit, ProduitLie, TypeProduit,
                                   ValeurAutorisee, ValeurCaracteristique)
from apps.catalogue.serializers import ProduitEcritureSerializer
from apps.comptes.models import Utilisateur
from apps.offres import services as offres_services
from apps.offres.models import MouvementStock, Offre, Stock
from apps.vendeurs.models import Vendeur

from ._fiches_demo import CATEGORIES, FICHES, LIENS, TYPES


class Command(BaseCommand):
    help = "Enrichit les fiches produits de démonstration (caractéristiques groupées, titres, points forts…)."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("enrichir_catalogue est réservé au développement (DEBUG=True).")
        self.admin = Utilisateur.objects.filter(is_superuser=True).first()
        types = self.types()
        self.categories(types)
        n_fiches, n_valeurs = 0, 0
        for ref, fiche in FICHES.items():
            produit = self.fiche(ref, fiche)
            if produit:
                n_fiches += 1
                n_valeurs += len(fiche.get("valeurs", {}))
        self.liens()
        self.stdout.write(self.style.SUCCESS(
            f"Catalogue enrichi : {sum(len(c) for c in TYPES.values())} caractéristiques sur {len(TYPES)} types, "
            f"{n_fiches} fiches, {n_valeurs} valeurs techniques, {len(LIENS)} produits liés."))

    # ------------------------------------------------------------------ référentiel
    def types(self):
        res = {}
        for nom, caracs in TYPES.items():
            t, _ = TypeProduit.objects.get_or_create(nom=nom)
            for ordre, (code, libelle, groupe, fmt, unite, filtrable, type_filtre, sur_carte, obligatoire, valeurs) in enumerate(caracs):
                c, _ = Caracteristique.objects.update_or_create(type_produit=t, code=code, defaults={
                    "nom": libelle, "groupe": groupe, "format": fmt, "unite": unite, "filtrable": filtrable,
                    "type_filtre": type_filtre, "sur_carte": sur_carte, "obligatoire": obligatoire, "ordre": ordre})
                for v in valeurs:
                    ValeurAutorisee.objects.get_or_create(caracteristique=c, valeur=v)
            res[nom] = t
        return res

    def categories(self, types):
        for nom, parent, type_nom in CATEGORIES:
            famille = Categorie.objects.get(nom=parent, parent=None)
            Categorie.objects.get_or_create(nom=nom, parent=famille, defaults={"type_produit": types[type_nom], "active": True})

    # ------------------------------------------------------------------ fiches
    def fiche(self, ref, d):
        produit = Produit.objects.filter(reference_fabricant=ref).first()
        nouveau = d.get("nouveau")
        if produit is None:
            if not nouveau:
                self.stdout.write(self.style.WARNING(f"{ref} : fiche absente (lancez seed_demo / seed_activite), ignorée."))
                return None
            marque, _ = Marque.objects.get_or_create(nom=nouveau["marque"])
            produit = Produit.objects.create(titre=d["titre"], reference_fabricant=ref, marque=marque, statut="publiee",
                                             categorie=Categorie.objects.get(nom=nouveau["categorie"]), cree_par=self.admin)
        largeur = longueur = hauteur = None
        if d.get("dimensions"):
            largeur, longueur, hauteur = d["dimensions"]
        for champ, valeur in (("titre", d["titre"]), ("gamme", d.get("gamme", "")), ("modele", d.get("modele", "")),
                              ("description", d.get("description", "")), ("points_forts", d.get("points_forts", [])),
                              ("consignes_securite", d.get("consignes_securite", "")), ("fabricant_infos", d.get("fabricant", {})),
                              ("seo_titre", d["titre"][:255]), ("seo_description", (d.get("description") or "")[:300])):
            setattr(produit, champ, valeur)
        if d.get("poids_kg"):
            produit.poids_kg = Decimal(str(d["poids_kg"]))
        if largeur:
            produit.largeur_mm, produit.longueur_mm, produit.hauteur_mm = largeur, longueur, hauteur
        produit.mots_cles = ", ".join(filter(None, [produit.marque.nom, d.get("gamme"), d.get("modele"), ref]))
        produit.save()
        for code in d.get("eans", []):
            CodeEAN.objects.get_or_create(code=code, defaults={"produit": produit})
        self.valeurs(produit, d.get("valeurs", {}))
        produit.reindexer()
        if nouveau:
            self.offres(produit, nouveau["prix_ht"])
        return produit

    def valeurs(self, produit, valeurs):
        type_produit = produit.categorie.type_effectif()
        if not type_produit:
            return
        caracs = {c.code: c for c in type_produit.caracteristiques.all()}
        entrees = []
        for code, valeur in valeurs.items():
            c = caracs.get(code)
            if c is None:
                raise CommandError(f"{produit.reference_fabricant} : caractéristique « {code} » inconnue pour {type_produit}.")
            if c.format in (Caracteristique.Format.LISTE, Caracteristique.Format.LISTE_MULTIPLE):
                for v in valeur if isinstance(valeur, list) else [valeur]:
                    ValeurAutorisee.objects.get_or_create(caracteristique=c, valeur=v)
            entrees.append({"caracteristique": c, "valeur": valeur})
        # Les anciennes valeurs d'un code retiré sont supprimées pour repartir d'une fiche propre
        ValeurCaracteristique.objects.filter(produit=produit).exclude(caracteristique__code__in=valeurs.keys()).delete()
        ProduitEcritureSerializer()._enregistrer_valeurs(produit, entrees)

    def offres(self, produit, prix_ht):
        """Offres des vendeurs actifs sur une fiche nouvelle (écarts de prix et délais différents)."""
        vendeurs = list(Vendeur.objects.filter(statut="actif").order_by("id")[:3])
        for i, v in enumerate(vendeurs):
            if i == 2 and prix_ht < 100000:
                continue
            offre, cree = Offre.objects.get_or_create(vendeur=v, produit=produit, etat="neuf", defaults={
                "prix_ht": int(round(prix_ht * (1 + 0.035 * i), -2)), "statut": "active", "garantie_mois": 12,
                "reference_vendeur": f"{v.slug[:4].upper()}-{produit.reference_fabricant}", "delai_expedition_jours": 1 + i})
            if cree:
                stock = Stock.objects.create(offre=offre, entrepot=v.entrepots.first(), seuil_alerte=2)
                offres_services.mouvement_manuel(stock, MouvementStock.Type.ENTREE, 12 + 6 * i, self.admin, "Stock de démonstration")
                offres_services.enregistrer_prix(offre)
                offres_services.maj_statut_disponibilite(offre)

    def liens(self):
        refs = {p.reference_fabricant: p for p in Produit.objects.filter(reference_fabricant__in={r for l in LIENS for r in l[:2]})}
        for i, (a, b, type_lien) in enumerate(LIENS):
            if a in refs and b in refs:
                ProduitLie.objects.get_or_create(produit=refs[a], lie=refs[b], type=type_lien, defaults={"ordre": i})
