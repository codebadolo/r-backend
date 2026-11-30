from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from unfold.admin import ModelAdmin, TabularInline
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import Adresse, Consentement, Entreprise, MembreEntreprise, Utilisateur


class FormulaireCreation(UserCreationForm):
    class Meta:
        model = Utilisateur
        fields = ("email", "telephone", "prenom", "nom")


class FormulaireModification(UserChangeForm):
    class Meta:
        model = Utilisateur
        fields = "__all__"


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin, ModelAdmin):
    form = FormulaireModification
    add_form = FormulaireCreation
    change_password_form = AdminPasswordChangeForm
    ordering = ("-date_joined",)
    list_display = ("email", "telephone", "prenom", "nom", "is_staff", "is_active", "date_joined")
    list_filter = ("is_staff", "is_active", "groups")
    search_fields = ("email", "telephone", "prenom", "nom")
    readonly_fields = ("date_joined", "last_login")
    fieldsets = (
        (None, {"fields": ("email", "telephone", "password")}),
        ("Identité", {"fields": ("prenom", "nom", "photo", "affichage_prix")}),
        ("Vérifications", {"fields": ("telephone_verifie", "email_verifie", "echecs_connexion", "bloque_jusqu_au")}),
        ("Droits", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Dates", {"fields": ("date_joined", "last_login")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "telephone", "prenom", "nom", "password1", "password2")}),)
    filter_horizontal = ("groups",)


class MembreInline(TabularInline):
    model = MembreEntreprise
    extra = 0
    autocomplete_fields = ["utilisateur"]


@admin.register(Entreprise)
class EntrepriseAdmin(ModelAdmin):
    list_display = ("raison_sociale", "secteur", "ifu", "rccm", "verifiee", "paiement_a_terme")
    list_filter = ("verifiee", "secteur", "paiement_a_terme")
    search_fields = ("raison_sociale", "ifu", "rccm")
    inlines = [MembreInline]


@admin.register(Adresse)
class AdresseAdmin(ModelAdmin):
    list_display = ("destinataire", "utilisateur", "type", "ville", "telephone", "par_defaut")
    list_filter = ("type", "ville")
    search_fields = ("destinataire", "telephone", "utilisateur__email")
    autocomplete_fields = ["utilisateur"]


admin.site.register(Consentement, ModelAdmin)
