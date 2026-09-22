from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _
from .models import (
    User, Role, UserRole, Permission, RolePermission,
    Pays, FormeJuridique, RegimeFiscal, DivisionFiscale, Adresse, UserTVANumber,
)

# Personnalisation de l’admin pour le modèle User
@admin.register(User)
class UserAdmin(BaseUserAdmin):
    model = User
    list_display = ('email', 'first_name', 'last_name', 'is_staff', 'is_active')
    list_filter = ('is_staff', 'is_active', )
    search_fields = ('email', 'first_name', 'last_name')
    ordering = ('email',)
    filter_horizontal = ('groups', )  # si vous utilisez les groupes Django, sinon à adapter

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        (_('Informations personnelles'), {'fields': ('first_name', 'last_name')}),
        (_('Permissions'), {'fields': ('is_staff', 'is_active', 'is_superuser', 'user_permissions')}),
        (_('Dates importantes'), {'fields': ('last_login',)}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'last_name', 'password1', 'password2', 'is_staff', 'is_active')}
        ),
    )

# Admin pour le modèle Role
@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)

# Admin pour la liaison UserRole
@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'assigned_at')
    list_filter = ('role',)
    search_fields = ('user__email', 'role__name')

# Admin pour Permission
@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ('code', 'description')
    search_fields = ('code',)

# Admin pour RolePermission
@admin.register(RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    list_display = ('role', 'permission')
    list_filter = ('role',)
    search_fields = ('permission__code',)


@admin.register(Pays)
class PaysAdmin(admin.ModelAdmin):
    list_display = ('nom', 'code')
    search_fields = ('nom', 'code')


@admin.register(FormeJuridique)
class FormeJuridiqueAdmin(admin.ModelAdmin):
    list_display = ('nom',)
    search_fields = ('nom',)


@admin.register(RegimeFiscal)
class RegimeFiscalAdmin(admin.ModelAdmin):
    list_display = ('nom',)
    search_fields = ('nom',)


@admin.register(DivisionFiscale)
class DivisionFiscaleAdmin(admin.ModelAdmin):
    list_display = ('nom',)
    search_fields = ('nom',)


@admin.register(Adresse)
class AdresseAdmin(admin.ModelAdmin):
    list_display = ('nom_complet', 'utilisateur', 'utilisation', 'type_client', 'ville', 'pays')
    list_filter = ('utilisation', 'type_client', 'pays')
    search_fields = ('nom_complet', 'raison_sociale', 'utilisateur__email')
    autocomplete_fields = ['utilisateur', 'pays', 'forme_juridique', 'regime_fiscal', 'division_fiscale']


@admin.register(UserTVANumber)
class UserTVANumberAdmin(admin.ModelAdmin):
    list_display = ('numero_tva', 'utilisateur', 'created_at')
    search_fields = ('numero_tva', 'utilisateur__email')
