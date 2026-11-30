from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.comptes.backends import trouver_utilisateur
from apps.comptes.models import CodeVerification
from apps.core.audit import journaliser
from apps.core.models import DocumentLegal
from apps.core.permissions import RoleOperateur
from apps.notifications.services import envoyer_direct, notifier

from . import serializers as s
from . import services
from .acces import EspaceVendeurMixin, membre_courant
from .models import AcceptationContrat, Candidature, CompteReversement, DocumentVendeur, Entrepot, MembreVendeur, Vendeur


# --------------------------------------------------------------------------- Public (BTQ)
class BoutiqueViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.BoutiquePubliqueSerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"
    search_fields = ["nom_commercial"]
    filterset_fields = ["ville"]
    ordering_fields = ["note_moyenne", "nb_ventes", "nom_commercial"]

    def get_queryset(self):
        return Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE).select_related("ville", "forme_juridique")


# --------------------------------------------------------------------------- Candidature (VKY)
class DevenirVendeurView(APIView):
    """VKY-02 : création du compte vendeur en mode « candidature »."""

    def post(self, request):
        if MembreVendeur.objects.filter(utilisateur=request.user, role="gerant", vendeur__statut="candidature").exists():
            raise ValidationError({"detail": "Vous avez déjà une candidature en cours."})
        nom = (request.data.get("nom_commercial") or "").strip()
        if not nom:
            raise ValidationError({"nom_commercial": "Obligatoire."})
        vendeur = services.creer_candidature(request.user, nom_commercial=nom)
        return Response(s.MaBoutiqueSerializer(vendeur).data, status=status.HTTP_201_CREATED)


class MaBoutiqueView(EspaceVendeurMixin, generics.RetrieveUpdateAPIView):
    """VPR-01..05 : informations de la boutique (formulaire de candidature enregistrable à tout moment)."""

    serializer_class = s.MaBoutiqueSerializer
    rubrique = "boutique"

    def get_object(self):
        return self.vendeur


class CandidatureView(EspaceVendeurMixin, APIView):
    rubrique = "boutique"

    def get(self, request):
        vendeur = self.vendeur
        data = s.CandidatureSerializer(vendeur.candidature).data
        data["manques"] = services.manques_dossier(vendeur)
        return Response(data)

    def post(self, request):
        """Envoi du dossier (ou renvoi après compléments — VKY-07)."""
        cand = services.soumettre(self.vendeur, request.user)
        return Response(s.CandidatureSerializer(cand).data)


class ContratsView(EspaceVendeurMixin, APIView):
    """VKY-05 : lecture et acceptation horodatée des contrats."""

    rubrique = "boutique"

    def get(self, request):
        vendeur = self.vendeur
        acceptes = set(vendeur.contrats.values_list("document_id", flat=True))
        docs = []
        for t in services.CONTRATS_OBLIGATOIRES:
            doc = DocumentLegal.objects.filter(type=t, en_vigueur_le__lte=timezone.now()).order_by("-en_vigueur_le").first()
            if doc:
                docs.append({"id": doc.id, "type": doc.type, "version": doc.version, "accepte": doc.id in acceptes})
        return Response(docs)

    def post(self, request):
        doc = get_object_or_404(DocumentLegal, pk=request.data.get("document"), type__in=services.CONTRATS_OBLIGATOIRES)
        AcceptationContrat.objects.get_or_create(
            vendeur=self.vendeur, document=doc,
            defaults={"accepte_par": request.user, "ip": request.META.get("REMOTE_ADDR")})
        return Response({"detail": f"{doc} accepté."}, status=status.HTTP_201_CREATED)


class DocumentVendeurViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    serializer_class = s.DocumentVendeurSerializer
    rubrique = "boutique"
    http_method_names = ["get", "post", "delete"]

    def get_queryset(self):
        return DocumentVendeur.objects.filter(vendeur=self.vendeur)

    def perform_create(self, serializer):
        vendeur = self.vendeur
        # VKY-10 : une nouvelle pièce remplace la précédente du même type, revalidée par l'opérateur
        vendeur.documents.filter(type=serializer.validated_data["type"]).exclude(statut="refuse").update(statut="remplace")
        serializer.save(vendeur=vendeur)

    def perform_destroy(self, instance):
        if instance.statut != DocumentVendeur.Statut.EN_ATTENTE:
            raise PermissionDenied("Seul un document en attente peut être supprimé.")
        instance.delete()


class CompteReversementViewSet(EspaceVendeurMixin, mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """VFI-05 : changement confirmé par un code envoyé au gérant, puis validé par l'opérateur."""

    serializer_class = s.CompteReversementSerializer
    rubrique = "finances"

    def get_queryset(self):
        return CompteReversement.objects.filter(vendeur=self.vendeur)

    def perform_create(self, serializer):
        vendeur = self.vendeur
        vendeur.comptes_reversement.filter(statut="en_validation").update(statut="refuse")
        compte = serializer.save(vendeur=vendeur, confirme_par_code=vendeur.statut == Vendeur.Statut.CANDIDATURE)
        if vendeur.statut != Vendeur.Statut.CANDIDATURE:
            for gerant in vendeur.membres_actifs("gerant"):
                if gerant.telephone:
                    _, code = CodeVerification.generer(gerant.telephone, CodeVerification.But.ACTION_SENSIBLE, gerant)
                    envoyer_direct("sms", gerant.telephone,
                                   f"RohStore : code de confirmation du changement de compte de reversement : {code}",
                                   "reversement.changement_compte", gerant)
            journaliser("vendeur.compte_reversement.demande", vendeur, request=self.request, compte=compte.pk)

    @action(detail=True, methods=["post"])
    def confirmer(self, request, pk=None):
        compte = self.get_object()
        membre = membre_courant(request)
        if membre.role != "gerant" or not request.user.telephone:
            raise PermissionDenied("Confirmation réservée au gérant.")
        if not CodeVerification.verifier(request.user.telephone, CodeVerification.But.ACTION_SENSIBLE, request.data.get("code")):
            raise ValidationError({"code": "Code invalide ou expiré."})
        compte.confirme_par_code = True
        compte.save(update_fields=["confirme_par_code"])
        return Response(s.CompteReversementSerializer(compte).data)


class EquipeViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    """VPR-06 : invitation et rôles des collaborateurs."""

    serializer_class = s.MembreVendeurSerializer
    rubrique = "equipe"
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        return MembreVendeur.objects.filter(vendeur=self.vendeur).select_related("utilisateur")

    def perform_create(self, serializer):
        invite = trouver_utilisateur(serializer.validated_data.pop("identifiant", ""))
        if invite is None:
            raise ValidationError({"identifiant": "Aucun compte avec ce contact."})
        serializer.save(vendeur=self.vendeur, utilisateur=invite)

    def perform_update(self, serializer):
        if serializer.instance.utilisateur_id == self.request.user.id:
            raise PermissionDenied("Vous ne pouvez pas modifier votre propre rôle.")
        serializer.save()


class EntrepotViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    serializer_class = s.EntrepotSerializer
    rubrique = "catalogue"

    def get_queryset(self):
        return Entrepot.objects.filter(vendeur=self.vendeur).select_related("ville")

    def _defaut(self, entrepot):
        if entrepot.par_defaut:
            Entrepot.objects.filter(vendeur=entrepot.vendeur).exclude(pk=entrepot.pk).update(par_defaut=False)

    def perform_create(self, serializer):
        vendeur = self.vendeur
        premier = not vendeur.entrepots.exists()
        self._defaut(serializer.save(vendeur=vendeur, par_defaut=serializer.validated_data.get("par_defaut") or premier))

    def perform_update(self, serializer):
        self._defaut(serializer.save())

    def perform_destroy(self, instance):
        if instance.stocks.filter(quantite_physique__gt=0).exists():
            raise PermissionDenied("Cet entrepôt contient du stock : désactivez-le plutôt.")
        instance.delete()


# --------------------------------------------------------------------------- Back-office (ADM-VEN)
class VendeurAdminViewSet(viewsets.ModelViewSet):
    queryset = Vendeur.objects.select_related("candidature", "ville").prefetch_related("documents", "membres__utilisateur")
    serializer_class = s.VendeurAdminSerializer
    permission_classes = [RoleOperateur("gestionnaire_vendeurs", lecture=("service_client", "comptable", "catalogue"))]
    filterset_fields = ["statut", "candidature__statut", "ville", "gestionnaire"]
    search_fields = ["nom_commercial", "raison_sociale", "rccm", "ifu"]
    ordering_fields = ["cree_le", "candidature__envoyee_le", "nb_ventes"]
    http_method_names = ["get", "patch", "post"]

    def create(self, request, *args, **kwargs):
        raise PermissionDenied("Un vendeur est créé par sa candidature (« Devenir vendeur »).")

    @action(detail=True, methods=["get"])
    def doublons(self, request, pk=None):
        return Response(services.doublons(self.get_object()))

    @action(detail=True, methods=["post"])
    def examiner(self, request, pk=None):
        cand = self.get_object().candidature
        if cand.statut != Candidature.Statut.ENVOYEE:
            raise ValidationError({"detail": "Dossier non envoyé."})
        cand.statut, cand.examinateur = Candidature.Statut.EXAMEN, request.user
        cand.save()
        return Response(s.CandidatureSerializer(cand).data)

    @action(detail=True, methods=["post"])
    def decider(self, request, pk=None):
        cand = services.decider(
            self.get_object(), request.data.get("decision"), request.user, request.data.get("message", ""),
            request.data.get("points"), bool(request.data.get("definitif")))
        return Response(s.CandidatureSerializer(cand).data)

    @action(detail=True, methods=["post"], url_path="changer-statut")
    def changer_statut(self, request, pk=None):
        vendeur = self.get_object()
        services.changer_statut(vendeur, request.data.get("statut"), request.user, request.data.get("motif", ""),
                                request.data.get("fin"))
        return Response(self.get_serializer(vendeur).data)

    @action(detail=True, methods=["post"], url_path="valider-document")
    def valider_document(self, request, pk=None):
        doc = get_object_or_404(DocumentVendeur, pk=request.data.get("document"), vendeur=self.get_object())
        doc.statut = "valide" if request.data.get("accepte", True) else "refuse"
        doc.commentaire = request.data.get("commentaire", "")
        doc.save()
        return Response(s.DocumentVendeurSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="valider-compte")
    def valider_compte(self, request, pk=None):
        compte = get_object_or_404(CompteReversement, pk=request.data.get("compte"), vendeur=self.get_object())
        services.valider_compte_reversement(compte, request.user, bool(request.data.get("accepte", True)))
        return Response(s.CompteReversementSerializer(compte).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def categories(self, request, pk=None):
        """ADM-VEN-05 : catégories où le vendeur peut publier."""
        vendeur = self.get_object()
        vendeur.categories_autorisees.set(request.data.get("categories", []))
        journaliser("vendeur.categories", vendeur, request=request, categories=request.data.get("categories", []))
        return Response({"categories": list(vendeur.categories_autorisees.values_list("id", flat=True))})

    @action(detail=True, methods=["post"])
    def avertir(self, request, pk=None):
        vendeur = self.get_object()
        ser = s.AvertissementSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        av = ser.save(vendeur=vendeur, emis_par=request.user)
        notifier("vendeur.statut", vendeur.membres_actifs(), {"statut": "avertissement", "motif": av.motif})
        journaliser("vendeur.avertissement", vendeur, request=request, motif=av.motif)
        return Response(ser.data, status=status.HTTP_201_CREATED)
