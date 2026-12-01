import json
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.commandes.models import Commande, LigneCommande, SousCommande
from apps.core.numerotation import prochain
from apps.core.permissions import RoleOperateur
from apps.notifications.services import notifier
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from . import services
from .models import MessageReclamation, PieceReclamation, Proposition, Reclamation, Ticket


class ReclamationAcheteurViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                                 viewsets.GenericViewSet):
    """RET-01..07."""

    serializer_class = s.ReclamationSerializer
    filterset_fields = ["statut"]

    def get_queryset(self):
        return Reclamation.objects.filter(acheteur=self.request.user).prefetch_related("lignes__ligne_commande", "propositions")

    def create(self, request, *args, **kwargs):
        sc = get_object_or_404(SousCommande, pk=request.data.get("sous_commande"), commande__acheteur=request.user)
        brutes = request.data.get("lignes", [])
        if isinstance(brutes, str):  # envoi multipart (photos jointes) : lignes transmises en JSON
            try:
                brutes = json.loads(brutes)
            except ValueError:
                raise ValidationError({"lignes": "Format des lignes invalide."})
        lignes = [(get_object_or_404(LigneCommande, pk=l["ligne"], sous_commande=sc), int(l["quantite"]))
                  for l in brutes]
        if not lignes:
            raise ValidationError({"lignes": "Choisissez au moins un article."})
        r = services.ouvrir(sc, request.user, request.data.get("motif"), request.data.get("description", ""),
                            request.data.get("solution_souhaitee", "remboursement"), lignes)
        for f in request.FILES.getlist("pieces")[:6]:
            PieceReclamation.objects.create(reclamation=r, auteur=request.user, fichier=f)
        return Response(self.get_serializer(r).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="repondre-proposition")
    def repondre_proposition(self, request, pk=None):
        r = self.get_object()
        p = get_object_or_404(r.propositions, pk=request.data.get("proposition"), statut="en_attente")
        if request.data.get("accepter"):
            p.statut = "acceptee"
            p.save()
            if p.type == Proposition.Type.RETOUR:
                r.statut = Reclamation.Statut.RETOUR_EN_COURS
                r.save()
            else:
                services.appliquer(r, p.type, p.montant, request.user, "Proposition du vendeur acceptée")
        else:
            if not request.data.get("motif"):
                raise ValidationError({"motif": "Motif obligatoire."})
            p.statut, p.motif_refus_acheteur = "refusee", request.data["motif"]
            p.save()
            r.statut = Reclamation.Statut.ATTENTE_VENDEUR
            r.save()
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"])
    def mediation(self, request, pk=None):
        r = self.get_object()
        services.demander_mediation(r, request.user)
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"])
    def message(self, request, pk=None):
        r = self.get_object()
        MessageReclamation.objects.create(reclamation=r, auteur=request.user, role="acheteur", texte=request.data.get("texte", ""))
        return Response(self.get_serializer(r).data)


class ReclamationVendeurViewSet(EspaceVendeurMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """VLT-01..05."""

    serializer_class = s.ReclamationSerializer
    rubrique = "commandes"
    filterset_fields = ["statut"]

    def get_queryset(self):
        return Reclamation.objects.filter(sous_commande__vendeur=self.vendeur)

    @action(detail=True, methods=["post"])
    def proposer(self, request, pk=None):
        r = self.get_object()
        if r.statut not in (Reclamation.Statut.ATTENTE_VENDEUR, Reclamation.Statut.OUVERTE):
            raise ValidationError({"detail": "Aucune réponse attendue de votre part."})
        if request.data.get("type") not in Proposition.Type.values or not request.data.get("message"):
            raise ValidationError({"detail": "Type de proposition et message obligatoires."})
        Proposition.objects.create(reclamation=r, type=request.data["type"], montant=int(request.data.get("montant", 0)),
                                   message=request.data["message"])
        r.statut = Reclamation.Statut.PROPOSITION
        r.save()
        for f in request.FILES.getlist("pieces")[:6]:
            PieceReclamation.objects.create(reclamation=r, auteur=request.user, fichier=f)
        notifier("reclamation.proposition", [r.acheteur], {"numero": r.numero})
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"], url_path="confirmer-retour")
    def confirmer_retour(self, request, pk=None):
        """VLT-03 : réception du produit retourné et état ; déclenche le remboursement ou la médiation."""
        r = self.get_object()
        if r.statut != Reclamation.Statut.RETOUR_EN_COURS:
            raise ValidationError({"detail": "Aucun retour en cours."})
        etat = request.data.get("etat")
        if etat == "conforme":
            services.appliquer(r, "remboursement_total", 0, request.user, "Retour reçu conforme")
        else:
            MessageReclamation.objects.create(reclamation=r, auteur=request.user, role="vendeur",
                                              texte=f"Retour reçu : {etat}. {request.data.get('commentaire', '')}")
            r.statut = Reclamation.Statut.MEDIATION
            r.save()
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"])
    def message(self, request, pk=None):
        r = self.get_object()
        MessageReclamation.objects.create(reclamation=r, auteur=request.user, role="vendeur", texte=request.data.get("texte", ""))
        return Response(self.get_serializer(r).data)


class ReclamationAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """ADM-SAV-05/06 : médiation et décision."""

    queryset = Reclamation.objects.select_related("sous_commande__vendeur", "acheteur")
    serializer_class = s.ReclamationSerializer
    permission_classes = [RoleOperateur("service_client", lecture=("comptable", "gestionnaire_vendeurs"))]
    filterset_fields = ["statut", "motif", "sous_commande__vendeur"]
    search_fields = ["numero", "sous_commande__numero"]

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "personnel": True}

    @action(detail=True, methods=["post"])
    def decider(self, request, pk=None):
        r = self.get_object()
        if r.statut not in Reclamation.STATUTS_OUVERTS:
            raise ValidationError({"detail": "Réclamation déjà close (seul l'opérateur peut la rouvrir)."})
        if not request.data.get("motif"):
            raise ValidationError({"motif": "Motif rédigé obligatoire."})
        services.appliquer(r, request.data.get("decision"), request.data.get("montant", 0), request.user,
                           request.data["motif"], request.data.get("frais_a_charge", "vendeur"), par_operateur=True)
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"])
    def message(self, request, pk=None):
        r = self.get_object()
        MessageReclamation.objects.create(reclamation=r, auteur=request.user, role="rohstore", texte=request.data.get("texte", ""),
                                          interne=bool(request.data.get("interne")))
        return Response(self.get_serializer(r).data)


class ContactView(APIView):
    """AID-02 : formulaire de contact → ticket avec numéro de demande."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "contact"

    def post(self, request):
        # « commande » est un NUMÉRO saisi par le client (RS…), pas l'identifiant attendu par le serializer
        donnees = {k: v for k, v in request.data.items() if k != "commande"}
        ser = s.TicketSerializer(data=donnees)
        ser.is_valid(raise_exception=True)
        commande = None
        if request.data.get("commande") and request.user.is_authenticated:
            commande = Commande.objects.filter(numero=str(request.data["commande"]).strip(), acheteur=request.user).first()
        t = ser.save(numero=f"TK{timezone.localdate():%y%m}-{prochain('ticket'):05d}",
                     demandeur=request.user if request.user.is_authenticated else None, commande=commande)
        return Response({"numero": t.numero, "detail": "Votre demande a bien été reçue."}, status=status.HTTP_201_CREATED)


class TicketAdminViewSet(viewsets.ModelViewSet):
    """ADM-SAV-01..03."""

    queryset = Ticket.objects.select_related("demandeur", "agent", "commande")
    serializer_class = s.TicketSerializer
    permission_classes = [RoleOperateur("service_client")]
    filterset_fields = ["statut", "priorite", "agent", "canal"]
    search_fields = ["numero", "contact", "nom", "message"]
    http_method_names = ["get", "post", "patch"]

    def perform_create(self, serializer):
        serializer.save(numero=f"TK{timezone.localdate():%y%m}-{prochain('ticket'):05d}")

    def perform_update(self, serializer):
        d = self.request.data
        extra = {k: d[k] for k in ("statut", "agent_id", "priorite") if k in d}
        serializer.save(**extra)
