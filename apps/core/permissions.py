"""
Cloisonnement et droits (SEC-04, ADM-USR-04, annexe A du CDC).

- Personnel opérateur : rôles = groupes Django (noms dans ROLES_OPERATEUR).
- Vendeurs : rôle dans l'équipe du vendeur (vendeurs.MembreVendeur).
- Acheteurs : uniquement leurs propres données (filtrage des querysets).
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

ROLES_OPERATEUR = {
    "admin": "Administrateur",
    "gestionnaire_vendeurs": "Gestionnaire vendeurs",
    "catalogue": "Gestionnaire catalogue",
    "moderateur": "Modérateur",
    "service_client": "Service client",
    "comptable": "Comptable",
    "logistique": "Logistique",
    "marketing": "Marketing",
    "commercial": "Commercial",
    "lecture": "Lecture seule",
}


def roles_de(user):
    if not user or not user.is_authenticated or not user.is_staff:
        return set()
    if not hasattr(user, "_roles_operateur"):
        user._roles_operateur = set(user.groups.values_list("name", flat=True))
    return user._roles_operateur


def a_role(user, *roles):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    r = roles_de(user)
    return "admin" in r or bool(r.intersection(roles))


def est_personnel(user):
    return bool(user and user.is_authenticated and user.is_staff)


def RoleOperateur(*roles, lecture=()):
    """Écriture réservée aux `roles` ; lecture aux `roles` + `lecture`."""

    class _Permission(BasePermission):
        message = "Action réservée au personnel habilité."

        def has_permission(self, request, view):
            if request.method in SAFE_METHODS:
                # ADM-USR-04 : le rôle « Lecture seule » consulte toutes les rubriques du back-office
                return a_role(request.user, *roles, *lecture, "lecture")
            return a_role(request.user, *roles)

    _Permission.__name__ = "RoleOperateur_" + "_".join(roles)
    return _Permission


class AdministrateurSeul(BasePermission):
    """Réservé à l'Administrateur, y compris en lecture (ex. journal d'audit, ADM-USR-06)."""

    message = "Rubrique réservée à l'administrateur."

    def has_permission(self, request, view):
        return a_role(request.user)


class EstPersonnel(BasePermission):
    def has_permission(self, request, view):
        return est_personnel(request.user)


class LecturePublique(BasePermission):
    """Lecture ouverte à tous (boutique publique), écriture interdite."""

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS


def LecturePubliqueEcriture(*roles):
    """Lecture publique ; écriture réservée aux rôles opérateur donnés."""

    class _Permission(BasePermission):
        def has_permission(self, request, view):
            if request.method in SAFE_METHODS:
                return True
            return a_role(request.user, *roles)

    _Permission.__name__ = "LecturePubliqueEcriture_" + "_".join(roles)
    return _Permission
