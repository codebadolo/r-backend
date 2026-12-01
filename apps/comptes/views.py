from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import parametres
from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur
from apps.notifications.services import envoyer_direct, notifier

from . import serializers as s
from .backends import trouver_utilisateur
from .models import Adresse, CodeVerification, Consentement, Entreprise, MembreEntreprise, Utilisateur
from .telephone import normaliser_telephone


def _exposer_code():
    """Code rendu dans la réponse : serveur de développement, ou site de recette sans fournisseur SMS/e-mail."""
    return (settings.DEBUG and getattr(settings, "ROHSTORE_EXPOSER_CODE_DEV", False)) or getattr(settings, "ROHSTORE_CODES_RECETTE", False)


def _reponse_session(user, code=status.HTTP_200_OK, request=None):
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "utilisateur": s.UtilisateurSerializer(user, context={"request": request}).data},
                    status=code)


class DemandeCodeView(APIView):
    """Envoie un code à usage unique par SMS (téléphone) ou e-mail."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp"

    def post(self, request):
        ser = s.DemandeCodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        dest, but = ser.validated_data["destination"], ser.validated_data["but"]
        user = trouver_utilisateur(dest)
        # On ne révèle pas si le compte existe (sauf inscription, où le doublon est signalé à l'envoi du formulaire)
        if but != CodeVerification.But.INSCRIPTION and user is None:
            return Response({"detail": "Si ce contact est connu, un code a été envoyé."})
        minutes = parametres.get("otp_validite_minutes")
        _, code = CodeVerification.generer(dest, but, user, minutes)
        texte = f"Votre code RohStore : {code}. Valable {minutes} min. Ne le communiquez à personne."
        envoyer_direct("email" if "@" in dest else "sms", dest, texte, "code_verification", user)
        reponse = {"detail": "Si ce contact est connu, un code a été envoyé."}
        # Développement uniquement : aucun SMS réel n'est envoyé, le code est rendu pour pouvoir tester
        if _exposer_code():
            reponse["code_dev"] = code
        return Response(reponse)


class InscriptionView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = s.InscriptionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = ser.save()
        notifier("bienvenue", [user])
        return _reponse_session(user, status.HTTP_201_CREATED, request)


class ConnexionView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "connexion"

    def post(self, request):
        ser = s.ConnexionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ident = ser.validated_data["identifiant"]
        if ser.validated_data.get("code"):
            user = trouver_utilisateur(ident)
            dest = ident.strip().lower() if "@" in ident else normaliser_telephone(ident)
            if not user or not user.is_active or not CodeVerification.verifier(
                    dest, CodeVerification.But.CONNEXION, ser.validated_data["code"]):
                raise ValidationError({"detail": "Code invalide ou expiré."})
        else:
            user = authenticate(request, identifiant=ident, password=ser.validated_data["mot_de_passe"])
            if user is None:
                candidat = trouver_utilisateur(ident)
                if candidat and candidat.est_bloque():
                    raise ValidationError({"detail": "Compte temporairement bloqué après plusieurs échecs. Réessayez plus tard."})
                raise ValidationError({"detail": "Identifiant ou mot de passe incorrect."})
        if user.is_staff and settings.ROHSTORE_2FA_PERSONNEL:
            reponse = self._double_authentification(user, ser.validated_data)
            if reponse is not None:
                return reponse
        if user.is_staff:
            journaliser("connexion.personnel", user, auteur=user, request=None)
        return _reponse_session(user, request=request)

    @staticmethod
    def _double_authentification(user, donnees):
        """
        Personnel opérateur : mot de passe PUIS code à usage unique (e-mail, sinon SMS).
        1er appel (mot de passe seul) → 200 {double_authentification: true} et envoi du code ;
        2e appel (mot de passe + code_2fa) → session. La connexion par code seul est refusée au personnel.
        Renvoie None quand le second facteur est validé.
        """
        if donnees.get("code") and not donnees.get("mot_de_passe"):
            raise ValidationError({"detail": "Le personnel se connecte avec son mot de passe puis un code de vérification."})
        destination = user.email or user.telephone
        if not destination:
            raise ValidationError({"detail": "Aucun e-mail ni téléphone pour envoyer le code de vérification. Contactez un administrateur."})
        but = CodeVerification.But.ACTION_SENSIBLE
        if donnees.get("code_2fa"):
            if CodeVerification.verifier(destination, but, donnees["code_2fa"].strip()):
                return None
            raise ValidationError({"code_2fa": "Code de vérification invalide ou expiré."})
        minutes = parametres.get("otp_validite_minutes")
        _, code = CodeVerification.generer(destination, but, user, minutes)
        canal = "email" if "@" in destination else "sms"
        envoyer_direct(canal, destination, f"Code de connexion RohStore (personnel) : {code}. Valable {minutes} min.",
                       "code_verification", user)
        reponse = {"double_authentification": True, "canal": canal, "destination": _masquer(destination),
                   "detail": "Un code de vérification vient de vous être envoyé."}
        if _exposer_code():
            reponse["code_dev"] = code
        return Response(reponse)


def _masquer(destination):
    """a***@rohstore.bf / +226 70 ** ** 12 : indique où le code est parti sans le révéler entièrement."""
    if "@" in destination:
        nom, domaine = destination.split("@", 1)
        return f"{nom[:1]}***@{domaine}"
    return f"{destination[:-6]}****{destination[-2:]}"


class DeconnexionView(APIView):
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({"detail": "Déconnexion réussie."})


class ReinitialisationMotDePasseView(APIView):
    """CPT-05 : réinitialisation par code (valable 15 min)."""

    permission_classes = [AllowAny]

    def post(self, request):
        ser = s.ReinitialisationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ident = ser.validated_data["identifiant"]
        user = trouver_utilisateur(ident)
        dest = ident.strip().lower() if "@" in ident else normaliser_telephone(ident)
        if not user or not CodeVerification.verifier(dest, CodeVerification.But.REINITIALISATION, ser.validated_data["code"]):
            raise ValidationError({"code": "Code invalide ou expiré."})
        from django.contrib.auth import password_validation

        password_validation.validate_password(ser.validated_data["nouveau"], user)
        user.set_password(ser.validated_data["nouveau"])
        user.bloque_jusqu_au = None
        user.save()
        Token.objects.filter(user=user).delete()
        return Response({"detail": "Mot de passe modifié. Vous pouvez vous connecter."})


class MoiViewSet(viewsets.GenericViewSet):
    """Espace « Mon compte » (CPT-07 à CPT-13)."""

    serializer_class = s.UtilisateurSerializer

    def get_object(self):
        return self.request.user

    def list(self, request):
        return Response(self.get_serializer(request.user).data)

    @action(detail=False, methods=["patch"])
    def modifier(self, request):
        ser = self.get_serializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)

    @action(detail=False, methods=["post"], url_path="mot-de-passe", serializer_class=s.ChangementMotDePasseSerializer)
    def mot_de_passe(self, request):
        ser = s.ChangementMotDePasseSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        request.user.set_password(ser.validated_data["nouveau"])
        request.user.save()
        Token.objects.filter(user=request.user).delete()
        return _reponse_session(request.user, request=request)

    @action(detail=False, methods=["post"], url_path="changer-contact", serializer_class=s.ChangementContactSerializer)
    def changer_contact(self, request):
        ser = s.ChangementContactSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = request.user
        if ser.validated_data.get("telephone"):
            dest = normaliser_telephone(ser.validated_data["telephone"])
            if Utilisateur.objects.filter(telephone=dest).exclude(pk=user.pk).exists():
                raise ValidationError({"telephone": "Ce numéro est déjà utilisé."})
        else:
            dest = ser.validated_data["email"].lower()
            if Utilisateur.objects.filter(email__iexact=dest).exclude(pk=user.pk).exists():
                raise ValidationError({"email": "Cet e-mail est déjà utilisé."})
        if not CodeVerification.verifier(dest, CodeVerification.But.CHANGEMENT_CONTACT, ser.validated_data["code"]):
            raise ValidationError({"code": "Code invalide ou expiré."})
        if "@" in dest:
            user.email, user.email_verifie = dest, True
        else:
            user.telephone, user.telephone_verifie = dest, True
        user.save()
        journaliser("compte.changement_contact", user, auteur=user)
        return Response(s.UtilisateurSerializer(user, context={"request": request}).data)

    @action(detail=False, methods=["get"])
    def donnees(self, request):
        """CPT-13 : téléchargement de ses données."""
        user = request.user
        return Response({
            "profil": s.UtilisateurSerializer(user, context={"request": request}).data,
            "adresses": s.AdresseSerializer(user.adresses.all(), many=True, context={"request": request}).data,
            "consentements": s.ConsentementSerializer(user.consentements.all(), many=True).data,
            "commandes": list(user.commandes.values("numero", "cree_le", "total_ttc")),
        })


class ConsentementViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = s.ConsentementSerializer
    pagination_class = None

    def get_queryset(self):
        return Consentement.objects.filter(utilisateur=self.request.user)

    @action(detail=False, methods=["post"])
    def definir(self, request):
        ser = s.ConsentementEntreeSerializer(data=request.data, many=True)
        ser.is_valid(raise_exception=True)
        for c in ser.validated_data:
            Consentement.objects.update_or_create(
                utilisateur=request.user, finalite=c["finalite"], canal=c["canal"], defaults={"accorde": c["accorde"]})
        return Response(s.ConsentementSerializer(self.get_queryset(), many=True).data)


class AdresseViewSet(viewsets.ModelViewSet):
    """CPT-09 : carnet d'adresses (uniquement les siennes)."""

    serializer_class = s.AdresseSerializer
    filterset_fields = ["type", "entreprise"]
    pagination_class = None

    def get_queryset(self):
        return Adresse.objects.filter(utilisateur=self.request.user).select_related("ville", "quartier")

    def _defaut_unique(self, adresse):
        if adresse.par_defaut:
            self.get_queryset().filter(type=adresse.type).exclude(pk=adresse.pk).update(par_defaut=False)

    def perform_create(self, serializer):
        self._defaut_unique(serializer.save(utilisateur=self.request.user))

    def perform_update(self, serializer):
        self._defaut_unique(serializer.save())


class EntrepriseViewSet(viewsets.ModelViewSet):
    """CPT-02, CPT-14, CPT-15 : entreprises dont l'utilisateur est membre."""

    serializer_class = s.EntrepriseSerializer

    def get_queryset(self):
        return Entreprise.objects.filter(membres__utilisateur=self.request.user, membres__actif=True).distinct()

    def _exiger_admin(self, entreprise):
        if not entreprise.membres.filter(utilisateur=self.request.user, role=MembreEntreprise.Role.ADMIN, actif=True).exists():
            raise PermissionDenied("Réservé à l'administrateur du compte entreprise.")

    @transaction.atomic
    def perform_create(self, serializer):
        entreprise = serializer.save()
        MembreEntreprise.objects.create(entreprise=entreprise, utilisateur=self.request.user, role=MembreEntreprise.Role.ADMIN)

    def perform_update(self, serializer):
        self._exiger_admin(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        raise PermissionDenied("La fermeture d'un compte entreprise passe par le service client.")

    @action(detail=True, methods=["get", "post"], serializer_class=s.MembreEntrepriseSerializer)
    def membres(self, request, pk=None):
        entreprise = self.get_object()
        if request.method == "GET":
            return Response(s.MembreEntrepriseSerializer(entreprise.membres.select_related("utilisateur"), many=True).data)
        self._exiger_admin(entreprise)
        ser = s.MembreEntrepriseSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        invite = trouver_utilisateur(ser.validated_data.pop("identifiant", ""))
        if invite is None:
            raise ValidationError({"identifiant": "Aucun compte avec ce contact. L'invité doit d'abord créer son compte."})
        membre, _ = MembreEntreprise.objects.update_or_create(
            entreprise=entreprise, utilisateur=invite, defaults=ser.validated_data)
        return Response(s.MembreEntrepriseSerializer(membre).data, status=status.HTTP_201_CREATED)


class UtilisateurAdminViewSet(viewsets.ModelViewSet):
    """ADM-USR-01/03 : comptes acheteurs et personnel."""

    queryset = Utilisateur.objects.all().prefetch_related("groups").order_by("-date_joined")
    serializer_class = s.UtilisateurAdminSerializer
    permission_classes = [RoleOperateur("admin", lecture=("service_client", "gestionnaire_vendeurs"))]
    filterset_fields = ["is_active", "is_staff"]
    search_fields = ["email", "telephone", "prenom", "nom"]

    def perform_update(self, serializer):
        avant = {"is_active": serializer.instance.is_active, "is_staff": serializer.instance.is_staff}
        user = serializer.save()
        journaliser("utilisateur.modification", user, request=self.request, avant=avant,
                    apres={"is_active": user.is_active, "is_staff": user.is_staff,
                           "roles": list(user.groups.values_list("name", flat=True))})

    def perform_destroy(self, instance):
        raise PermissionDenied("Désactivez le compte au lieu de le supprimer (conservation légale).")

    @action(detail=True, methods=["post"], url_path="envoyer-reinitialisation")
    def envoyer_reinitialisation(self, request, pk=None):
        """Envoi d'un code de réinitialisation ; jamais de mot de passe affiché."""
        user = self.get_object()
        dest = user.telephone or user.email
        _, code = CodeVerification.generer(dest, CodeVerification.But.REINITIALISATION, user,
                                           parametres.get("otp_validite_minutes"))
        envoyer_direct("sms" if user.telephone else "email", dest,
                       f"Code de réinitialisation RohStore : {code}", "code_verification", user)
        journaliser("utilisateur.reinitialisation_envoyee", user, request=request)
        return Response({"detail": "Code de réinitialisation envoyé."})


class EntrepriseAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                             viewsets.GenericViewSet):
    """ADM-USR-02 : comptes entreprise (badge « Entreprise vérifiée », paiement à terme, encours, référent)."""

    serializer_class = s.EntrepriseAdminSerializer
    permission_classes = [RoleOperateur("admin", "commercial", lecture=("service_client", "comptable"))]
    filterset_fields = ["verifiee", "secteur", "paiement_a_terme", "commercial_referent"]
    search_fields = ["raison_sociale", "rccm", "ifu", "email"]
    http_method_names = ["get", "patch"]

    def get_queryset(self):
        from django.db.models import Count

        return (Entreprise.objects.select_related("ville", "commercial_referent")
                .annotate(nb_commandes=Count("commandes", distinct=True)).order_by("raison_sociale"))

    def perform_update(self, serializer):
        avant = {k: getattr(serializer.instance, k) for k in ("verifiee", "paiement_a_terme", "plafond_encours")}
        e = serializer.save()
        journaliser("entreprise.conditions", e, request=self.request, avant=avant,
                    apres={k: getattr(e, k) for k in avant})


class PersonnelAnnuaireView(APIView):
    """Annuaire du personnel actif (contrôleur d'une saisie, référent…) : identité et rôles seulement."""

    def get(self, request):
        from apps.core.permissions import est_personnel

        if not est_personnel(request.user):
            raise PermissionDenied("Réservé au personnel RohStore.")
        qs = Utilisateur.objects.filter(is_staff=True, is_active=True).prefetch_related("groups").order_by("prenom", "nom")
        return Response([{"id": u.id, "prenom": u.prenom, "nom": u.nom, "email": u.email,
                          "roles": sorted(g.name for g in u.groups.all())} for u in qs])
