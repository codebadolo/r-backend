"""Données personnelles : demandes du client (CPT-13) et file de traitement du back-office (ADM-USR-07)."""
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur, a_role

from . import donnees_personnelles as dp
from .models import DemandeDonnees, Utilisateur


class DemandeDonneesSerializer(serializers.ModelSerializer):
    type_libelle = serializers.CharField(source="get_type_display", read_only=True)
    statut_libelle = serializers.CharField(source="get_statut_display", read_only=True)

    class Meta:
        model = DemandeDonnees
        fields = ["id", "numero", "type", "type_libelle", "message", "statut", "statut_libelle", "echeance", "reponse",
                  "cree_le", "traitee_le"]
        read_only_fields = fields


class DemandeDonneesAdminSerializer(DemandeDonneesSerializer):
    utilisateur_nom = serializers.SerializerMethodField()
    agent_nom = serializers.SerializerMethodField()
    en_retard = serializers.SerializerMethodField()
    anonymise = serializers.SerializerMethodField()

    class Meta(DemandeDonneesSerializer.Meta):
        fields = DemandeDonneesSerializer.Meta.fields + ["utilisateur", "utilisateur_nom", "contact", "canal", "agent",
                                                         "agent_nom", "en_retard", "anonymise"]
        read_only_fields = ["numero", "statut", "echeance", "reponse", "traitee_le", "agent"]

    def get_utilisateur_nom(self, d):
        return str(d.utilisateur) if d.utilisateur else ""

    def get_agent_nom(self, d):
        return f"{d.agent.prenom} {d.agent.nom}".strip() if d.agent else ""

    def get_en_retard(self, d):
        return d.statut in DemandeDonnees.STATUTS_OUVERTS and d.echeance < timezone.localdate()

    def get_anonymise(self, d):
        return bool(d.utilisateur and d.utilisateur.anonymise_le)


class MesDemandesDonneesViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """CPT-13 : la personne connectée dépose et suit ses demandes (accès, rectification, suppression, opposition)."""

    serializer_class = DemandeDonneesSerializer
    pagination_class = None

    def get_queryset(self):
        return DemandeDonnees.objects.filter(utilisateur=self.request.user).order_by("-cree_le")

    def create(self, request, *args, **kwargs):
        d = dp.creer_demande(request.data.get("type", ""), utilisateur=request.user,
                             message=str(request.data.get("message", ""))[:5000])
        return Response(self.get_serializer(d).data, status=201)


def _fichier_json(donnees, nom):
    r = HttpResponse(JSONRenderer().render(donnees, renderer_context={"indent": 2}), content_type="application/json; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="{nom}"'
    return r


class DemandeDonneesAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """ADM-USR-07 : file des demandes avec échéance légale. Export et anonymisation réservés à l'administrateur."""

    queryset = DemandeDonnees.objects.select_related("utilisateur", "agent")
    serializer_class = DemandeDonneesAdminSerializer
    permission_classes = [RoleOperateur("service_client")]
    filterset_fields = ["statut", "type", "canal"]
    search_fields = ["numero", "contact", "utilisateur__email", "utilisateur__telephone", "utilisateur__nom"]
    ordering_fields = ["echeance", "cree_le"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("ouvertes") == "true":
            qs = qs.filter(statut__in=DemandeDonnees.STATUTS_OUVERTS)
        return qs

    def list(self, request, *args, **kwargs):
        r = super().list(request, *args, **kwargs)
        ouvertes = DemandeDonnees.objects.filter(statut__in=DemandeDonnees.STATUTS_OUVERTS)
        r.data["compteurs"] = {"ouvertes": ouvertes.count(),
                               "en_retard": ouvertes.filter(echeance__lt=timezone.localdate()).count()}
        return r

    def create(self, request, *args, **kwargs):
        """Demande reçue hors de l'espace client (e-mail, téléphone, courrier, guichet)."""
        u = Utilisateur.objects.filter(pk=request.data.get("utilisateur")).first() if request.data.get("utilisateur") else None
        d = dp.creer_demande(request.data.get("type", ""), utilisateur=u, contact=str(request.data.get("contact", "")).strip(),
                             message=str(request.data.get("message", "")), canal=request.data.get("canal", "email"),
                             auteur=request.user)
        return Response(self.get_serializer(d).data, status=201)

    def _admin_seul(self, request):
        if not a_role(request.user):
            raise PermissionDenied("Action réservée à l'administrateur.")

    @action(detail=True, methods=["post"], url_path="prendre-en-charge")
    def prendre_en_charge(self, request, pk=None):
        d = self.get_object()
        if d.statut in DemandeDonnees.STATUTS_OUVERTS:
            d.statut, d.agent = DemandeDonnees.Statut.EN_COURS, request.user
            d.save(update_fields=["statut", "agent", "modifie_le"])
        return Response(self.get_serializer(d).data)

    @action(detail=True, methods=["get"])
    def obstacles(self, request, pk=None):
        d = self.get_object()
        return Response({"obstacles": dp.obstacles_anonymisation(d.utilisateur) if d.utilisateur else
                         ["Aucun compte rattaché à cette demande."]})

    @action(detail=True, methods=["get"])
    def export(self, request, pk=None):
        """Copie des données de la personne, à lui transmettre (exports journalisés, annexe audit du CDC)."""
        self._admin_seul(request)
        d = self.get_object()
        if not d.utilisateur:
            raise PermissionDenied("Aucun compte rattaché : rattacher la demande à un compte d'abord.")
        journaliser("donnees.export", d.utilisateur, auteur=request.user, demande=d.numero)
        return _fichier_json(dp.exporter(d.utilisateur), f"donnees-{d.numero}.json")

    @action(detail=True, methods=["post"])
    def anonymiser(self, request, pk=None):
        self._admin_seul(request)
        d = self.get_object()
        if d.type != DemandeDonnees.Type.SUPPRESSION or not d.utilisateur:
            raise PermissionDenied("Réservé aux demandes de suppression rattachées à un compte.")
        dp.anonymiser(d.utilisateur, auteur=request.user, motif=f"Demande {d.numero}")
        d.refresh_from_db()
        return Response(self.get_serializer(d).data)

    @action(detail=True, methods=["post"])
    def cloturer(self, request, pk=None):
        d = self.get_object()
        dp.cloturer(d, request.data.get("statut", ""), str(request.data.get("reponse", "")), request.user)
        return Response(self.get_serializer(d).data)
