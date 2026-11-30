"""Données de test réutilisables (vendeurs actifs, catalogue, offres, acheteurs, livraison)."""
from datetime import timedelta

from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalogue.models import Caracteristique, Categorie, CodeEAN, Marque, Produit, TypeProduit
from apps.comptes.models import Adresse, Utilisateur
from apps.core.models import Ville
from apps.livraisons.models import ModeLivraison
from apps.offres import services as offres_services
from apps.offres.models import MouvementStock, Offre, PrixDegressif, Stock
from apps.vendeurs.models import CompteReversement, Entrepot, MembreVendeur, Vendeur

_compteur = {"n": 0}


def _n():
    _compteur["n"] += 1
    return _compteur["n"]


def ouaga():
    return Ville.objects.get(nom="Ouagadougou")


def bobo():
    return Ville.objects.get(nom="Bobo-Dioulasso")


def utilisateur(prenom="Awa", **kw):
    n = _n()
    return Utilisateur.objects.create_user(
        email=kw.pop("email", f"u{n}@test.bf"), telephone=kw.pop("telephone", f"+22670{n:06d}"),
        password=kw.pop("password", "MotDePasse123"), prenom=prenom, nom=kw.pop("nom", "Test"), **kw)


def personnel(*roles):
    u = utilisateur("Agent", is_staff=True)
    for r in roles:
        u.groups.add(Group.objects.get_or_create(name=r)[0])
    return u


def client(user=None):
    c = APIClient()
    if user:
        c.force_authenticate(user)
    return c


def vendeur(nom="Vendeur A", frais=2000, delai_livraison=2, ville=None, **kw):
    gerant = utilisateur("Gérant")
    v = Vendeur.objects.create(
        nom_commercial=nom, raison_sociale=f"{nom} SARL", rccm=f"BF-OUA-{_n()}", ifu=f"IFU{_n()}",
        ville=ville or ouaga(), statut=Vendeur.Statut.ACTIF, **kw)
    MembreVendeur.objects.create(vendeur=v, utilisateur=gerant, role=MembreVendeur.Role.GERANT)
    Entrepot.objects.create(vendeur=v, nom="Principal", ville=ville or ouaga(), par_defaut=True)
    ModeLivraison.objects.create(vendeur=v, type="standard", tarif_fixe=frais, delai_jours=delai_livraison)
    CompteReversement.objects.create(vendeur=v, type="mobile_money", operateur_mobile="orange", numero="+22670000000",
                                     titulaire=nom, statut="actif", confirme_par_code=True)
    v.gerant = gerant
    return v


def catalogue_switch():
    t, _ = TypeProduit.objects.get_or_create(nom="Switch")
    Caracteristique.objects.get_or_create(type_produit=t, code="ports", defaults={
        "nom": "Nombre de ports", "format": "nombre", "filtrable": True, "sur_carte": True})
    Caracteristique.objects.get_or_create(type_produit=t, code="poe", defaults={
        "nom": "PoE", "format": "booleen", "filtrable": True, "sur_carte": True})
    famille, _ = Categorie.objects.get_or_create(nom="Réseau", defaults={"slug": "reseau"})
    cat, _ = Categorie.objects.get_or_create(nom="Switches", defaults={"parent": famille, "type_produit": t, "slug": "switches"})
    marque, _ = Marque.objects.get_or_create(nom="Ubiquiti")
    return cat, marque


def produit(titre="Ubiquiti UniFi Switch Pro 24", ref="USW-PRO-24", ean=None, categorie=None, marque=None):
    if categorie is None or marque is None:
        categorie, marque = catalogue_switch()
    p = Produit.objects.create(titre=titre, reference_fabricant=ref, categorie=categorie, marque=marque, statut="publiee")
    if ean:
        CodeEAN.objects.create(produit=p, code=ean)
        p.reindexer()
    return p


def offre(v, p, prix_ht, stock=10, taux_tva=18, paliers=None, **kw):
    o = Offre.objects.create(vendeur=v, produit=p, prix_ht=prix_ht, taux_tva=taux_tva, statut="active", **kw)
    s = Stock.objects.create(offre=o, entrepot=v.entrepots.first())
    if stock:
        offres_services.mouvement_manuel(s, MouvementStock.Type.ENTREE, stock, v.gerant, "test")
    for q, prix in (paliers or {}).items():
        PrixDegressif.objects.create(offre=o, quantite_min=q, prix_ht=prix)
    offres_services.enregistrer_prix(o)
    offres_services.maj_statut_disponibilite(o)
    o.refresh_from_db()
    return o


def adresse(user, ville=None):
    return Adresse.objects.create(utilisateur=user, destinataire=user.nom_complet, telephone=user.telephone,
                                  ville=ville or ouaga(), repere="Derrière la pharmacie, portail bleu", par_defaut=True)


def avancer(**kw):
    return timezone.now() + timedelta(**kw)
