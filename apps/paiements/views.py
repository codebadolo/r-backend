from django.shortcuts import get_object_or_404
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.commandes.models import Commande
from apps.comptes.models import Utilisateur
from apps.core.permissions import RoleOperateur

from . import serializers as s
from . import services
from .models import Avoir, Paiement, Remboursement
from .passerelles import passerelle


class WebhookPasserelleView(APIView):
    """ADM-FIN-02 : confirmation automatique par la passerelle (signature HMAC obligatoire)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        signature = request.headers.get("X-Signature", "")
        if not passerelle().verifier_signature(request.data, signature):
            raise PermissionDenied("Signature invalide.")
        d = request.data
        p = services.confirmer(d.get("reference"), d.get("transaction"), d.get("montant", 0),
                               d.get("statut") == "reussi", d.get("motif", ""), d)
        return Response({"statut": p.statut})


class MesPaiementsViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """PAI-06/09 : état et reçu de paiement."""

    serializer_class = s.PaiementSerializer
    lookup_field = "reference_interne"

    def get_queryset(self):
        return Paiement.objects.filter(commande__acheteur=self.request.user).select_related("commande")


class MesAvoirsViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = s.AvoirSerializer

    def get_queryset(self):
        return Avoir.objects.filter(utilisateur=self.request.user)


class PaiementAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """ADM-FIN-01/03."""

    queryset = Paiement.objects.select_related("commande")
    serializer_class = s.PaiementSerializer
    permission_classes = [RoleOperateur("comptable", lecture=("service_client",))]
    filterset_fields = ["statut", "moyen", "operateur"]
    search_fields = ["commande__numero", "reference_transaction", "reference_virement"]

    @action(detail=False, methods=["post"], url_path="hors-ligne")
    def hors_ligne(self, request):
        cde = get_object_or_404(Commande, numero=request.data.get("commande"))
        controle = Utilisateur.objects.filter(pk=request.data.get("controle_par"), is_staff=True).first()
        if not request.data.get("reference"):
            raise ValidationError({"reference": "Référence obligatoire."})
        p = services.enregistrer_hors_ligne(cde, int(request.data.get("montant", 0)), request.data["reference"],
                                            request.data.get("banque", ""), request.user, controle,
                                            request.FILES.get("justificatif"))
        return Response(self.get_serializer(p).data)


class RemboursementAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Remboursement.objects.select_related("commande")
    serializer_class = s.RemboursementSerializer
    permission_classes = [RoleOperateur("comptable", lecture=("service_client",))]
    filterset_fields = ["statut", "automatique", "moyen"]
    search_fields = ["commande__numero"]
