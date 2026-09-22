from django.shortcuts import render

# Create your views here.
from rest_framework import viewsets, permissions
from .models import (
    User, Role, UserRole, Permission, RolePermission,
    Pays, FormeJuridique, RegimeFiscal, DivisionFiscale, Adresse, UserTVANumber,
)
from .serializers import (
    UserSerializer, RoleSerializer, UserRoleSerializer, PermissionSerializer, RolePermissionSerializer,
    PaysSerializer, FormeJuridiqueSerializer, RegimeFiscalSerializer, DivisionFiscaleSerializer,
    AdresseSerializer, UserTVANumberSerializer, RegisterSerializer,
)

# users/views.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.authtoken.models import Token
from .serializers import LoginSerializer
from rest_framework.permissions import AllowAny
class LoginAPIView(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']

        # Création ou récupération du token
        token, created = Token.objects.get_or_create(user=user)

        # Renvoyer token et infos utilisateur (ex: rôles)
        roles = user.user_roles.values_list('role__name', flat=True)
        return Response({
            'token': token.key,
            'user': {
                'id': user.id,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'is_staff': user.is_staff,
                'roles': list(roles),
            }
        })

# users/views.py
from rest_framework.permissions import IsAuthenticated
from rest_framework.authtoken.models import Token

from rest_framework.decorators import api_view, permission_classes
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_profile(request):
    user = request.user
    roles = user.user_roles.values_list('role__name', flat=True)
    data = {
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'roles': list(roles),
    }
    return Response(data)
class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Supprime le token pour déconnecter l’utilisateur
        Token.objects.filter(user=request.user).delete()
        return Response({"detail": "Déconnexion réussie"}, status=status.HTTP_200_OK)


class RegisterAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = User.objects.create_user(
            email=data['email'],
            password=data['password'],
            first_name=data['first_name'],
            last_name=data['last_name'],
        )

        client_role, _ = Role.objects.get_or_create(
            name='Client Standard', defaults={'description': 'Client classique'}
        )
        UserRole.objects.get_or_create(user=user, role=client_role)

        token, _ = Token.objects.get_or_create(user=user)
        return Response({
            'token': token.key,
            'user': {
                'id': user.id,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'is_staff': user.is_staff,
                'roles': [client_role.name],
            }
        }, status=status.HTTP_201_CREATED)
from django.db.models import Prefetch
from rest_framework.decorators import action
class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().prefetch_related(
        Prefetch('user_roles', queryset=UserRole.objects.select_related('role'))
    )
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    @action(detail=True, methods=['get'], url_path='roles')
    def roles(self, request, pk=None):
        user = self.get_object()
        roles = user.user_roles.all().select_related('role')
        serialized_roles = RoleSerializer([ur.role for ur in roles], many=True)
        return Response(serialized_roles.data)
    @action(detail=False, methods=['get', 'patch'], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        user = request.user

        if request.method == 'GET':
            serializer = self.get_serializer(user)
            return Response(serializer.data)

        elif request.method == 'PATCH':
            serializer = self.get_serializer(user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

class RoleViewSet(viewsets.ModelViewSet):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [permissions.IsAuthenticated]

class UserRolesViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RoleSerializer

    def get_queryset(self):
        user_id = self.kwargs['id']
        return Role.objects.filter(role_users__user__id=user_id)




class PermissionViewSet(viewsets.ModelViewSet):
    queryset = Permission.objects.all()
    serializer_class = PermissionSerializer
    permission_classes = [permissions.IsAuthenticated]

class RolePermissionViewSet(viewsets.ModelViewSet):
    queryset = RolePermission.objects.all()
    serializer_class = RolePermissionSerializer
    permission_classes = [permissions.IsAuthenticated]


# --- Adresses / référentiels B2B ---

class PaysViewSet(viewsets.ModelViewSet):
    queryset = Pays.objects.all().order_by('nom')
    serializer_class = PaysSerializer
    permission_classes = [permissions.IsAuthenticated]


class FormeJuridiqueViewSet(viewsets.ModelViewSet):
    queryset = FormeJuridique.objects.all().order_by('nom')
    serializer_class = FormeJuridiqueSerializer
    permission_classes = [permissions.IsAuthenticated]


class RegimeFiscalViewSet(viewsets.ModelViewSet):
    queryset = RegimeFiscal.objects.all().order_by('nom')
    serializer_class = RegimeFiscalSerializer
    permission_classes = [permissions.IsAuthenticated]


class DivisionFiscaleViewSet(viewsets.ModelViewSet):
    queryset = DivisionFiscale.objects.all().order_by('nom')
    serializer_class = DivisionFiscaleSerializer
    permission_classes = [permissions.IsAuthenticated]


class AdresseViewSet(viewsets.ModelViewSet):
    serializer_class = AdresseSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Adresse.objects.all().select_related(
            'utilisateur', 'pays', 'forme_juridique', 'regime_fiscal', 'division_fiscale'
        )
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(utilisateur=self.request.user)

    def perform_create(self, serializer):
        serializer.save(utilisateur=self.request.user)


class UserTVANumberViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = UserTVANumberSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = UserTVANumber.objects.all()
        utilisateur_id = self.request.query_params.get('utilisateur')
        if utilisateur_id:
            queryset = queryset.filter(utilisateur_id=utilisateur_id)
        return queryset
