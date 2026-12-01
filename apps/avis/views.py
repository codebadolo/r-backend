from django.db.models import Count, F
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import SAFE_METHODS, AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur
from apps.notifications.services import notifier
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from . import services
from .models import AvisProduit, Moderation, NoteVendeur, PhotoAvis, Question, Reponse, Signalement, VoteUtile


class AvisProduitViewSet(viewsets.ModelViewSet):
    """AVI-02/04/05/07 : lecture publique des avis publiés ; écriture par l'acheteur livré."""

    serializer_class = s.AvisProduitSerializer
    filterset_fields = ["produit", "note"]
    ordering_fields = ["cree_le", "nb_utile", "note"]
    http_method_names = ["get", "post", "patch", "delete"]

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsAuthenticated()]

    def get_queryset(self):
        qs = AvisProduit.objects.select_related("auteur").prefetch_related("photos")
        if self.action in ("list", "retrieve"):
            qs = qs.filter(statut=Moderation.PUBLIE)
            if self.request.query_params.get("avec_photos"):
                qs = qs.filter(photos__isnull=False).distinct()
            return qs
        return qs.filter(auteur=self.request.user)

    def perform_create(self, serializer):
        ligne = serializer.validated_data["ligne_commande"]
        avis = serializer.save(auteur=self.request.user, produit=ligne.produit)
        for img in self.request.FILES.getlist("photos")[:5]:
            PhotoAvis.objects.create(avis=avis, image=img)

    def perform_update(self, serializer):
        # AVI-07 : modifiable pendant 30 jours, repasse en modération
        if (timezone.now() - serializer.instance.cree_le).days > 30:
            raise PermissionDenied("Un avis n'est modifiable que pendant 30 jours.")
        avis = serializer.save(statut=Moderation.EN_ATTENTE)
        services.recalculer_produit(avis.produit)

    def perform_destroy(self, instance):
        if (timezone.now() - instance.cree_le).days > 30:
            raise PermissionDenied("Un avis n'est supprimable que pendant 30 jours.")
        produit = instance.produit
        instance.delete()
        services.recalculer_produit(produit)

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def repartition(self, request):
        """AVI-04 : note moyenne et répartition par nombre d'étoiles."""
        qs = AvisProduit.objects.filter(statut=Moderation.PUBLIE, produit=request.query_params.get("produit"))
        return Response({str(r["note"]): r["n"] for r in qs.values("note").annotate(n=Count("pk"))})

    @action(detail=True, methods=["post"])
    def utile(self, request, pk=None):
        avis = AvisProduit.objects.get(pk=pk, statut=Moderation.PUBLIE)
        _, cree = VoteUtile.objects.get_or_create(avis=avis, utilisateur=request.user)
        if cree:
            AvisProduit.objects.filter(pk=avis.pk).update(nb_utile=F("nb_utile") + 1)
        return Response({"detail": "Merci !"})

    @action(detail=True, methods=["post"])
    def signaler(self, request, pk=None):
        avis = AvisProduit.objects.get(pk=pk)
        if request.data.get("motif") not in Signalement.Motif.values:
            raise ValidationError({"motif": "Motif invalide."})
        Signalement.objects.create(avis=avis, auteur=request.user, motif=request.data["motif"])
        return Response({"detail": "Signalement transmis."}, status=status.HTTP_201_CREATED)


class NoteVendeurViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = s.NoteVendeurSerializer

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsAuthenticated()]

    def get_queryset(self):
        qs = NoteVendeur.objects.filter(statut=Moderation.PUBLIE)
        v = self.request.query_params.get("vendeur")
        return qs.filter(vendeur_id=v) if v else qs

    def perform_create(self, serializer):
        sc = serializer.validated_data["sous_commande"]
        if NoteVendeur.objects.filter(sous_commande=sc).exists():
            raise ValidationError({"detail": "Vous avez déjà noté ce vendeur pour cette commande."})
        serializer.save(auteur=self.request.user, vendeur=sc.vendeur)


class QuestionViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """AVI-08/09."""

    serializer_class = s.QuestionSerializer
    filterset_fields = ["produit"]

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsAuthenticated()]

    def get_queryset(self):
        return Question.objects.filter(statut=Moderation.PUBLIE).prefetch_related("reponses")

    def perform_create(self, serializer):
        q = serializer.save(auteur=self.request.user)
        vendeurs = {o.vendeur for o in q.produit.offres.filter(statut="active").select_related("vendeur")}
        for v in vendeurs:
            notifier("message.nouveau", v.membres_actifs("gerant", "catalogue"), {"sujet": f"Question sur {q.produit.titre}"})

    @action(detail=True, methods=["post"])
    def repondre(self, request, pk=None):
        q = Question.objects.get(pk=pk, statut=Moderation.PUBLIE)
        vendeur = None
        from apps.vendeurs.models import MembreVendeur

        m = MembreVendeur.objects.filter(utilisateur=request.user, actif=True, vendeur__offres__produit=q.produit).first()
        if m:
            vendeur = m.vendeur
        elif not request.user.is_staff and not request.user.commandes.filter(sous_commandes__lignes__produit=q.produit).exists():
            raise PermissionDenied("Seuls les vendeurs du produit et les acheteurs l'ayant acheté peuvent répondre.")
        r = Reponse.objects.create(question=q, auteur=request.user, vendeur=vendeur, texte=request.data.get("texte", ""))
        return Response(s.ReponseSerializer(r).data, status=status.HTTP_201_CREATED)


class ReponseVendeurViewSet(EspaceVendeurMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """AVI-06 : le vendeur répond publiquement une fois à chaque avis ; il ne peut ni supprimer ni masquer."""

    serializer_class = s.AvisProduitSerializer
    rubrique = "commandes"

    def get_queryset(self):
        return AvisProduit.objects.filter(ligne_commande__sous_commande__vendeur=self.vendeur, statut=Moderation.PUBLIE)

    @action(detail=True, methods=["post"])
    def repondre(self, request, pk=None):
        avis = self.get_object()
        if avis.reponse_vendeur:
            raise ValidationError({"detail": "Vous avez déjà répondu à cet avis."})
        avis.reponse_vendeur, avis.reponse_statut, avis.reponse_le = request.data.get("texte", ""), Moderation.EN_ATTENTE, timezone.now()
        avis.save()
        return Response(self.get_serializer(avis).data)

    @action(detail=True, methods=["post"])
    def signaler(self, request, pk=None):
        Signalement.objects.create(avis=self.get_object(), auteur=request.user, motif=request.data.get("motif", "faux"))
        return Response({"detail": "Signalement transmis à l'opérateur."})


class ModerationAvisViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """ADM-MOD-01/02/05 : files de modération des avis, notes, réponses, questions."""

    permission_classes = [RoleOperateur("moderateur", "catalogue", "service_client")]
    serializer_class = s.AvisProduitSerializer

    def get_queryset(self):
        return AvisProduit.objects.filter(statut=Moderation.EN_ATTENTE).select_related("auteur", "produit")

    @action(detail=False, methods=["post"])
    def decider(self, request):
        """{type: avis|note|reponse_avis|question|reponse, id, decision: publier|refuser, motif}."""
        t, pk, decision, motif = (request.data.get(k) for k in ("type", "id", "decision", "motif"))
        if decision == "refuser" and not motif:
            raise ValidationError({"motif": "Motif obligatoire."})
        statut = Moderation.PUBLIE if decision == "publier" else Moderation.REFUSE
        if t == "avis":
            obj = AvisProduit.objects.get(pk=pk)
            obj.statut, obj.motif_refus = statut, motif or ""
            obj.save()
            services.recalculer_produit(obj.produit)
            notifier("avis.decision", [obj.auteur], {"decision": "publié" if decision == "publier" else f"refusé ({motif})"})
            if decision == "publier":
                notifier("avis.nouveau", obj.ligne_commande.sous_commande.vendeur.membres_actifs("gerant"), {"produit": obj.produit.titre})
        elif t == "reponse_avis":
            obj = AvisProduit.objects.get(pk=pk)
            obj.reponse_statut = statut
            obj.save()
        elif t == "note":
            obj = NoteVendeur.objects.get(pk=pk)
            obj.statut, obj.motif_refus = statut, motif or ""
            obj.save()
            services.recalculer_vendeur(obj.vendeur)
        elif t == "question":
            obj = Question.objects.get(pk=pk)
            obj.statut = statut
            obj.save()
        elif t == "reponse":
            obj = Reponse.objects.get(pk=pk)
            obj.statut = statut
            obj.save()
            if decision == "publier":
                notifier("message.nouveau", [obj.question.auteur], {"sujet": "Réponse à votre question"})
        else:
            raise ValidationError({"type": "Type inconnu."})
        journaliser(f"moderation.{t}.{decision}", obj, request=request, motif=motif or "")
        return Response({"detail": "Décision enregistrée."})

    @action(detail=False, methods=["get"], url_path="questions-en-attente")
    def questions_en_attente(self, request):
        """ADM-MOD-05 : questions et réponses publiques à modérer (une liste pour l'écran du back-office)."""
        questions = [{"type": "question", "id": q.id, "texte": q.texte, "produit": q.produit.titre, "auteur": q.auteur.prenom,
                      "cree_le": q.cree_le} for q in Question.objects.filter(statut=Moderation.EN_ATTENTE).select_related("produit", "auteur")[:200]]
        reponses = [{"type": "reponse", "id": r.id, "texte": r.texte, "produit": r.question.produit.titre,
                     "question": r.question.texte, "auteur": r.vendeur.nom_commercial if r.vendeur else r.auteur.prenom,
                     "cree_le": r.cree_le}
                    for r in Reponse.objects.filter(statut=Moderation.EN_ATTENTE).select_related("question__produit", "auteur", "vendeur")[:200]]
        return Response(sorted(questions + reponses, key=lambda x: x["cree_le"]))

    @action(detail=False, methods=["get"])
    def files(self, request):
        return Response({
            "avis": AvisProduit.objects.filter(statut=Moderation.EN_ATTENTE).count(),
            "reponses_avis": AvisProduit.objects.filter(reponse_statut=Moderation.EN_ATTENTE).count(),
            "notes_vendeurs": NoteVendeur.objects.filter(statut=Moderation.EN_ATTENTE).count(),
            "questions": Question.objects.filter(statut=Moderation.EN_ATTENTE).count(),
            "reponses": Reponse.objects.filter(statut=Moderation.EN_ATTENTE).count(),
            "signalements": Signalement.objects.filter(traite=False).count(),
        })
