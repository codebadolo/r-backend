from decimal import Decimal

from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Min, Q
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import journaliser
from apps.core.models import Ville
from apps.core.permissions import LecturePubliqueEcriture, RoleOperateur
from apps.notifications.services import notifier
from apps.vendeurs.models import Vendeur

from . import recherche
from . import serializers as s
from .models import (
    AlerteProduit, Caracteristique, Categorie, DocumentProduit, Favori, HistoriqueProduit, ImageProduit, Marque,
    Produit, ProduitLie, RechercheSansResultat, RedirectionRecherche, Synonyme, TermeInterdit, TypeProduit,
    ValeurAutorisee,
)

ROLES_CATALOGUE = ("catalogue",)


def condition_offre_achetable(prefixe="offres__"):
    now = timezone.now()
    return (
        Q(**{f"{prefixe}statut": "active"})
        & Q(**{f"{prefixe}vendeur__statut__in": Vendeur.STATUTS_VENTE})
        & ~(Q(**{f"{prefixe}vendeur__conge_debut__lte": now})
            & (Q(**{f"{prefixe}vendeur__conge_fin__isnull": True}) | Q(**{f"{prefixe}vendeur__conge_fin__gt": now})))
    )


def annoter_catalogue(qs):
    """Prix minimum TTC parmi les offres achetables (pour filtres prix et tri) et disponibilité."""
    ttc = ExpressionWrapper(F("offres__prix_ht") * (Decimal(100) + F("offres__taux_tva")) / Decimal(100),
                            output_field=DecimalField(max_digits=20, decimal_places=2))
    cond = condition_offre_achetable()
    return qs.annotate(
        prix_min_ttc=Min(ttc, filter=cond),
        nb_offres_achetables=Count("offres", filter=cond, distinct=True),
    )


# ----------------------------------------------------------------------------- Référentiel public + admin
class CategorieViewSet(viewsets.ModelViewSet):
    """NAV-07/11, LIS-01, ADM-REF-01."""

    serializer_class = s.CategorieSerializer
    permission_classes = [LecturePubliqueEcriture(*ROLES_CATALOGUE)]
    lookup_field = "slug"
    filterset_fields = ["parent", "active"]
    search_fields = ["nom"]
    pagination_class = None

    def get_queryset(self):
        qs = Categorie.objects.all()
        if not self.request.user.is_staff:
            qs = qs.filter(active=True)
        return qs

    @action(detail=False, methods=["get"])
    def arbre(self, request):
        """Méga-menu : familles › catégories › sous-catégories avec nombre d'offres disponibles."""
        cats = list(self.get_queryset().order_by("ordre", "nom"))
        cond = condition_offre_achetable("produits__offres__")
        comptes = dict(
            Categorie.objects.annotate(n=Count("produits__offres", filter=cond & Q(produits__statut="publiee")))
            .values_list("pk", "n"))
        enfants = {}
        for c in cats:
            enfants.setdefault(c.parent_id, []).append(c)

        def noeud(c):
            sous = [noeud(e) for e in enfants.get(c.pk, [])]
            total = comptes.get(c.pk, 0) + sum(x["nb_offres"] for x in sous)
            return {"id": c.pk, "nom": c.nom, "slug": c.slug, "icone": c.icone, "nb_offres": total,
                    "enfants": [x for x in sous if x["nb_offres"] > 0 or request.query_params.get("tout")]}

        racines = [noeud(c) for c in enfants.get(None, [])]
        if not request.query_params.get("tout"):
            racines = [r for r in racines if r["nb_offres"] > 0]  # NAV-11 : masquage automatique
        return Response(racines)

    def retrieve(self, request, *args, **kwargs):
        cat = self.get_object()
        data = self.get_serializer(cat).data
        data["fil_ariane"] = [{"nom": c.nom, "slug": c.slug} for c in cat.ancetres()]
        data["sous_categories"] = [
            {"nom": e.nom, "slug": e.slug, "image": e.image.url if e.image else None,
             "nb_produits": annoter_catalogue(Produit.objects.filter(categorie_id__in=e.descendants_ids(), statut="publiee"))
             .filter(nb_offres_achetables__gt=0).count()}
            for e in cat.enfants.filter(active=True)
        ]
        return Response(data)

    def perform_destroy(self, instance):
        if instance.produits.exists() or instance.enfants.exists():
            raise ValidationError("Catégorie non vide : désactivez-la ou déplacez son contenu.")
        instance.delete()


class MarqueViewSet(viewsets.ModelViewSet):
    """ACC-05, BTQ-09/10, ADM-REF-06."""

    queryset = Marque.objects.all()
    serializer_class = s.MarqueSerializer
    permission_classes = [LecturePubliqueEcriture(*ROLES_CATALOGUE)]
    lookup_field = "slug"
    filterset_fields = ["recommandee", "page_active"]
    search_fields = ["nom"]
    pagination_class = None


class TypeProduitViewSet(viewsets.ModelViewSet):
    queryset = TypeProduit.objects.prefetch_related("caracteristiques__valeurs_autorisees")
    serializer_class = s.TypeProduitSerializer
    permission_classes = [LecturePubliqueEcriture(*ROLES_CATALOGUE)]
    pagination_class = None


class CaracteristiqueViewSet(viewsets.ModelViewSet):
    queryset = Caracteristique.objects.prefetch_related("valeurs_autorisees")
    serializer_class = s.CaracteristiqueSerializer
    permission_classes = [LecturePubliqueEcriture(*ROLES_CATALOGUE)]
    filterset_fields = ["type_produit", "filtrable"]
    pagination_class = None


class ValeurAutoriseeViewSet(viewsets.ModelViewSet):
    queryset = ValeurAutorisee.objects.all()
    serializer_class = s.ValeurAutoriseeSerializer
    permission_classes = [LecturePubliqueEcriture(*ROLES_CATALOGUE)]
    filterset_fields = ["caracteristique"]
    pagination_class = None


# ----------------------------------------------------------------------------- Listes et fiches (LIS, FIC)
TRIS = {
    "pertinence": ["-dispo", "-nb_offres_achetables", "-cree_le"],
    "prix_asc": ["-dispo", "prix_min_ttc"],
    "prix_desc": ["-dispo", "-prix_min_ttc"],
    "nom_asc": ["titre"],
    "nom_desc": ["-titre"],
    "nouveautes": ["-cree_le"],
    "mieux_notes": ["-dispo", F("note_moyenne").desc(nulls_last=True)],
}


class ProduitViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Boutique : listes filtrées (LIS), résultats de recherche (RCH-05) et fiches (FIC).

    Paramètres : categorie (slug, inclut les sous-catégories), marque (slugs séparés par des virgules),
    vendeur, etat, prix_min, prix_max (TTC), en_stock, paiement_livraison, q, tri, ville,
    c.<code>=v1,v2 (listes), c.<code>.min / c.<code>.max (nombres), c.<code>=oui|non (booléens), vue=liste|grille.
    """

    permission_classes = [AllowAny]
    lookup_field = "slug"

    def get_queryset(self):
        qs = Produit.objects.filter(statut=Produit.Statut.PUBLIEE).select_related("marque", "categorie")
        qs = qs.prefetch_related("images", "caracteristiques__caracteristique", "caracteristiques__valeurs_liste")
        return annoter_catalogue(qs)

    def _ville(self):
        vid = self.request.query_params.get("ville")
        return Ville.objects.filter(pk=vid).first() if vid else None

    def _filtres_offres(self):
        p = self.request.query_params
        f = {}
        if p.get("etat"):
            f["etat"] = p["etat"]
        if p.get("vendeur"):
            f["vendeur"] = Vendeur.objects.filter(pk=p["vendeur"]).first()
        if p.get("en_stock") in ("1", "true", "oui"):
            f["en_stock"] = True
        if p.get("paiement_livraison") in ("1", "true", "oui"):
            f["paiement_livraison"] = True
        return f

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx.update(ville=self._ville(), filtres_offres=self._filtres_offres(),
                   vue=self.request.query_params.get("vue"), tri_offres=self.request.query_params.get("tri_offres"))
        return ctx

    def get_serializer_class(self):
        return s.ProduitDetailSerializer if self.action == "retrieve" else s.ProduitCarteSerializer

    def filtrer(self, qs, ignorer=None):
        p = self.request.query_params
        if p.get("categorie"):
            cat = Categorie.objects.filter(slug=p["categorie"]).first()
            qs = qs.filter(categorie_id__in=cat.descendants_ids()) if cat else qs.none()
        if p.get("marque") and ignorer != "marque":
            qs = qs.filter(marque__slug__in=p["marque"].split(","))
        cond = condition_offre_achetable()
        if p.get("etat") and ignorer != "etat":
            qs = qs.filter(cond & Q(offres__etat__in=p["etat"].split(",")))
        if p.get("vendeur"):
            qs = qs.filter(cond & Q(offres__vendeur_id=p["vendeur"]))
        if p.get("paiement_livraison") in ("1", "true", "oui"):
            qs = qs.filter(cond & Q(offres__paiement_livraison=True))
        if p.get("en_stock") in ("1", "true", "oui"):
            qs = qs.filter(nb_offres_achetables__gt=0)
        if p.get("prix_min"):
            qs = qs.filter(prix_min_ttc__gte=p["prix_min"])
        if p.get("prix_max"):
            qs = qs.filter(prix_min_ttc__lte=p["prix_max"])
        if p.get("q"):
            qs = recherche.filtrer(qs, p["q"])
        for cle, valeur in p.items():
            if not cle.startswith("c.") or not valeur:
                continue
            parties = cle[2:].split(".")
            code = parties[0]
            if code == ignorer:
                continue
            base = Q(caracteristiques__caracteristique__code=code)
            if len(parties) == 2 and parties[1] in ("min", "max"):
                op = "gte" if parties[1] == "min" else "lte"
                qs = qs.filter(base & Q(**{f"caracteristiques__valeur_nombre__{op}": valeur}))
            elif valeur in ("oui", "non"):
                qs = qs.filter(base & Q(caracteristiques__valeur_booleen=(valeur == "oui")))
            else:
                qs = qs.filter(base & (Q(caracteristiques__valeurs_liste__valeur__in=valeur.split(","))
                                       | Q(caracteristiques__valeur_texte__in=valeur.split(","))))
        return qs.distinct()

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.filtrer(self.get_queryset())
        qs = qs.annotate(dispo=Count("offres", filter=condition_offre_achetable(), distinct=True))
        qs = qs.order_by(*TRIS.get(p.get("tri", "pertinence"), TRIS["pertinence"]), "pk")
        if p.get("q"):
            if not qs.exists():
                RechercheSansResultat.objects.update_or_create(
                    terme=p["q"].strip().lower()[:255], defaults={})
                RechercheSansResultat.objects.filter(terme=p["q"].strip().lower()[:255]).update(nombre=F("nombre") + 1)
        page = self.paginate_queryset(qs)
        data = self.get_serializer(page, many=True).data
        reponse = self.get_paginated_response(data)
        if p.get("q") and not data:
            reponse.data["suggestion"] = recherche.suggestion_orthographe(p["q"])  # RCH-06
        return reponse

    @action(detail=False, methods=["get"])
    def facettes(self, request):
        """LIS-04 : nombre de résultats par valeur de filtre, recalculé après chaque choix."""
        base = self.get_queryset()
        res = {"total": self.filtrer(base).count()}
        qs_marque = self.filtrer(base, ignorer="marque")
        res["marques"] = list(
            Marque.objects.filter(produits__in=qs_marque.values("pk")).annotate(n=Count("produits", distinct=True))
            .values("slug", "nom", "n").order_by("-n"))
        qs_etat = self.filtrer(base, ignorer="etat")
        res["etats"] = list(
            qs_etat.filter(condition_offre_achetable()).values(etat=F("offres__etat"))
            .annotate(n=Count("pk", distinct=True)).order_by("etat"))
        prix = self.filtrer(base).aggregate(min=Min("prix_min_ttc"), max=Max("prix_min_ttc"))
        res["prix"] = {k: int(v) if v is not None else None for k, v in prix.items()}
        cat = Categorie.objects.filter(slug=request.query_params.get("categorie")).first()
        type_produit = cat.type_effectif() if cat else None
        res["caracteristiques"] = []
        if type_produit:
            for c in type_produit.caracteristiques.filter(filtrable=True).order_by("ordre"):
                qs_c = self.filtrer(base, ignorer=c.code).values("pk")
                entree = {"code": c.code, "nom": c.nom, "type_filtre": c.type_filtre or "cases", "unite": c.unite}
                from .models import ValeurCaracteristique
                vals = ValeurCaracteristique.objects.filter(caracteristique=c, produit__in=qs_c)
                if c.format == Caracteristique.Format.NOMBRE:
                    entree.update(vals.aggregate(min=Min("valeur_nombre"), max=Max("valeur_nombre")))
                elif c.format == Caracteristique.Format.BOOLEEN:
                    entree["valeurs"] = list(vals.values(valeur=F("valeur_booleen")).annotate(n=Count("produit", distinct=True)))
                else:
                    entree["valeurs"] = list(
                        vals.values(valeur=F("valeurs_liste__valeur")).exclude(valeur=None)
                        .annotate(n=Count("produit", distinct=True)).order_by("valeur"))
                res["caracteristiques"].append(entree)
        return Response(res)

    @action(detail=True, methods=["get"])
    def offres(self, request, slug=None):
        """FIC-17/18/19 : offres de la fiche (tri : prix_livre, prix, delai, note)."""
        produit = self.get_object()
        ser = s.ProduitDetailSerializer(produit, context=self.get_serializer_context())
        return Response(ser.data["offres"])


class SuggestionsView(APIView):
    """RCH-01/03/07 : suggestions pendant la saisie (dès le 2e caractère)."""

    permission_classes = [AllowAny]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        if len(q) < 2:
            return Response({"produits": [], "categories": [], "marques": [], "vendeurs": []})
        redir = RedirectionRecherche.objects.filter(mot_cle__iexact=q).first()
        if redir:
            return Response({"redirection": redir.url})
        exact = recherche.correspondance_exacte(q)
        if exact and exact.statut == Produit.Statut.PUBLIEE:
            return Response({"fiche": exact.slug})
        produits = recherche.filtrer(annoter_catalogue(Produit.objects.filter(statut="publiee")), q)
        produits = produits.order_by(F("prix_min_ttc").asc(nulls_last=True))[:6]
        norm = recherche.sans_accents(q).lower()
        return Response({
            "produits": [{"slug": p.slug, "titre": p.titre, "prix_min_ttc": int(p.prix_min_ttc) if p.prix_min_ttc else None,
                          "image": p.image_principale.url if p.image_principale else None} for p in produits],
            "categories": list(Categorie.objects.filter(active=True, nom__icontains=q).values("slug", "nom")[:3])
            or [c for c in Categorie.objects.filter(active=True).values("slug", "nom")
                if norm in recherche.sans_accents(c["nom"]).lower()][:3],
            "marques": list(Marque.objects.filter(nom__icontains=q).values("slug", "nom")[:3]),
            "vendeurs": list(Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE, nom_commercial__icontains=q)
                             .values("slug", "nom_commercial")[:3]),
        })


# ----------------------------------------------------------------------------- Back-office (ADM-REF / ADM-MOD)
class ProduitAdminViewSet(viewsets.ModelViewSet):
    queryset = Produit.objects.select_related("marque", "categorie", "cree_par_vendeur")
    serializer_class = s.ProduitEcritureSerializer
    permission_classes = [RoleOperateur(*ROLES_CATALOGUE, "moderateur", lecture=("service_client", "commercial"))]
    filterset_fields = ["statut", "marque", "categorie", "cree_par_vendeur"]
    search_fields = ["titre", "reference_fabricant", "sku", "eans__code"]
    ordering_fields = ["cree_le", "modifie_le", "titre"]

    def perform_create(self, serializer):
        p = serializer.save(cree_par=self.request.user)
        HistoriqueProduit.objects.create(produit=p, auteur=self.request.user, action="creation")

    def perform_update(self, serializer):
        avant = {k: str(getattr(serializer.instance, k)) for k in serializer.validated_data if k not in ("eans", "valeurs")}
        p = serializer.save()
        HistoriqueProduit.objects.create(produit=p, auteur=self.request.user, action="modification",
                                         changements={"avant": avant})

    def perform_destroy(self, instance):
        if instance.offres.exists():
            raise ValidationError("Fiche avec offres : désactivez-la (ADM-REF-08).")
        instance.delete()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def moderer(self, request, pk=None):
        """ADM-MOD-02 : valider ou refuser une fiche (motif obligatoire en cas de refus)."""
        produit = self.get_object()
        decision, motif = request.data.get("decision"), request.data.get("motif", "")
        if decision == "valider":
            produit.statut, produit.motif_refus = Produit.Statut.PUBLIEE, ""
            # L'offre du vendeur créateur est publiée dès validation (VOF-05)
            from apps.offres.services import maj_statut_disponibilite

            for o in produit.offres.filter(statut="en_attente", motif_retenue=""):
                o.statut = "active"
                o.save(update_fields=["statut"])
                maj_statut_disponibilite(o)
        elif decision == "refuser":
            if not motif:
                raise ValidationError({"motif": "Motif obligatoire."})
            produit.statut, produit.motif_refus = Produit.Statut.REFUSEE, motif
        elif decision == "desactiver":
            produit.statut = Produit.Statut.DESACTIVEE  # masque toutes ses offres
        else:
            raise ValidationError({"decision": "valider, refuser ou desactiver"})
        produit.save()
        HistoriqueProduit.objects.create(produit=produit, auteur=request.user, action=f"moderation.{decision}",
                                         changements={"motif": motif})
        journaliser(f"fiche.{decision}", produit, request=request, motif=motif)
        if produit.cree_par_vendeur_id and decision == "refuser":
            notifier("vendeur.offre_refusee", produit.cree_par_vendeur.membres_actifs("gerant", "catalogue"),
                     {"motif": f"{produit.titre} : {motif}"})
        return Response(s.ProduitEcritureSerializer(produit).data)

    @action(detail=True, methods=["get"])
    def historique(self, request, pk=None):
        return Response(list(self.get_object().historique.values("action", "auteur__email", "changements", "date")))


def _viewset_admin(modele, serializer, filtres=()):
    class _V(viewsets.ModelViewSet):
        queryset = modele.objects.all()
        serializer_class = serializer
        permission_classes = [RoleOperateur(*ROLES_CATALOGUE)]
        filterset_fields = list(filtres)

    _V.__name__ = f"{modele.__name__}AdminViewSet"
    return _V


ImageProduitViewSet = _viewset_admin(ImageProduit, s.ImageProduitSerializer, ("produit",))
DocumentProduitViewSet = _viewset_admin(DocumentProduit, s.DocumentProduitSerializer, ("produit",))
ProduitLieViewSet = _viewset_admin(ProduitLie, s.ProduitLieSerializer, ("produit", "type"))
SynonymeViewSet = _viewset_admin(Synonyme, s.SynonymeSerializer)
RedirectionViewSet = _viewset_admin(RedirectionRecherche, s.RedirectionSerializer)
TermeInterditViewSet = _viewset_admin(TermeInterdit, s.TermeInterditSerializer)


class RechercheSansResultatViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = RechercheSansResultat.objects.order_by("-nombre")
    permission_classes = [RoleOperateur(*ROLES_CATALOGUE, "marketing")]

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([{"terme": r.terme, "nombre": r.nombre, "derniere": r.derniere} for r in page])


# ----------------------------------------------------------------------------- Acheteur (FAV, alertes)
class FavoriViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = s.FavoriSerializer

    def get_queryset(self):
        return Favori.objects.filter(utilisateur=self.request.user).select_related("produit__marque")

    def perform_create(self, serializer):
        Favori.objects.get_or_create(utilisateur=self.request.user, produit=serializer.validated_data["produit"])


class AlerteProduitViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = s.AlerteProduitSerializer

    def get_queryset(self):
        return AlerteProduit.objects.filter(utilisateur=self.request.user)

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        alerte, _ = AlerteProduit.objects.update_or_create(
            utilisateur=request.user, produit=ser.validated_data["produit"], type=ser.validated_data["type"],
            defaults={"active": True})
        return Response(self.get_serializer(alerte).data, status=status.HTTP_201_CREATED)
