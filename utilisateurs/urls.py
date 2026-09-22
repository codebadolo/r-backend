from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    UserViewSet, RoleViewSet, UserRolesViewSet,
    PermissionViewSet, RolePermissionViewSet,
    LoginAPIView, LogoutAPIView, RegisterAPIView, user_profile,
    PaysViewSet, FormeJuridiqueViewSet, RegimeFiscalViewSet, DivisionFiscaleViewSet,
    AdresseViewSet, UserTVANumberViewSet,
)

router = DefaultRouter()
router.register(r'users', UserViewSet, basename='user')
router.register(r'roles', RoleViewSet, basename='role')
router.register(r'user-roles', UserRolesViewSet, basename='userrole')
router.register(r'permissions', PermissionViewSet, basename='permission')
router.register(r'role-permissions', RolePermissionViewSet, basename='rolepermission')
router.register(r'pays', PaysViewSet, basename='pays')
router.register(r'formejuridiques', FormeJuridiqueViewSet, basename='formejuridique')
router.register(r'regimefiscaux', RegimeFiscalViewSet, basename='regimefiscal')
router.register(r'divisionfiscales', DivisionFiscaleViewSet, basename='divisionfiscale')
router.register(r'adresses', AdresseViewSet, basename='adresse')
router.register(r'usertvanumbers', UserTVANumberViewSet, basename='usertvanumber')

urlpatterns = [
    path('login/', LoginAPIView.as_view(), name='login'),
    path('logout/', LogoutAPIView.as_view(), name='logout'),
    path('register/', RegisterAPIView.as_view(), name='register'),
    path('profile/', user_profile, name='user_profile'),

    # Inclusion automatic routes CRUD via router
    path('', include(router.urls)),
]
