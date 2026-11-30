import csv
import io
from statistics import median

from django.db import transaction
from django.db.models import Min
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogue.models import Produit
from apps.catalogue.recherche import correspondance_exacte, filtrer
from apps.catalogue.serializers import ProduitEcritureSerializer
from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur
from apps.finances.services import net_unitaire
from apps.notifications.services import notifier
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from . import services
from .models import MouvementStock, Offre, Stock


class RechercheFicheView(EspaceVendeurMixin, APIView):
    """VOF-01 : avant de créer une fiche, le vendeur cherche si elle existe (référence, EAN, nom, marque)."""

    rubrique = "catalogue"

    def get(self, request):
        self.vendeur  # contrôle d'accès
        q = (request.query_params.get("q") or "").strip()
        if not q:
            return Response([])
        exact = correspondance_exacte(q)
        qs = Produit.objects.exclude(statut__in=["fusionnee", "refusee"]).select_related("marque", "categorie")
        produits = [exact] if exact else list(filtrer(qs, q)[:20])
        res = []
        for p in produits:
            offres = p.offres.filter(statut="active")
            res.append({
                "id": p.id, "slug": p.slug, "sku": p.sku, "titre": p.titre, "marque": p.marque.nom,
                "reference_fabricant": p.reference_fabricant, "categorie": p.categorie.nom, "statut": p.statut,
                "image": p.image_principale.url if p.image_principale else None,
                "nb_offres": offres.count(), "meilleur_prix_ht": offres.aggregate(m=Min("prix_ht"))["m"],
            })
        return Response(res)


class CreationFicheView(EspaceVendeurMixin, APIView):
    """VOF-05 : création d'une fiche par le vendeur (soumise à modération)."""

    rubrique = "catalogue"
    exiger_vendeur_actif = True

    def post(self, request):
        vendeur = self.vendeur
        ser = ProduitEcritureSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        produit = ser.save(statut=Produit.Statut.MODERATION, cree_par_vendeur=vendeur, cree_par=request.user)
        return Response(ProduitEcritureSerializer(produit).data, status=status.HTTP_201_CREATED)


class MesOffresViewSet(EspaceVendeurMixin, viewsets.ModelViewSet):
    """VOF-02..13 : offres du vendeur."""

    serializer_class = s.OffreSerializer
    rubrique = "catalogue"
    filterset_fields = ["statut", "etat", "produit"]
    search_fields = ["produit__titre", "reference_vendeur", "produit__reference_fabricant"]
    ordering_fields = ["prix_ht", "modifie_le", "cree_le"]

    def get_queryset(self):
        return Offre.objects.filter(vendeur=self.vendeur).select_related("produit", "vendeur").prefetch_related("paliers")

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request.user.is_authenticated:
            ctx["vendeur"] = self.vendeur
        return ctx

    def perform_create(self, serializer):
        if self.vendeur.statut not in self.vendeur.STATUTS_VENTE:
            raise PermissionDenied("Votre compte vendeur doit être validé pour publier des offres.")
        serializer.save()

    def perform_update(self, serializer):
        ancien = serializer.instance.prix_ht
        offre = serializer.save()
        if ancien != offre.prix_ht:
            journaliser("offre.prix", offre, request=self.request, avant=ancien, apres=offre.prix_ht)

    def perform_destroy(self, instance):
        # VOF-12 : suppression seulement sans commande en cours ; l'historique des ventes est conservé
        if instance.lignes_commande.exists():
            raise PermissionDenied("Offre déjà commandée : désactivez-la plutôt.")
        instance.delete()

    @action(detail=True, methods=["post"])
    def desactiver(self, request, pk=None):
        offre = self.get_object()
        if offre.statut in (Offre.Statut.ACTIVE, Offre.Statut.RUPTURE):
            offre.statut = Offre.Statut.DESACTIVEE
            offre.save(update_fields=["statut"])
        return Response(self.get_serializer(offre).data)

    @action(detail=True, methods=["post"])
    def activer(self, request, pk=None):
        offre = self.get_object()
        if offre.statut != Offre.Statut.DESACTIVEE:
            raise ValidationError({"detail": "Seule une offre désactivée peut être réactivée."})
        offre.statut = Offre.Statut.ACTIVE if offre.produit.statut == "publiee" else Offre.Statut.EN_ATTENTE
        offre.save(update_fields=["statut"])
        services.maj_statut_disponibilite(offre)
        offre.refresh_from_db()
        return Response(self.get_serializer(offre).data)

    @action(detail=False, methods=["get"], url_path="aide-prix")
    def aide_prix(self, request):
        """VOF-03/04 : prix des autres offres, position, commission et net."""
        produit = get_object_or_404(Produit, pk=request.query_params.get("produit"))
        prix_ht = int(request.query_params.get("prix_ht") or 0)
        autres = list(Offre.objects.filter(produit=produit, statut="active").exclude(vendeur=self.vendeur)
                      .values_list("prix_ht", flat=True))
        res = {"autres_offres": len(autres)}
        if autres:
            res.update(min=min(autres), mediane=int(median(autres)), max=max(autres))
            res["position"] = "meilleure_offre" if prix_ht and prix_ht <= min(autres) else "au_dessus"
            res["ecart_meilleure"] = max(0, prix_ht - min(autres)) if prix_ht else None
        if prix_ht:
            res["net"] = net_unitaire(Offre(vendeur=self.vendeur, produit=produit, prix_ht=prix_ht,
                                            taux_tva=18 if self.vendeur.assujetti_tva else 0), prix_ht)
        return Response(res)

    @action(detail=False, methods=["post"], url_path="modification-groupee")
    @transaction.atomic
    def modification_groupee(self, request):
        """VOF-08 : modification rapide (prix, délai) ou groupée (+X %, désactivation)."""
        ids = request.data.get("ids") or []
        offres = self.get_queryset().filter(pk__in=ids)
        if not offres:
            raise ValidationError({"ids": "Aucune offre sélectionnée."})
        pct, delai, desactiver = request.data.get("variation_pct"), request.data.get("delai_expedition_jours"), \
            request.data.get("desactiver")
        for o in offres:
            if pct is not None:
                o.prix_ht = max(1, round(o.prix_ht * (100 + float(pct)) / 100))
            if delai is not None:
                o.delai_expedition_jours = int(delai)
            if desactiver:
                o.statut = Offre.Statut.DESACTIVEE
            o.save()
            if pct is not None:
                services.enregistrer_prix(o)
        journaliser("offre.modification_groupee", None, request=request, ids=ids, variation_pct=pct)
        return Response(self.get_serializer(offres, many=True).data)

    @action(detail=False, methods=["post"], url_path="import", parser_classes=[MultiPartParser, FormParser],
            serializer_class=s.ImportFichierSerializer)
    def importer(self, request):
        """VOF-10 : mise à jour en masse (reference_vendeur;prix_ht;stock) avec rapport ligne par ligne."""
        fichier = request.FILES.get("fichier")
        if not fichier:
            raise ValidationError({"fichier": "Fichier CSV requis."})
        texte = fichier.read().decode("utf-8-sig")
        dialecte = csv.Sniffer().sniff(texte.splitlines()[0], delimiters=",;")
        rapport, nb_ok = [], 0
        vendeur = self.vendeur
        for i, ligne in enumerate(csv.DictReader(io.StringIO(texte), dialect=dialecte), start=2):
            ref = (ligne.get("reference_vendeur") or "").strip()
            try:
                with transaction.atomic():
                    offre = Offre.objects.get(vendeur=vendeur, reference_vendeur=ref)
                    if ligne.get("prix_ht"):
                        offre.prix_ht = int(str(ligne["prix_ht"]).replace(" ", ""))
                        offre.save(update_fields=["prix_ht", "modifie_le"])
                        services.enregistrer_prix(offre)
                    if ligne.get("stock") not in (None, ""):
                        cible = int(ligne["stock"])
                        stock = offre.stocks.filter(entrepot__par_defaut=True).first() or offre.stocks.first()
                        if stock is None:
                            raise ValueError("aucun entrepôt pour cette offre")
                        delta = cible - stock.quantite_physique
                        if delta:
                            services.mouvement_manuel(stock, MouvementStock.Type.CORRECTION, delta, request.user, "Import")
                nb_ok += 1
                rapport.append({"ligne": i, "reference": ref, "resultat": "mise_a_jour"})
            except Offre.DoesNotExist:
                rapport.append({"ligne": i, "reference": ref, "resultat": "rejetee", "motif": "Référence vendeur inconnue"})
            except Exception as exc:  # le rapport doit lister chaque erreur sans arrêter l'import
                rapport.append({"ligne": i, "reference": ref, "resultat": "rejetee", "motif": str(exc)})
        return Response({"mises_a_jour": nb_ok, "erreurs": len(rapport) - nb_ok, "rapport": rapport})

    @action(detail=False, methods=["get"])
    def export(self, request):
        """VOF-10 : export au même format que l'import."""
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerow(["reference_vendeur", "produit", "prix_ht", "stock", "statut"])
        for o in self.get_queryset():
            w.writerow([o.reference_vendeur, o.produit.titre, o.prix_ht, o.stock_disponible(), o.statut])
        from django.http import HttpResponse

        r = HttpResponse(sortie.getvalue(), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = 'attachment; filename="offres.csv"'
        return r


class MesStocksViewSet(EspaceVendeurMixin, mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """VST-02..05."""

    serializer_class = s.StockSerializer
    rubrique = "catalogue"
    filterset_fields = ["entrepot", "offre"]
    http_method_names = ["get", "patch", "post"]

    def get_queryset(self):
        return Stock.objects.filter(offre__vendeur=self.vendeur).select_related("offre__produit", "entrepot")

    @action(detail=False, methods=["get"], url_path="a-reapprovisionner")
    def a_reapprovisionner(self, request):
        qs = [st for st in self.get_queryset().filter(seuil_alerte__gt=0) if st.disponible < st.seuil_alerte]
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=True, methods=["post"])
    def mouvement(self, request, pk=None):
        ser = s.MouvementEntreeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        stock = services.mouvement_manuel(self.get_object(), ser.validated_data["type"], ser.validated_data["quantite"],
                                          request.user, ser.validated_data["motif"])
        return Response(self.get_serializer(stock).data)

    @action(detail=True, methods=["post"])
    def transfert(self, request, pk=None):
        stock = self.get_object()
        cible = get_object_or_404(stock.offre.vendeur.entrepots, pk=request.data.get("entrepot"))
        services.transferer(stock, cible, int(request.data.get("quantite", 0)), request.user, request.data.get("motif", ""))
        return Response({"detail": "Transfert effectué."})

    @action(detail=False, methods=["get"])
    def mouvements(self, request):
        qs = MouvementStock.objects.filter(stock__offre__vendeur=self.vendeur).select_related("auteur")
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(s.MouvementSerializer(page, many=True).data)


class OffreAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """ADM-MOD : offres retenues (prix anormal) et masquage."""

    queryset = Offre.objects.select_related("vendeur", "produit")
    serializer_class = s.OffreAdminSerializer
    permission_classes = [RoleOperateur("catalogue", "moderateur", lecture=("service_client",))]
    filterset_fields = ["statut", "vendeur", "produit"]
    search_fields = ["produit__titre", "vendeur__nom_commercial", "reference_vendeur"]

    @action(detail=True, methods=["post"])
    def moderer(self, request, pk=None):
        offre = self.get_object()
        decision, motif = request.data.get("decision"), request.data.get("motif", "")
        if decision == "valider":
            offre.statut, offre.motif_retenue = Offre.Statut.ACTIVE, ""
        elif decision in ("refuser", "masquer"):
            if not motif:
                raise ValidationError({"motif": "Motif obligatoire."})
            offre.statut = Offre.Statut.REFUSEE if decision == "refuser" else Offre.Statut.MASQUEE
            offre.motif_refus = motif
            notifier("vendeur.offre_refusee", offre.vendeur.membres_actifs("gerant", "catalogue"),
                     {"motif": f"{offre.produit.titre} : {motif}"})
        else:
            raise ValidationError({"decision": "valider, refuser ou masquer"})
        offre.save()
        if decision == "valider":
            services.maj_statut_disponibilite(offre)
        journaliser(f"offre.{decision}", offre, request=request, motif=motif)
        return Response(self.get_serializer(offre).data)
