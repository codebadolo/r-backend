from django.contrib.auth import password_validation
from django.contrib.auth.models import Group
from rest_framework import serializers

from apps.core.permissions import ROLES_OPERATEUR

from .models import Adresse, CodeVerification, Consentement, Entreprise, MembreEntreprise, Utilisateur
from .telephone import normaliser_telephone


class UtilisateurSerializer(serializers.ModelSerializer):
    """Profil vu par son titulaire : les champs de droits sont en lecture seule."""

    entreprises = serializers.SerializerMethodField()
    vendeurs = serializers.SerializerMethodField()
    roles_operateur = serializers.SerializerMethodField()

    class Meta:
        model = Utilisateur
        fields = [
            "id", "email", "telephone", "prenom", "nom", "photo", "telephone_verifie", "email_verifie",
            "affichage_prix", "is_staff", "is_superuser", "date_joined", "entreprises", "vendeurs", "roles_operateur",
        ]
        read_only_fields = [
            "email", "telephone", "telephone_verifie", "email_verifie", "is_staff", "is_superuser", "date_joined",
        ]

    def get_entreprises(self, obj):
        return [
            {"id": m.entreprise_id, "raison_sociale": m.entreprise.raison_sociale, "role": m.role}
            for m in obj.entreprises.filter(actif=True).select_related("entreprise")
        ]

    def get_vendeurs(self, obj):
        return [
            {"id": m.vendeur_id, "slug": m.vendeur.slug, "nom": m.vendeur.nom_commercial, "role": m.role,
             "statut": m.vendeur.statut}
            for m in obj.membres_vendeur.filter(actif=True).select_related("vendeur")
        ]

    def get_roles_operateur(self, obj):
        return sorted(obj.groups.values_list("name", flat=True)) if obj.is_staff else []


class DemandeCodeSerializer(serializers.Serializer):
    destination = serializers.CharField(help_text="Téléphone ou e-mail")
    but = serializers.ChoiceField(choices=CodeVerification.But.choices)

    def validate_destination(self, v):
        return v.strip().lower() if "@" in v else normaliser_telephone(v)


class ConsentementEntreeSerializer(serializers.Serializer):
    finalite = serializers.ChoiceField(choices=Consentement.Finalite.choices)
    canal = serializers.ChoiceField(choices=Consentement.Canal.choices)
    accorde = serializers.BooleanField()


class InscriptionSerializer(serializers.Serializer):
    """CPT-01 : téléphone vérifié par code SMS ; e-mail facultatif ; consentements non pré-cochés."""

    prenom = serializers.CharField(max_length=150)
    nom = serializers.CharField(max_length=150)
    telephone = serializers.CharField()
    code = serializers.CharField(write_only=True, help_text="Code SMS reçu (but=inscription)")
    email = serializers.EmailField(required=False, allow_blank=True)
    mot_de_passe = serializers.CharField(write_only=True)
    consentements = ConsentementEntreeSerializer(many=True, required=False)

    def validate_telephone(self, v):
        v = normaliser_telephone(v)
        if Utilisateur.objects.filter(telephone=v).exists():
            raise serializers.ValidationError("Ce numéro est déjà rattaché à un compte.")
        return v

    def validate_email(self, v):
        v = (v or "").lower() or None
        if v and Utilisateur.objects.filter(email__iexact=v).exists():
            raise serializers.ValidationError("Un compte existe déjà avec cet e-mail.")
        return v

    def validate(self, data):
        password_validation.validate_password(
            data["mot_de_passe"], Utilisateur(prenom=data["prenom"], nom=data["nom"], email=data.get("email")))
        if not CodeVerification.verifier(data["telephone"], CodeVerification.But.INSCRIPTION, data["code"]):
            raise serializers.ValidationError({"code": "Code invalide ou expiré."})
        return data

    def create(self, data):
        user = Utilisateur.objects.create_user(
            email=data.get("email"), telephone=data["telephone"], password=data["mot_de_passe"],
            prenom=data["prenom"], nom=data["nom"], telephone_verifie=True,
        )
        for c in data.get("consentements", []):
            Consentement.objects.create(utilisateur=user, **c)
        return user


class ConnexionSerializer(serializers.Serializer):
    identifiant = serializers.CharField(help_text="E-mail ou téléphone")
    mot_de_passe = serializers.CharField(required=False, write_only=True)
    code = serializers.CharField(required=False, write_only=True, help_text="Code à usage unique (sans mot de passe)")
    code_2fa = serializers.CharField(required=False, write_only=True,
                                     help_text="Personnel : second facteur reçu après le mot de passe (SEC)")

    def validate(self, data):
        if not data.get("mot_de_passe") and not data.get("code"):
            raise serializers.ValidationError("Mot de passe ou code requis.")
        return data


class ChangementMotDePasseSerializer(serializers.Serializer):
    ancien = serializers.CharField(write_only=True)
    nouveau = serializers.CharField(write_only=True)

    def validate(self, data):
        user = self.context["request"].user
        if not user.check_password(data["ancien"]):
            raise serializers.ValidationError({"ancien": "Mot de passe actuel incorrect."})
        password_validation.validate_password(data["nouveau"], user)
        return data


class ReinitialisationSerializer(serializers.Serializer):
    identifiant = serializers.CharField()
    code = serializers.CharField()
    nouveau = serializers.CharField(write_only=True)


class ChangementContactSerializer(serializers.Serializer):
    """CPT-06 : nouveau contact vérifié par code."""

    telephone = serializers.CharField(required=False)
    email = serializers.EmailField(required=False)
    code = serializers.CharField()

    def validate(self, data):
        if bool(data.get("telephone")) == bool(data.get("email")):
            raise serializers.ValidationError("Indiquez soit un téléphone, soit un e-mail.")
        return data


class ConsentementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Consentement
        fields = ["id", "finalite", "canal", "accorde", "modifie_le"]


class AdresseSerializer(serializers.ModelSerializer):
    ville_nom = serializers.CharField(source="ville.nom", read_only=True)

    class Meta:
        model = Adresse
        fields = [
            "id", "type", "libelle", "destinataire", "telephone", "telephone_secondaire", "ville", "ville_nom",
            "quartier", "quartier_libre", "repere", "rue", "numero", "latitude", "longitude", "consignes",
            "par_defaut", "entreprise", "cree_le", "modifie_le",
        ]

    def validate_entreprise(self, entreprise):
        user = self.context["request"].user
        if entreprise and not entreprise.membres.filter(utilisateur=user, actif=True).exists():
            raise serializers.ValidationError("Vous n'êtes pas membre de cette entreprise.")
        return entreprise

    def validate(self, data):
        quartier = data.get("quartier")
        ville = data.get("ville") or getattr(self.instance, "ville", None)
        if quartier and ville and quartier.ville_id != ville.id:
            raise serializers.ValidationError({"quartier": "Ce quartier n'appartient pas à la ville choisie."})
        return data


class EntrepriseSerializer(serializers.ModelSerializer):
    mon_role = serializers.SerializerMethodField()

    class Meta:
        model = Entreprise
        fields = [
            "id", "raison_sociale", "forme_juridique", "secteur", "rccm", "ifu", "regime_fiscal",
            "division_fiscale", "adresse_siege", "ville", "telephone", "email", "piece_rccm", "piece_ifu",
            "verifiee", "seuil_approbation", "paiement_a_terme", "plafond_encours", "mon_role", "cree_le",
        ]
        read_only_fields = ["verifiee", "paiement_a_terme", "plafond_encours"]

    def get_mon_role(self, obj):
        user = self.context["request"].user
        m = obj.membres.filter(utilisateur=user).first()
        return m.role if m else None


class MembreEntrepriseSerializer(serializers.ModelSerializer):
    utilisateur_nom = serializers.CharField(source="utilisateur.nom_complet", read_only=True)
    identifiant = serializers.CharField(write_only=True, required=False, help_text="E-mail ou téléphone de l'invité")

    class Meta:
        model = MembreEntreprise
        fields = ["id", "utilisateur", "utilisateur_nom", "identifiant", "role", "actif", "plafond_mensuel"]
        read_only_fields = ["utilisateur"]


class UtilisateurAdminSerializer(serializers.ModelSerializer):
    """ADM-USR-01/03 : le personnel ne voit ni ne fixe jamais de mot de passe."""

    roles_operateur = serializers.ListField(
        child=serializers.ChoiceField(choices=list(ROLES_OPERATEUR)), required=False, write_only=True)
    roles = serializers.SerializerMethodField()

    class Meta:
        model = Utilisateur
        fields = [
            "id", "email", "telephone", "prenom", "nom", "is_active", "is_staff", "telephone_verifie",
            "email_verifie", "date_joined", "last_login", "roles", "roles_operateur",
        ]
        read_only_fields = ["date_joined", "last_login"]

    def get_roles(self, obj):
        return sorted(obj.groups.values_list("name", flat=True))

    def _appliquer_roles(self, user, roles):
        if roles is None:
            return
        groupes = [Group.objects.get_or_create(name=r)[0] for r in roles]
        user.groups.set(groupes)

    def create(self, data):
        roles = data.pop("roles_operateur", None)
        user = Utilisateur.objects.create_user(password=None, **data)
        user.set_unusable_password()
        user.save()
        self._appliquer_roles(user, roles)
        return user

    def update(self, instance, data):
        roles = data.pop("roles_operateur", None)
        instance = super().update(instance, data)
        self._appliquer_roles(instance, roles)
        return instance


class EntrepriseAdminSerializer(serializers.ModelSerializer):
    """ADM-USR-02 : membres, conditions particulières, commercial référent, badge vérifié."""

    membres = serializers.SerializerMethodField()
    ville_nom = serializers.CharField(source="ville.nom", default=None, read_only=True)
    commercial_referent_nom = serializers.CharField(source="commercial_referent.nom_complet", default=None, read_only=True)
    nb_commandes = serializers.IntegerField(read_only=True)

    class Meta:
        model = Entreprise
        fields = ["id", "raison_sociale", "secteur", "rccm", "ifu", "adresse_siege", "ville", "ville_nom", "telephone",
                  "email", "verifiee", "seuil_approbation", "paiement_a_terme", "plafond_encours", "commercial_referent",
                  "commercial_referent_nom", "membres", "nb_commandes", "cree_le"]
        read_only_fields = ["raison_sociale", "secteur", "rccm", "ifu", "adresse_siege", "ville", "telephone", "email",
                            "seuil_approbation", "cree_le"]

    def get_membres(self, obj):
        return [{"id": m.id, "nom": m.utilisateur.nom_complet, "email": m.utilisateur.email, "role": m.role, "actif": m.actif}
                for m in obj.membres.select_related("utilisateur")]
