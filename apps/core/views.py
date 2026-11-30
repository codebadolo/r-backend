from rest_framework import mixins, viewsets
from rest_framework import serializers as drf

from . import models, parametres, serializers
from .audit import journaliser
from .permissions import AdministrateurSeul, LecturePubliqueEcriture, RoleOperateur


def referentiel_viewset(modele, serializer, roles=("admin",), filtres=(), recherche=("nom",)):
    class _ViewSet(viewsets.ModelViewSet):
        queryset = modele.objects.all()
        serializer_class = serializer
        permission_classes = [LecturePubliqueEcriture(*roles)]
        filterset_fields = list(filtres)
        search_fields = list(recherche)
        pagination_class = None

    _ViewSet.__name__ = f"{modele.__name__}ViewSet"
    return _ViewSet


def _simple(modele):
    class _S(drf.ModelSerializer):
        class Meta:
            model = modele
            fields = ["id", "nom"]
            ref_name = modele.__name__

    return _S


PaysViewSet = referentiel_viewset(models.Pays, serializers.PaysSerializer)
VilleViewSet = referentiel_viewset(models.Ville, serializers.VilleSerializer, ("admin", "logistique"), ("pays", "active"))
QuartierViewSet = referentiel_viewset(models.Quartier, serializers.QuartierSerializer, ("admin", "logistique"), ("ville",))
FormeJuridiqueViewSet = referentiel_viewset(models.FormeJuridique, _simple(models.FormeJuridique))
RegimeFiscalViewSet = referentiel_viewset(models.RegimeFiscal, _simple(models.RegimeFiscal))
DivisionFiscaleViewSet = referentiel_viewset(models.DivisionFiscale, _simple(models.DivisionFiscale))
MotifViewSet = referentiel_viewset(models.Motif, serializers.MotifSerializer, filtres=("usage", "actif"), recherche=("libelle",))
DocumentLegalViewSet = referentiel_viewset(
    models.DocumentLegal, serializers.DocumentLegalSerializer, filtres=("type",), recherche=("version",))


class ParametreViewSet(viewsets.ModelViewSet):
    """ADM-PAR : réservé à l'administrateur (lecture comptable)."""

    queryset = models.Parametre.objects.all()
    serializer_class = serializers.ParametreSerializer
    permission_classes = [RoleOperateur("admin", lecture=("comptable",))]
    filterset_fields = ["groupe"]
    lookup_field = "cle"

    def perform_create(self, serializer):
        obj = serializer.save()
        parametres.invalider(obj.cle)
        journaliser("parametre.creation", obj, request=self.request, valeur=obj.valeur)

    def perform_update(self, serializer):
        ancien = serializer.instance.valeur
        obj = serializer.save()
        parametres.invalider(obj.cle)
        journaliser("parametre.modification", obj, request=self.request, avant=ancien, apres=obj.valeur)


class JournalAuditViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = models.JournalAudit.objects.select_related("auteur")
    serializer_class = serializers.JournalAuditSerializer
    permission_classes = [AdministrateurSeul]
    filterset_fields = ["action", "objet_type", "objet_id", "auteur"]
    search_fields = ["action", "objet_type", "objet_id", "motif", "auteur__email"]
