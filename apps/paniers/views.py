from django.shortcuts import get_object_or_404
from rest_framework import status
from django.db import transaction
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogue.models import Produit
from apps.comptes.models import Adresse, Entreprise
from apps.commandes.creation import creer_commande
from apps.commandes.serializers import CommandeSerializer
from apps.core.exceptions import RegleMetier
from apps.core.models import Ville
from apps.offres.models import Offre
from apps.offres.services import meilleure_offre

from . import services
from .models import Panier


def _entreprise(request):
    eid = request.data.get("entreprise") or request.query_params.get("entreprise")
    if not eid:
        return None
    return get_object_or_404(Entreprise, pk=eid, membres__utilisateur=request.user, membres__actif=True,
                             membres__role__in=["admin", "acheteur", "approbateur"])


class PanierView(APIView):
    """GET : contenu ; PATCH : ville de livraison (NAV-01) ; DELETE : vider."""

    permission_classes = [AllowAny]

    def get(self, request):
        panier = services.obtenir(request)
        ent = _entreprise(request) if request.user.is_authenticated else None
        return Response(services.contenu(panier, request.user if request.user.is_authenticated else None, ent))

    def patch(self, request):
        panier = services.obtenir(request)
        if "ville" in request.data:
            panier.ville = Ville.objects.filter(pk=request.data["ville"], active=True).first()
            panier.save(update_fields=["ville"])
        return self.get(request)

    def delete(self, request):
        panier = services.obtenir(request, creer=False)
        if panier:
            panier.lignes.all().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LignesPanierView(APIView):
    """POST {offre, quantite} ou {produit, quantite} (ajout rapide de la meilleure offre — LIS-11)."""

    permission_classes = [AllowAny]

    def post(self, request):
        panier = services.obtenir(request)
        quantite = int(request.data.get("quantite", 1))
        if request.data.get("offre"):
            offre = get_object_or_404(Offre, pk=request.data["offre"])
        else:
            produit = get_object_or_404(Produit, pk=request.data.get("produit"), statut="publiee")
            best = meilleure_offre(produit, panier.ville)
            if not best:
                raise ValidationError({"detail": "Aucune offre disponible pour ce produit."})
            offre = best["offre"]
        services.ajouter(panier, offre, quantite)
        return Response(services.contenu(panier, request.user if request.user.is_authenticated else None),
                        status=status.HTTP_201_CREATED)

    def put(self, request):
        """
        Remplace tout le panier par {lignes: [{offre, quantite}]} : la boutique garde son panier sur l'appareil
        et le transmet d'un bloc au moment de commander. Tout ou rien : une ligne refusée annule l'envoi.
        """
        lignes = request.data.get("lignes")
        if not isinstance(lignes, list) or not lignes:
            raise ValidationError({"lignes": "Le panier est vide."})
        panier = services.obtenir(request)
        erreurs = []
        with transaction.atomic():
            panier.lignes.all().delete()
            for entree in lignes:
                offre = Offre.objects.select_related("produit").filter(pk=entree.get("offre")).first()
                if offre is None:
                    erreurs.append("Un article de votre panier n'existe plus.")
                    continue
                try:
                    services.ajouter(panier, offre, int(entree.get("quantite", 1)))
                except RegleMetier as e:
                    erreurs.append(f"« {offre.produit.titre} » : {e}")
            if erreurs:
                transaction.set_rollback(True)
        if erreurs:
            raise ValidationError({"lignes": erreurs})
        return Response(services.contenu(panier, request.user if request.user.is_authenticated else None))


class LignePanierView(APIView):
    permission_classes = [AllowAny]

    def _ligne(self, request, pk):
        panier = services.obtenir(request)
        return panier, get_object_or_404(panier.lignes, pk=pk)

    def patch(self, request, pk):
        panier, ligne = self._ligne(request, pk)
        if "quantite" in request.data:
            q = int(request.data["quantite"])
            services.verifier_quantite(ligne.offre, q)
            ligne.quantite = q
        if "selectionnee" in request.data:
            ligne.selectionnee = bool(request.data["selectionnee"])
        if "offre" in request.data:  # PAN-04 : changement d'offre
            nouvelle = get_object_or_404(Offre.objects.achetables(), pk=request.data["offre"], produit=ligne.offre.produit)
            services.verifier_quantite(nouvelle, ligne.quantite)
            ligne.offre, ligne.prix_ttc_vu = nouvelle, nouvelle.prix_ttc
        ligne.save()
        return Response(services.contenu(panier, request.user if request.user.is_authenticated else None))

    def delete(self, request, pk):
        panier, ligne = self._ligne(request, pk)
        ligne.delete()
        return Response(services.contenu(panier, request.user if request.user.is_authenticated else None))


class FusionPanierView(APIView):
    """PAN-08 : après connexion, fusionne le panier du visiteur (jeton) dans celui du compte."""

    def post(self, request):
        visiteur = Panier.objects.filter(cle=request.data.get("cle"), utilisateur__isnull=True).first()
        compte = services.obtenir(request)
        if visiteur:
            services.fusionner(visiteur, compte)
        return Response(services.contenu(compte, request.user))


class PreparerCommandeView(APIView):
    """
    CDE-07 : pour une adresse du carnet {adresse_livraison}, lignes du panier groupées par vendeur avec les
    modes de livraison possibles (coût, dates) et les totaux — mêmes calculs que la création de la commande.
    """

    def post(self, request):
        from apps.commandes.creation import calculer_lignes, controler
        from apps.livraisons.services import options_livraison

        panier = services.obtenir(request)
        adresse = get_object_or_404(Adresse, pk=request.data.get("adresse_livraison"), utilisateur=request.user)
        lignes = [(l.offre, l.quantite) for l in panier.lignes.filter(selectionnee=True)
                  .select_related("offre__vendeur", "offre__produit")]
        groupes = calculer_lignes(lignes, request.user, _entreprise(request)) if lignes else {}
        bloquant = None
        try:
            controler(lignes, groupes)
        except RegleMetier as e:
            bloquant = str(e)
        resultat, totaux = [], {"ht": 0, "tva": 0, "articles_ttc": 0}
        for vendeur, ls in groupes.items():
            articles_ttc = sum(l["total_ttc"] for l in ls)
            poids = sum(float(l["offre"].poids_kg or l["offre"].produit.poids_kg or 0) * l["quantite"] for l in ls)
            delai = max(l["offre"].delai_expedition_jours for l in ls)
            options = options_livraison(vendeur, adresse.ville, articles_ttc, poids, adresse.quartier, delai)
            minimum = vendeur.minimum_commande or 0
            resultat.append({
                "vendeur": {"id": vendeur.id, "slug": vendeur.slug, "nom": vendeur.nom_commercial},
                "lignes": [{"offre": l["offre"].id, "produit": l["offre"].produit_id, "titre": l["offre"].produit.titre,
                            "quantite": l["quantite"], "prix_unitaire_ht": l["prix_unitaire_ht"],
                            "total_ht": l["total_ht"], "total_tva": l["total_tva"], "total_ttc": l["total_ttc"],
                            "promotion": l["promotion"].nom if l["promotion"] else None} for l in ls],
                "articles_ttc": articles_ttc,
                "options_livraison": options,
                "minimum_commande": minimum,
                "reste_pour_minimum": max(0, minimum - articles_ttc),
            })
            totaux["ht"] += sum(l["total_ht"] for l in ls)
            totaux["tva"] += sum(l["total_tva"] for l in ls)
            totaux["articles_ttc"] += articles_ttc
        return Response({"groupes": resultat, "totaux": totaux, "bloquant": bloquant,
                         "commandable": bool(resultat) and bloquant is None
                         and all(g["options_livraison"] and not g["reste_pour_minimum"] for g in resultat)})


class CommanderView(APIView):
    """
    Tunnel de commande (CDE) : {adresse_livraison, adresse_facturation?, modes: {vendeur_id: mode_id},
    moyen_paiement, reference_client?, accepte_cgv, code_promo?, entreprise?}.
    """

    def post(self, request):
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        panier = services.obtenir(request)
        d = request.data
        adresse = get_object_or_404(Adresse, pk=d.get("adresse_livraison"), utilisateur=request.user)
        facturation = get_object_or_404(Adresse, pk=d["adresse_facturation"], utilisateur=request.user) \
            if d.get("adresse_facturation") else None
        lignes = [(l.offre, l.quantite) for l in panier.lignes.filter(selectionnee=True).select_related("offre__vendeur", "offre__produit")]
        cde = creer_commande(
            request.user, lignes, adresse, d.get("moyen_paiement"), facturation, d.get("modes"),
            d.get("reference_client", ""), bool(d.get("accepte_cgv")), d.get("code_promo", ""), _entreprise(request),
        )
        panier.lignes.filter(selectionnee=True).delete()
        return Response(CommandeSerializer(cde, context={"request": request}).data, status=status.HTTP_201_CREATED)
