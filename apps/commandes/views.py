import csv
import io

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.comptes.models import CodeVerification
from apps.comptes.telephone import normaliser_telephone
from apps.core.audit import journaliser
from apps.core.exceptions import RegleMetier
from apps.core.permissions import RoleOperateur
from apps.livraisons.models import TentativeLivraison, Transporteur
from apps.core import parametres
from apps.notifications.services import envoyer_direct, notifier
from apps.vendeurs.acces import EspaceVendeurMixin

from . import serializers as s
from .cycle import transitionner, transition_possible
from .models import Commande, Facture, SousCommande, StatutSC

S = StatutSC
ROLES_LECTURE_ENTREPRISE = ("admin", "comptable", "approbateur", "lecteur")


# ----------------------------------------------------------------------------- Acheteur (SUI)
class CommandeViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """SUI-01/02 ; CPT-15 : commandes de l'entreprise visibles selon le rôle ; SEC-04 : autrui → 404."""

    lookup_field = "numero"
    filterset_fields = ["statut_paiement", "entreprise"]
    search_fields = ["numero", "sous_commandes__lignes__titre"]

    def get_queryset(self):
        u = self.request.user
        entreprises = u.entreprises.filter(actif=True, role__in=ROLES_LECTURE_ENTREPRISE).values("entreprise")
        return Commande.objects.filter(Q(acheteur=u) | Q(entreprise__in=entreprises)).distinct() \
            .prefetch_related("sous_commandes__lignes", "sous_commandes__vendeur", "sous_commandes__historique")

    def get_serializer_class(self):
        return s.CommandeListeSerializer if self.action == "list" else s.CommandeSerializer

    def _sc(self, commande, request):
        return get_object_or_404(commande.sous_commandes, pk=request.data.get("sous_commande"))

    @action(detail=True, methods=["post"])
    def payer(self, request, numero=None):
        """PAI-01..03, PAI-07 : lancer (ou relancer) le paiement."""
        from apps.paiements.services import initier

        cde = self.get_object()
        if cde.acheteur_id != request.user.id:
            raise PermissionDenied("Seul l'auteur de la commande peut la payer.")
        p, infos = initier(cde, request.data.get("moyen", cde.moyen_paiement), request.data.get("operateur", ""),
                           request.data.get("numero", ""))
        return Response({"paiement": str(p.reference_interne), "statut": p.statut, **infos})

    @action(detail=True, methods=["post"])
    def annuler(self, request, numero=None):
        """SUI-06 : annulation directe avant acceptation, demande soumise au vendeur après."""
        cde = self.get_object()
        if cde.acheteur_id != request.user.id:
            raise PermissionDenied()
        cibles = [self._sc(cde, request)] if request.data.get("sous_commande") else list(cde.sous_commandes.all())
        resultats = []
        for sc in cibles:
            if sc.statut in (S.ATTENTE_PAIEMENT, S.PAYEE):
                transitionner(sc, S.ANNULEE, request.user, request.data.get("motif", "Annulation par l'acheteur"))
                resultats.append({"numero": sc.numero, "resultat": "annulee"})
            elif sc.statut == S.ACCEPTEE:
                SousCommande.objects.filter(pk=sc.pk).update(annulation_demandee=True,
                                                             annulation_motif=request.data.get("motif", ""))
                notifier("sous_commande.annulation_demandee", sc.vendeur.membres_actifs("gerant", "commandes"),
                         {"numero": sc.numero})
                resultats.append({"numero": sc.numero, "resultat": "demande_envoyee_au_vendeur"})
            else:
                resultats.append({"numero": sc.numero, "resultat": "impossible", "motif": "Déjà expédiée"})
        if cde.statut_paiement == "en_attente" and not cde.sous_commandes.exclude(statut=S.ANNULEE).exists():
            cde.statut_paiement = Commande.StatutPaiement.EXPIREE
            cde.save(update_fields=["statut_paiement"])
        return Response(resultats)

    @action(detail=True, methods=["post"], url_path="confirmer-reception")
    def confirmer_reception(self, request, numero=None):
        """SUI-05 : « J'ai bien reçu ma commande »."""
        cde = self.get_object()
        sc = self._sc(cde, request)
        if sc.statut not in (S.EN_LIVRAISON, S.DISPONIBLE_RETRAIT):
            raise ValidationError({"detail": "Cette sous-commande n'est pas en cours de livraison."})
        transitionner(sc, S.LIVREE, request.user, "Réception confirmée par l'acheteur", par_acheteur=True)
        return Response(s.CommandeSerializer(cde, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def approuver(self, request, numero=None):
        """CPT-16 : approbation ou refus motivé par un approbateur de l'entreprise."""
        cde = self.get_object()
        if not cde.entreprise or not cde.entreprise.membres.filter(
                utilisateur=request.user, role__in=["approbateur", "admin"], actif=True).exists():
            raise PermissionDenied("Réservé aux approbateurs de l'entreprise.")
        if cde.approbation != Commande.Approbation.EN_ATTENTE:
            raise ValidationError({"detail": "Aucune approbation en attente."})
        if request.data.get("decision") == "approuver":
            cde.approbation, cde.approuve_par = Commande.Approbation.APPROUVEE, request.user
            cde.save()
            notifier("commande.en_attente_paiement", [cde.acheteur], {"numero": cde.numero, "lien": f"/commandes/{cde.numero}/payer"})
        else:
            cde.approbation, cde.approuve_par = Commande.Approbation.REFUSEE, request.user
            cde.save()
            for sc in cde.sous_commandes.filter(statut=S.ATTENTE_PAIEMENT):
                transitionner(sc, S.ANNULEE, request.user, "Refus d'approbation : " + request.data.get("motif", ""))
        return Response(s.CommandeSerializer(cde, context={"request": request}).data)

    @action(detail=True, methods=["get"])
    def factures(self, request, numero=None):
        cde = self.get_object()
        return Response(s.FactureSerializer(Facture.objects.filter(sous_commande__commande=cde), many=True).data)


class SuiviSansCompteView(APIView):
    """SUI-12 : numéro de commande + téléphone, puis code SMS."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp"

    def post(self, request):
        numero = request.data.get("numero", "")
        tel = normaliser_telephone(request.data.get("telephone", ""))
        cde = Commande.objects.filter(numero=numero).first()
        correspond = cde and tel in (cde.adresse_livraison.get("telephone"), cde.acheteur.telephone)
        if not request.data.get("code"):
            if correspond:
                _, code = CodeVerification.generer(tel, CodeVerification.But.SUIVI_COMMANDE)
                envoyer_direct("sms", tel, f"RohStore : code de suivi de la commande {numero} : {code}", "code_verification")
            return Response({"detail": "Si les informations sont correctes, un code a été envoyé par SMS."})
        if not correspond or not CodeVerification.verifier(tel, CodeVerification.But.SUIVI_COMMANDE, request.data["code"]):
            raise ValidationError({"code": "Code invalide ou expiré."})
        return Response({
            "numero": cde.numero, "statut_global": cde.statut_global,
            "sous_commandes": [{"numero": sc.numero, "vendeur": sc.vendeur.nom_commercial, "statut": sc.statut_acheteur,
                                "date_livraison_max": sc.date_livraison_max, "numero_suivi": sc.numero_suivi}
                               for sc in cde.sous_commandes.all()],
        })


# ----------------------------------------------------------------------------- Vendeur (VCD)
ONGLETS = {
    "a_accepter": [S.PAYEE], "a_preparer": [S.ACCEPTEE], "a_expedier": [S.ACCEPTEE],
    "en_livraison": [S.EXPEDIEE, S.EN_LIVRAISON, S.DISPONIBLE_RETRAIT, S.ECHEC_LIVRAISON],
    "livrees": [S.LIVREE, S.CLOTUREE], "en_reclamation": [S.EN_LITIGE],
    "annulees": [S.ANNULEE, S.REFUSEE, S.EXPIREE, S.REMBOURSEE],
}


class SousCommandeVendeurViewSet(EspaceVendeurMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = s.SousCommandeVendeurSerializer
    rubrique = "commandes"
    search_fields = ["numero", "lignes__titre", "lignes__reference_vendeur"]
    ordering_fields = ["cree_le", "echeance_acceptation", "total_ttc"]

    def get_queryset(self):
        # Le vendeur ne voit que ses sous-commandes, et jamais celles en attente de paiement
        qs = SousCommande.objects.filter(vendeur=self.vendeur).exclude(statut=S.ATTENTE_PAIEMENT) \
            .select_related("commande").prefetch_related("lignes", "historique")
        onglet = self.request.query_params.get("onglet")
        if onglet in ONGLETS:
            qs = qs.filter(statut__in=ONGLETS[onglet])
        return qs

    @action(detail=False, methods=["get"])
    def compteurs(self, request):
        base = SousCommande.objects.filter(vendeur=self.vendeur)
        return Response({k: base.filter(statut__in=v).count() for k, v in ONGLETS.items()})

    def _changer(self, request, vers, **kw):
        sc = self.get_object()
        transitionner(sc, vers, request.user, request.data.get("motif", ""), **kw)
        sc.refresh_from_db()
        return Response(self.get_serializer(sc).data)

    @action(detail=True, methods=["post"])
    def accepter(self, request, pk=None):
        """VCD-04/05 : `refus` = {ligne_id: quantité refusée} pour une acceptation partielle (motif obligatoire)."""
        refus = request.data.get("refus") or {}
        if refus and not request.data.get("motif"):
            raise ValidationError({"motif": "Motif obligatoire en cas de refus d'articles."})
        return self._changer(request, S.ACCEPTEE, refus=refus)

    @action(detail=True, methods=["post"])
    def refuser(self, request, pk=None):
        if not request.data.get("motif"):
            raise ValidationError({"motif": "Motif obligatoire."})
        return self._changer(request, S.REFUSEE)

    @action(detail=True, methods=["post"], url_path="numeros-serie")
    def numeros_serie(self, request, pk=None):
        """VCD-06 : numéros de série ou IMEI par ligne."""
        sc = self.get_object()
        for ligne_id, numeros in (request.data.get("lignes") or {}).items():
            ligne = get_object_or_404(sc.lignes, pk=ligne_id)
            ligne.numeros_serie = list(numeros)[: ligne.quantite_effective]
            ligne.save(update_fields=["numeros_serie"])
        return Response(self.get_serializer(sc).data)

    @action(detail=True, methods=["post"])
    def expedier(self, request, pk=None):
        """VCD-08 : mode, transporteur, numéro de suivi, nombre de colis."""
        d = request.data
        transporteur = Transporteur.objects.filter(pk=d.get("transporteur")).first() if d.get("transporteur") else None
        entrepot = self.vendeur.entrepots.filter(pk=d.get("entrepot")).first() if d.get("entrepot") else None
        return self._changer(request, S.EXPEDIEE, transporteur=transporteur,
                             transporteur_nom=d.get("transporteur_nom") or (transporteur.nom if transporteur else ""),
                             numero_suivi=d.get("numero_suivi", ""), nb_colis=int(d.get("nb_colis", 1)), entrepot=entrepot)

    @action(detail=True, methods=["post"], url_path="en-livraison")
    def en_livraison(self, request, pk=None):
        return self._changer(request, S.EN_LIVRAISON)

    @action(detail=True, methods=["post"], url_path="disponible-retrait")
    def disponible_retrait(self, request, pk=None):
        return self._changer(request, S.DISPONIBLE_RETRAIT)

    @action(detail=True, methods=["post"])
    def livrer(self, request, pk=None):
        """VCD-09 : confirmation par le code de livraison donné par l'acheteur (ou photo de remise)."""
        return self._changer(request, S.LIVREE, code=request.data.get("code"), preuve=request.FILES.get("preuve"))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def echec(self, request, pk=None):
        """VCD-10 : tentative infructueuse ; au-delà du maximum, retour et remboursement."""
        sc = self.get_object()
        motif = request.data.get("motif")
        if motif not in TentativeLivraison.Motif.values:
            raise ValidationError({"motif": f"Motifs possibles : {', '.join(TentativeLivraison.Motif.values)}"})
        TentativeLivraison.objects.create(sous_commande=sc, motif=motif, commentaire=request.data.get("commentaire", ""),
                                          nouvelle_date=request.data.get("nouvelle_date"))
        transitionner(sc, S.ECHEC_LIVRAISON, request.user, TentativeLivraison.Motif(motif).label)
        if sc.tentatives.count() >= parametres.get("livraison_max_tentatives"):
            transitionner(sc, S.REMBOURSEE, request.user, "Nombre maximal de tentatives atteint")
        sc.refresh_from_db()
        return Response(self.get_serializer(sc).data)

    @action(detail=True, methods=["post"], url_path="nouvelle-tentative")
    def nouvelle_tentative(self, request, pk=None):
        return self._changer(request, S.EN_LIVRAISON)

    @action(detail=True, methods=["post"])
    def encaissement(self, request, pk=None):
        """VCD-11 : montant encaissé à la livraison et moyen."""
        sc = self.get_object()
        if not sc.paiement_a_la_livraison:
            raise ValidationError({"detail": "Cette sous-commande n'est pas payable à la livraison."})
        sc.encaisse_livraison = int(request.data.get("montant", 0))
        sc.encaisse_moyen = request.data.get("moyen", "especes")
        sc.save(update_fields=["encaisse_livraison", "encaisse_moyen"])
        return Response(self.get_serializer(sc).data)

    @action(detail=True, methods=["post"], url_path="repondre-annulation")
    def repondre_annulation(self, request, pk=None):
        """VCD-12 : acceptation (remise en stock automatique) ou refus motivé."""
        sc = self.get_object()
        if not sc.annulation_demandee:
            raise ValidationError({"detail": "Aucune demande d'annulation."})
        SousCommande.objects.filter(pk=sc.pk).update(annulation_demandee=False)
        if request.data.get("accepter"):
            return self._changer(request, S.ANNULEE)
        if not request.data.get("motif"):
            raise ValidationError({"motif": "Motif obligatoire."})
        notifier("sous_commande.annulation_demandee", [sc.commande.acheteur], {"numero": f"{sc.numero} (refusée : {request.data['motif']})"})
        sc.refresh_from_db()
        return Response(self.get_serializer(sc).data)

    @action(detail=False, methods=["post"], url_path="accepter-groupe")
    def accepter_groupe(self, request):
        """VCD-15 : traitement groupé."""
        res = []
        for sc in self.get_queryset().filter(pk__in=request.data.get("ids", []), statut=S.PAYEE):
            try:
                transitionner(sc, S.ACCEPTEE, request.user)
                res.append({"numero": sc.numero, "resultat": "acceptee"})
            except RegleMetier as e:
                res.append({"numero": sc.numero, "resultat": "erreur", "motif": e.message})
        return Response(res)

    @action(detail=False, methods=["get"])
    def export(self, request):
        """VCD-14."""
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerow(["numero", "date", "statut", "ville", "articles", "total_ttc", "commission", "net"])
        for sc in self.filter_queryset(self.get_queryset()):
            w.writerow([sc.numero, f"{sc.cree_le:%d/%m/%Y}", sc.get_statut_display(), sc.commande.adresse_livraison.get("ville"),
                        sum(l.quantite_effective for l in sc.lignes.all()), sc.total_ttc, sc.commission_montant, sc.net_vendeur])
        r = HttpResponse(sortie.getvalue(), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = 'attachment; filename="sous-commandes.csv"'
        return r


# ----------------------------------------------------------------------------- Back-office (ADM-CDE)
class CommandeAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Commande.objects.select_related("acheteur").prefetch_related("sous_commandes__lignes", "sous_commandes__historique")
    serializer_class = s.CommandeSerializer
    permission_classes = [RoleOperateur("service_client", lecture=("comptable", "gestionnaire_vendeurs", "logistique"))]
    lookup_field = "numero"
    filterset_fields = ["statut_paiement", "moyen_paiement", "sous_commandes__statut", "sous_commandes__vendeur"]
    search_fields = ["numero", "acheteur__email", "acheteur__telephone"]
    ordering_fields = ["cree_le", "total_ttc"]

    def _sc(self, request):
        sc = get_object_or_404(SousCommande, pk=request.data.get("sous_commande"), commande=self.get_object())
        if not request.data.get("motif"):
            raise ValidationError({"motif": "Motif obligatoire (ADM-CDE-03)."})
        return sc

    @action(detail=True, methods=["post"])
    def annuler(self, request, numero=None):
        sc = self._sc(request)
        transitionner(sc, S.ANNULEE, request.user, request.data["motif"])
        journaliser("commande.annulation_operateur", sc, request=request, motif=request.data["motif"])
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"], url_path="forcer-statut")
    def forcer_statut(self, request, numero=None):
        """ADM-CDE-04 : seules les transitions du cycle de vie sont possibles."""
        sc = self._sc(request)
        vers = request.data.get("statut")
        if not transition_possible(sc.statut, vers):
            raise ValidationError({"statut": "Transition non prévue par le cycle de vie."})
        transitionner(sc, vers, request.user, request.data["motif"], par_operateur=True)
        journaliser("commande.forcer_statut", sc, request=request, motif=request.data["motif"], vers=vers)
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"], url_path="prolonger-delai")
    def prolonger_delai(self, request, numero=None):
        from datetime import timedelta

        sc = self._sc(request)
        heures = int(request.data.get("heures", 24))
        if sc.statut == S.PAYEE and sc.echeance_acceptation:
            sc.echeance_acceptation += timedelta(hours=heures)
        elif sc.statut == S.LIVREE and sc.cloture_prevue_le:
            sc.cloture_prevue_le += timedelta(hours=heures)
        else:
            raise ValidationError({"detail": "Aucun délai à prolonger pour ce statut."})
        sc.save()
        journaliser("commande.prolongation", sc, request=request, motif=request.data["motif"], heures=heures)
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def rembourser(self, request, numero=None):
        from apps.paiements.services import rembourser

        sc = self._sc(request)
        montant = int(request.data.get("montant", 0))
        if montant <= 0 or montant > sc.total_ttc - sc.montant_rembourse:
            raise ValidationError({"montant": "Montant invalide."})
        rembourser(sc.commande, montant, request.data["motif"], sous_commande=sc, auteur=request.user,
                   moyen=request.data.get("moyen", "origine"), numero=request.data.get("numero", ""))
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=False, methods=["get"])
    def alertes(self, request):
        """ADM-CDE-07 : sous-commandes proches de l'échéance d'acceptation ou en retard d'expédition."""
        from datetime import timedelta

        from django.utils import timezone

        bientot = timezone.now() + timedelta(hours=4)
        return Response({
            "acceptation_proche": list(SousCommande.objects.filter(statut=S.PAYEE, echeance_acceptation__lt=bientot)
                                       .values("numero", "vendeur__nom_commercial", "echeance_acceptation")),
            "retard_expedition": list(SousCommande.objects.filter(statut=S.ACCEPTEE, date_expedition_promise__lt=timezone.localdate())
                                      .values("numero", "vendeur__nom_commercial", "date_expedition_promise")),
        })


class FactureAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """ADM-FAC-01..03 : registre des factures et avoirs, toutes émettrices."""

    queryset = Facture.objects.select_related("emetteur_vendeur", "sous_commande", "facture_origine")
    serializer_class = s.FactureAdminSerializer
    permission_classes = [RoleOperateur("comptable", lecture=("service_client",))]
    filterset_fields = ["type", "certification", "emetteur_vendeur"]
    search_fields = ["numero", "sous_commande__numero", "reference_client"]
    ordering_fields = ["emise_le", "total_ttc"]
