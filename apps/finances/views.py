import csv
import io

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.comptes.models import Utilisateur
from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur
from apps.vendeurs.acces import EspaceVendeurMixin
from apps.vendeurs.models import Vendeur

from . import serializers as s
from . import services
from .models import CycleReversement, DerogationCommission, Ecriture, Reversement, TauxCommission


class MesFinancesView(EspaceVendeurMixin, APIView):
    """VFI-01 : soldes et prochain reversement."""

    rubrique = "finances"

    def get(self, request):
        v = self.vendeur
        return Response({**services.soldes(v), "compte_actif": v.comptes_reversement.filter(statut="actif").exists(),
                         "changement_en_cours": v.comptes_reversement.filter(statut="en_validation").exists()})


class MesEcrituresViewSet(EspaceVendeurMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """VFI-02/03 : relevé des opérations, filtres et export."""

    serializer_class = s.EcritureSerializer
    rubrique = "finances"
    filterset_fields = ["type", "etat", "sous_commande"]

    def get_queryset(self):
        qs = Ecriture.objects.filter(vendeur=self.vendeur).select_related("sous_commande")
        p = self.request.query_params
        if p.get("du"):
            qs = qs.filter(date__date__gte=p["du"])
        if p.get("au"):
            qs = qs.filter(date__date__lte=p["au"])
        return qs

    @action(detail=False, methods=["get"])
    def export(self, request):
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerow(["date", "type", "libelle", "sous_commande", "montant", "etat"])
        for e in self.filter_queryset(self.get_queryset()):
            w.writerow([f"{timezone.localtime(e.date):%d/%m/%Y %H:%M}", e.get_type_display(), e.libelle,
                        e.sous_commande.numero if e.sous_commande else "", e.montant, e.get_etat_display()])
        r = HttpResponse(sortie.getvalue(), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = 'attachment; filename="releve.csv"'
        return r


class MesReversementsViewSet(EspaceVendeurMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """VFI-04."""

    serializer_class = s.ReversementSerializer
    rubrique = "finances"

    def get_queryset(self):
        return Reversement.objects.filter(vendeur=self.vendeur)

    @action(detail=True, methods=["get"])
    def detail_ventes(self, request, pk=None):
        r = self.get_object()
        return Response(s.EcritureSerializer(r.ecritures.exclude(type="reversement"), many=True).data)


class TauxCommissionViewSet(viewsets.ModelViewSet):
    """ADM-FIN-06 : un changement de taux ne s'applique qu'aux ventes postérieures à sa date d'effet."""

    queryset = TauxCommission.objects.select_related("categorie")
    serializer_class = s.TauxCommissionSerializer
    permission_classes = [RoleOperateur("comptable", lecture=("gestionnaire_vendeurs",))]

    def perform_create(self, serializer):
        if serializer.validated_data["date_effet"] < timezone.localdate():
            raise ValidationError({"date_effet": "La date d'effet ne peut pas être passée."})
        t = serializer.save()
        journaliser("commission.taux", t, request=self.request, taux=str(t.taux))


class DerogationViewSet(viewsets.ModelViewSet):
    queryset = DerogationCommission.objects.all()
    serializer_class = s.DerogationSerializer
    permission_classes = [RoleOperateur("comptable", "gestionnaire_vendeurs")]
    filterset_fields = ["vendeur"]

    def perform_create(self, serializer):
        d = serializer.save()
        journaliser("commission.derogation", d.vendeur, request=self.request, taux=str(d.taux))


class CompteVendeurAdminView(APIView):
    """ADM-FIN-07."""

    permission_classes = [RoleOperateur("comptable", lecture=("gestionnaire_vendeurs",))]

    def get(self, request, vendeur_id):
        v = get_object_or_404(Vendeur, pk=vendeur_id)
        ecritures = Ecriture.objects.filter(vendeur=v)[:200]
        return Response({"soldes": services.soldes(v), "ecritures": s.EcritureSerializer(ecritures, many=True).data})

    def post(self, request, vendeur_id):
        """ADM-FIN-10 : ajustement (motif, double validation par un second comptable)."""
        v = get_object_or_404(Vendeur, pk=vendeur_id)
        valideur = Utilisateur.objects.filter(pk=request.data.get("valide_par"), is_staff=True).first()
        e = services.ajustement(v, int(request.data.get("montant", 0)), request.data.get("motif", ""), request.user, valideur)
        return Response(s.EcritureSerializer(e).data)


class CycleReversementViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """ADM-FIN-08/09 : calcul, revue, validation (double au-delà du seuil), exécution unique."""

    queryset = CycleReversement.objects.prefetch_related("reversements__vendeur")
    serializer_class = s.CycleSerializer
    permission_classes = [RoleOperateur("comptable")]

    @action(detail=False, methods=["post"])
    def calculer(self, request):
        return Response(self.get_serializer(services.calculer_cycle(request.data.get("date"))).data)

    @action(detail=True, methods=["post"])
    def valider(self, request, pk=None):
        return Response(self.get_serializer(services.valider_cycle(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def executer(self, request, pk=None):
        return Response(self.get_serializer(services.executer_cycle(self.get_object(), request.user)).data)
