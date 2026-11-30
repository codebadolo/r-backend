from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogue.models import Produit
from apps.comptes.models import Adresse, Entreprise
from apps.commandes.creation import creer_commande
from apps.commandes.serializers import CommandeSerializer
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
