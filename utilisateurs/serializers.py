from rest_framework import serializers
from .models import (
    User, Role, UserRole, Permission, RolePermission,
    Pays, FormeJuridique, RegimeFiscal, DivisionFiscale, Adresse, UserTVANumber,
)

# users/serializers.py
from django.contrib.auth import authenticate
from rest_framework import serializers

class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(email=data['email'], password=data['password'])
        if user and user.is_active:
            data['user'] = user
            return data
        raise serializers.ValidationError("Email ou mot de passe incorrect")

class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("Un compte existe déjà avec cet email.")
        return value


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ['id', 'name', 'description']
class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'is_active', 'is_staff', 'date_joined', 'roles']

    def get_roles(self, obj):
        return RoleSerializer([ur.role for ur in obj.user_roles.all()], many=True).data



class UserRoleSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    role = RoleSerializer(read_only=True)  # décommenté ici
    user_id = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), source='user', write_only=True)
    role_id = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), source='role', write_only=True)  # Ajoutez role_id

    class Meta:
        model = UserRole
        fields = ['id', 'user', 'role', 'assigned_at', 'user_id', 'role_id']


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ['id', 'code', 'description']

class RolePermissionSerializer(serializers.ModelSerializer):
    role = RoleSerializer(read_only=True)
    permission = PermissionSerializer(read_only=True)
    role_id = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), source='role', write_only=True)
    permission_id = serializers.PrimaryKeyRelatedField(queryset=Permission.objects.all(), source='permission', write_only=True)

    class Meta:
        model = RolePermission
        fields = ['id', 'role', 'permission', 'role_id', 'permission_id']


# --- Adresses / référentiels B2B ---

class PaysSerializer(serializers.ModelSerializer):
    class Meta:
        model = Pays
        fields = ['id', 'nom', 'code']


class FormeJuridiqueSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormeJuridique
        fields = ['id', 'nom']


class RegimeFiscalSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegimeFiscal
        fields = ['id', 'nom']


class DivisionFiscaleSerializer(serializers.ModelSerializer):
    class Meta:
        model = DivisionFiscale
        fields = ['id', 'nom']


class UserTVANumberSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserTVANumber
        fields = ['id', 'utilisateur', 'numero_tva', 'created_at']


class AdresseSerializer(serializers.ModelSerializer):
    utilisateur = serializers.PrimaryKeyRelatedField(read_only=True)
    pays = PaysSerializer(read_only=True)
    pays_id = serializers.PrimaryKeyRelatedField(
        queryset=Pays.objects.all(), source='pays', write_only=True, required=False, allow_null=True)
    forme_juridique = FormeJuridiqueSerializer(read_only=True)
    forme_juridique_id = serializers.PrimaryKeyRelatedField(
        queryset=FormeJuridique.objects.all(), source='forme_juridique', write_only=True, required=False, allow_null=True)
    regime_fiscal = RegimeFiscalSerializer(read_only=True)
    regime_fiscal_id = serializers.PrimaryKeyRelatedField(
        queryset=RegimeFiscal.objects.all(), source='regime_fiscal', write_only=True, required=False, allow_null=True)
    division_fiscale = DivisionFiscaleSerializer(read_only=True)
    division_fiscale_id = serializers.PrimaryKeyRelatedField(
        queryset=DivisionFiscale.objects.all(), source='division_fiscale', write_only=True, required=False, allow_null=True)
    numero_tva = serializers.SerializerMethodField()

    class Meta:
        model = Adresse
        fields = [
            'id', 'utilisateur', 'utilisation', 'type_client', 'nom_complet', 'telephone',
            'raison_sociale', 'rccm', 'ifu',
            'forme_juridique', 'forme_juridique_id',
            'regime_fiscal', 'regime_fiscal_id',
            'division_fiscale', 'division_fiscale_id',
            'rue', 'numero', 'ville', 'code_postal',
            'pays', 'pays_id',
            'livraison_identique_facturation', 'numero_tva',
            'created_at', 'updated_at',
        ]

    def get_numero_tva(self, obj):
        tva = obj.utilisateur.tva_numbers.first()
        return {'numero_tva': tva.numero_tva} if tva else None
