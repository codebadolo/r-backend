from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import Quartier, Ville
from apps.core.permissions import LecturePubliqueEcriture, RoleOperateur
from apps.offres.models import Offre
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from .models import Livreur, ModeLivraison, PointRelais, Transporteur
from .services import options_livraison


class CalculateurLivraisonView(APIView):
    """FIC-08 : modes, coût TTC et dates estimées pour une offre vers une ville (et un quartier)."""

    permission_classes = [AllowAny]

    def get(self, request):
        offre = get_object_or_404(Offre.objects.achetables().select_related("vendeur"), pk=request.query_params.get("offre"))
        ville = get_object_or_404(Ville, pk=request.query_params.get("ville"), active=True)
        quartier = Quartier.objects.filter(pk=request.query_params.get("quartier"), ville=ville).first() \
            if request.query_params.get("quartier") else None
        quantite = max(1, int(request.query_params.get("quantite", 1)))
        montant = offre.prix_ttc * quantite
        poids = (offre.poids_kg or offre.produit.poids_kg or 0) * quantite
        return Response(options_livraison(offre.vendeur, ville, montant, poids, quartier, offre.delai_expedition_jours))


class MesModesLivraisonViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    """VLV-01/02 : zones, modes et tarifs du vendeur."""

    serializer_class = s.ModeLivraisonSerializer
    rubrique = "boutique"

    def get_queryset(self):
        return ModeLivraison.objects.filter(vendeur=self.vendeur).prefetch_related("tranches", "villes")

    def perform_create(self, serializer):
        serializer.save(vendeur=self.vendeur)


class MesLivreursViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    serializer_class = s.LivreurSerializer
    rubrique = "commandes"

    def get_queryset(self):
        return Livreur.objects.filter(vendeur=self.vendeur)

    def perform_create(self, serializer):
        serializer.save(vendeur=self.vendeur)


class ModeDefautViewSet(viewsets.ModelViewSet):
    """ADM-LOG-02 : grilles par défaut proposées aux vendeurs."""

    serializer_class = s.ModeLivraisonSerializer
    permission_classes = [RoleOperateur("logistique")]

    def get_queryset(self):
        return ModeLivraison.objects.filter(vendeur__isnull=True).prefetch_related("tranches")


class PointRelaisViewSet(viewsets.ModelViewSet):
    queryset = PointRelais.objects.select_related("ville")
    serializer_class = s.PointRelaisSerializer
    permission_classes = [LecturePubliqueEcriture("logistique")]
    filterset_fields = ["ville", "actif"]


class TransporteurViewSet(viewsets.ModelViewSet):
    queryset = Transporteur.objects.all()
    serializer_class = s.TransporteurSerializer
    permission_classes = [LecturePubliqueEcriture("logistique")]
