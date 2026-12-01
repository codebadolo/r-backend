from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.commandes.serializers import CommandeSerializer
from apps.comptes.models import Adresse
from apps.core.permissions import RoleOperateur
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from . import services
from .models import DemandeDevis, Devis, LigneDemande, PieceJointeDemande


class DemandeDevisViewSet(viewsets.ModelViewSet):
    """DEM : demandes de l'acheteur (modifiables tant qu'elles sont en brouillon)."""

    serializer_class = s.DemandeDevisSerializer
    filterset_fields = ["statut"]
    search_fields = ["numero", "nom"]

    def get_queryset(self):
        return DemandeDevis.objects.filter(acheteur=self.request.user).prefetch_related("lignes", "devis__lignes")

    def perform_create(self, serializer):
        serializer.save(acheteur=self.request.user)

    def _brouillon(self, demande):
        if demande.statut != DemandeDevis.Statut.BROUILLON:
            raise ValidationError({"detail": "Demande déjà envoyée."})

    def perform_update(self, serializer):
        self._brouillon(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._brouillon(instance)
        instance.delete()

    @action(detail=True, methods=["post"], parser_classes=[JSONParser, MultiPartParser, FormParser])
    def lignes(self, request, pk=None):
        demande = self.get_object()
        self._brouillon(demande)
        ser = s.LigneDemandeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save(demande=demande)
        return Response(ser.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def pieces(self, request, pk=None):
        """DEM-03 : pièces jointes de la demande (5 fichiers au plus, 10 Mo chacun)."""
        demande = self.get_object()
        self._brouillon(demande)
        fichiers = request.FILES.getlist("fichiers")
        if not fichiers:
            raise ValidationError({"fichiers": "Aucun fichier reçu."})
        if demande.pieces.count() + len(fichiers) > 5:
            raise ValidationError({"fichiers": "5 pièces jointes au maximum par demande."})
        for fichier in fichiers:
            if fichier.size > 10 * 1024 * 1024:
                raise ValidationError({"fichiers": f"« {fichier.name} » dépasse 10 Mo."})
        for fichier in fichiers:
            PieceJointeDemande.objects.create(demande=demande, fichier=fichier, nom=fichier.name[:255])
        return Response(self.get_serializer(demande).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], url_path=r"lignes/(?P<ligne_id>\d+)")
    def supprimer_ligne(self, request, pk=None, ligne_id=None):
        demande = self.get_object()
        self._brouillon(demande)
        get_object_or_404(demande.lignes, pk=ligne_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="depuis-panier")
    @transaction.atomic
    def depuis_panier(self, request):
        """PAN-09 : « Transformer en demande de devis » (toutes les lignes ou celles cochées)."""
        from apps.paniers.services import obtenir

        panier = obtenir(request)
        demande = DemandeDevis.objects.create(acheteur=request.user, nom=request.data.get("nom", ""), ville=panier.ville)
        ids = request.data.get("lignes")
        for l in panier.lignes.filter(**({"pk__in": ids} if ids else {})).select_related("offre"):
            LigneDemande.objects.create(demande=demande, produit=l.offre.produit, offre=l.offre, quantite=l.quantite)
        return Response(self.get_serializer(demande).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def envoyer(self, request, pk=None):
        return Response(self.get_serializer(services.envoyer(self.get_object())).data)

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        """DEM-11 : annulation d'une demande non encore traitée."""
        d = self.get_object()
        if d.devis.filter(statut__in=[Devis.Statut.ENVOYE, Devis.Statut.ACCEPTE]).exists():
            raise ValidationError({"detail": "Des devis ont déjà été émis : refusez-les plutôt."})
        d.statut = DemandeDevis.Statut.ANNULEE
        d.save(update_fields=["statut"])
        d.devis.filter(statut=Devis.Statut.A_REPONDRE).update(statut=Devis.Statut.REFUSE, motif_refus="Demande annulée")
        return Response(self.get_serializer(d).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def redemander(self, request, pk=None):
        """DEM-14 : crée une nouvelle demande identique."""
        d = self.get_object()
        lignes = list(d.lignes.all())
        d.pk, d.numero, d.statut, d.envoyee_le = None, "", DemandeDevis.Statut.BROUILLON, None
        d.save()
        for l in lignes:
            l.pk, l.demande, l.transmise_a, l.transmise_rohstore = None, d, None, False
            l.save()
        return Response(self.get_serializer(d).data, status=status.HTTP_201_CREATED)

    def _devis(self, request, pk):
        return get_object_or_404(Devis, pk=request.data.get("devis"), demande=self.get_object())

    @action(detail=True, methods=["post"], url_path="accepter-devis")
    def accepter_devis(self, request, pk=None):
        devis = self._devis(request, pk)
        adresse = get_object_or_404(Adresse, pk=request.data.get("adresse_livraison"), utilisateur=request.user)
        cde = services.accepter(devis, request.user, request.data.get("lignes"), adresse,
                                request.data.get("moyen_paiement", "mobile_money"), bool(request.data.get("accepte_cgv")),
                                reference_client=request.data.get("reference_client", ""))
        return Response(CommandeSerializer(cde, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="refuser-devis")
    def refuser_devis(self, request, pk=None):
        services.refuser(self._devis(request, pk), request.data.get("motif", ""))
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"], url_path="modifier-devis")
    def modifier_devis(self, request, pk=None):
        services.demander_modification(self._devis(request, pk), request.data.get("message", ""), request.data.get("prix_cibles"))
        return Response(self.get_serializer(self.get_object()).data)


class _RedactionDevisMixin:
    """Rédaction commune vendeur / équipe commerciale (VDV-03..05, ADM-DEV-03)."""

    serializer_class = s.DevisSerializer
    http_method_names = ["get", "patch", "post"]

    def perform_update(self, serializer):
        if serializer.instance.statut not in (Devis.Statut.A_REPONDRE, Devis.Statut.MODIFICATION_DEMANDEE):
            raise ValidationError({"detail": "Un devis envoyé ne peut plus être modifié : créez une nouvelle version."})
        serializer.save()

    @action(detail=True, methods=["post"], url_path="lignes")
    def maj_lignes(self, request, pk=None):
        devis = self.get_object()
        if devis.statut not in (Devis.Statut.A_REPONDRE, Devis.Statut.MODIFICATION_DEMANDEE):
            raise ValidationError({"detail": "Devis non modifiable."})
        for entree in request.data.get("lignes", []):
            if entree.get("id"):
                ligne = get_object_or_404(devis.lignes, pk=entree["id"])
                ser = s.LigneDevisSerializer(ligne, data=entree, partial=True)
            else:
                ser = s.LigneDevisSerializer(data={**entree, "est_service": True})
            ser.is_valid(raise_exception=True)
            offre = ser.validated_data.get("offre")
            if offre and devis.vendeur and offre.vendeur_id != devis.vendeur_id:
                raise ValidationError({"offre": "Proposez une de vos propres offres."})
            ser.save(devis=devis)
        return Response(self.get_serializer(devis).data)

    @action(detail=True, methods=["post"])
    def envoyer(self, request, pk=None):
        return Response(self.get_serializer(services.emettre(self.get_object(), request.user)).data)


class DevisVendeurViewSet(EspaceVendeurMixin, _RedactionDevisMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                          mixins.UpdateModelMixin, viewsets.GenericViewSet):
    rubrique = "commandes"
    filterset_fields = ["statut"]

    def get_queryset(self):
        return Devis.objects.filter(vendeur=self.vendeur).select_related("demande").prefetch_related("lignes")


class DevisEquipeViewSet(_RedactionDevisMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                         viewsets.GenericViewSet):
    """ADM-DEV-01..03 : file des demandes confiées à l'équipe commerciale."""

    permission_classes = [RoleOperateur("commercial", lecture=("service_client",))]
    filterset_fields = ["statut", "vendeur"]

    def get_queryset(self):
        return Devis.objects.select_related("demande", "vendeur").prefetch_related("lignes")

    def get_object(self):
        obj = super().get_object()
        if obj.vendeur_id and self.request.method not in ("GET", "HEAD"):
            raise PermissionDenied("Ce devis est rédigé par le vendeur.")
        return obj
