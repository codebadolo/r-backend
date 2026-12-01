from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.catalogue.models import Produit
from apps.commandes.models import SousCommande
from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur
from apps.vendeurs.acces import EspaceVendeurMixin
from apps.vendeurs.models import Vendeur

from . import services
from .models import Conversation, Message
from .serializers import ConversationDetailSerializer, ConversationSerializer, MessageSerializer


class _ConversationMixin:
    role = None

    def get_serializer_class(self):
        return ConversationDetailSerializer if self.action == "retrieve" else ConversationSerializer

    @action(detail=True, methods=["post"])
    def messages(self, request, pk=None):
        conv = self.get_object()
        services.ecrire(conv, request.user, self.role, request.data.get("texte"))
        conv.refresh_from_db()
        return Response(ConversationDetailSerializer(conv).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def lire(self, request, pk=None):
        services.marquer_lu(self.get_object(), self.role)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def signaler(self, request, pk=None):
        """MSG : signalement d'un message reçu (propos abusifs, tentative de contournement…)."""
        conv = self.get_object()
        m = get_object_or_404(conv.messages.exclude(role=self.role), pk=request.data.get("message"))
        m.signale, m.motif_signalement = True, (request.data.get("motif") or "")[:255]
        m.save(update_fields=["signale", "motif_signalement"])
        return Response(MessageSerializer(m).data)


class ConversationAcheteurViewSet(_ConversationMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                                  mixins.CreateModelMixin, viewsets.GenericViewSet):
    """MSG-01..04 : l'acheteur écrit à un vendeur (question sur un produit ou une commande)."""

    role = Message.Role.ACHETEUR

    def get_queryset(self):
        return Conversation.objects.filter(acheteur=self.request.user).select_related("vendeur", "produit", "sous_commande")

    def create(self, request, *args, **kwargs):
        d = request.data
        vendeur = get_object_or_404(Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE),
                                    **({"pk": d["vendeur"]} if str(d.get("vendeur", "")).isdigit() else {"slug": d.get("vendeur")}))
        sc = get_object_or_404(SousCommande, pk=d["sous_commande"], commande__acheteur=request.user, vendeur=vendeur) \
            if d.get("sous_commande") else None
        produit = get_object_or_404(Produit, pk=d["produit"]) if d.get("produit") else None
        sujet = (d.get("sujet") or "").strip() or (f"Commande {sc.numero}" if sc else produit.titre[:200] if produit else "")
        if not sujet:
            raise ValidationError({"sujet": "Indiquez l'objet de votre message."})
        # Une seule conversation par acheteur, vendeur et objet (produit ou commande)
        conv = Conversation.objects.filter(acheteur=request.user, vendeur=vendeur, produit=produit, sous_commande=sc).first() \
            or Conversation.objects.create(acheteur=request.user, vendeur=vendeur, produit=produit, sous_commande=sc, sujet=sujet)
        services.ecrire(conv, request.user, self.role, d.get("texte"))
        conv.refresh_from_db()
        return Response(ConversationDetailSerializer(conv).data, status=status.HTTP_201_CREATED)


class ConversationVendeurViewSet(EspaceVendeurMixin, _ConversationMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                                 viewsets.GenericViewSet):
    """MSG vendeur : réponses aux acheteurs (rôles gérant et commandes)."""

    role = Message.Role.VENDEUR
    rubrique = "commandes"

    def get_queryset(self):
        return Conversation.objects.filter(vendeur=self.vendeur).select_related("acheteur", "produit", "sous_commande")


class MessagesSignalesAdminViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Modération des messages signalés (service client)."""

    serializer_class = MessageSerializer
    permission_classes = [RoleOperateur("service_client", "moderateur")]

    def get_queryset(self):
        return Message.objects.filter(signale=True).select_related("conversation").order_by("-date")

    def list(self, request, *args, **kwargs):
        res = []
        for m in self.get_queryset()[:200]:
            res.append({**MessageSerializer(m).data, "texte_original": m.texte, "motif_signalement": m.motif_signalement,
                        "conversation": m.conversation_id, "sujet": m.conversation.sujet,
                        "vendeur": m.conversation.vendeur.nom_commercial})
        return Response(res)

    @action(detail=True, methods=["post"])
    def moderer(self, request, pk=None):
        m = get_object_or_404(Message, pk=pk, signale=True)
        m.masque = bool(request.data.get("masquer"))
        m.signale = False
        m.save(update_fields=["masque", "signale"])
        if request.data.get("fermer_conversation"):
            Conversation.objects.filter(pk=m.conversation_id).update(fermee=True)
        journaliser("message.moderation", m, auteur=request.user, masque=m.masque)
        return Response(MessageSerializer(m).data)
