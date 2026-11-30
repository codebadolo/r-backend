from django.utils import timezone
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import RoleOperateur
from apps.offres.services import prix_plus_bas_30j
from apps.vendeurs.acces import EspaceVendeurMixin

from .models import CodePromo, Promotion
from .serializers import CodePromoSerializer, PromotionSerializer


class MesPromotionsViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    """VPM-01/05/06 : promotions du vendeur, financées par lui, sur ses propres offres."""

    serializer_class = PromotionSerializer
    rubrique = "catalogue"

    def get_queryset(self):
        return Promotion.objects.filter(vendeur=self.vendeur)

    def perform_create(self, serializer):
        v = self.vendeur
        offres = serializer.validated_data.get("offres", [])
        if not offres or any(o.vendeur_id != v.pk for o in offres):
            raise ValidationError({"offres": "Choisissez une ou plusieurs de vos offres."})
        # VPM-05 : réduction trompeuse bloquée — le prix remisé doit être inférieur au prix le plus bas des 30 derniers
        # jours (empêche « hausse puis fausse remise »).
        from apps.core import montants

        d = serializer.validated_data
        for o in offres:
            remise = montants.pourcentage(o.prix_ht, d["valeur"]) if d["type_remise"] == "pourcentage" else int(d["valeur"])
            if montants.ttc(o.prix_ht - remise, o.taux_tva) >= prix_plus_bas_30j(o):
                raise ValidationError({"valeur": f"Réduction trompeuse sur « {o.produit.titre} » : le prix remisé doit être "
                                                 f"inférieur au prix le plus bas des 30 derniers jours."})
        serializer.save(vendeur=v, financeur="vendeur", produits=[], categories=[], marques=[], vendeurs_cibles=[])


class MesCodesPromoViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    serializer_class = CodePromoSerializer
    rubrique = "catalogue"

    def get_queryset(self):
        return CodePromo.objects.filter(vendeur=self.vendeur)

    def perform_create(self, serializer):
        serializer.save(vendeur=self.vendeur, financeur="vendeur")


class PromotionAdminViewSet(viewsets.ModelViewSet):
    """ADM-MKT-03/05."""

    queryset = Promotion.objects.all()
    serializer_class = PromotionSerializer
    permission_classes = [RoleOperateur("marketing")]
    filterset_fields = ["vendeur", "active", "vente_flash", "validee_operateur"]


class CodePromoAdminViewSet(viewsets.ModelViewSet):
    queryset = CodePromo.objects.all()
    serializer_class = CodePromoSerializer
    permission_classes = [RoleOperateur("marketing")]
    filterset_fields = ["vendeur", "active"]


class PromotionsEnCoursView(APIView):
    """ACC-03 : bloc promotions / ventes flash (masqué s'il n'y a rien)."""

    permission_classes = [AllowAny]

    def get(self, request):
        now = timezone.now()
        qs = Promotion.objects.filter(active=True, validee_operateur=True, debut__lte=now, fin__gte=now)
        return Response([{
            "id": p.id, "nom": p.nom, "vente_flash": p.vente_flash, "fin": p.fin, "type_remise": p.type_remise,
            "valeur": p.valeur, "pourcentage_vendu": round(100 * p.vendu_promo / p.stock_promo) if p.stock_promo else None,
            "produits": list(p.produits.filter(statut="publiee").values_list("slug", flat=True))
            + list(p.offres.filter(statut="active").values_list("produit__slug", flat=True)),
        } for p in qs])
