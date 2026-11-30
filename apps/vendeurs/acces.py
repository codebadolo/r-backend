"""Accès à l'espace vendeur : un utilisateur n'agit que pour un vendeur dont il est membre (SEC-04)."""
from rest_framework.exceptions import PermissionDenied

from .models import MembreVendeur

# Rôles autorisés par rubrique (VPR-06)
ROLES_RUBRIQUE = {
    "catalogue": ("gerant", "catalogue"),
    "commandes": ("gerant", "commandes"),
    "finances": ("gerant", "comptabilite"),
    "boutique": ("gerant",),
    "equipe": ("gerant",),
    "lecture": ("gerant", "catalogue", "commandes", "comptabilite", "lecteur"),
}


def membre_courant(request):
    """Membre actif ; en-tête `X-Vendeur: <id>` si l'utilisateur appartient à plusieurs vendeurs."""
    if not request.user.is_authenticated:
        raise PermissionDenied("Connexion requise.")
    cache = getattr(request, "_membre_vendeur", None)
    if cache is not None:
        return cache
    qs = MembreVendeur.objects.filter(utilisateur=request.user, actif=True).select_related("vendeur")
    vendeur_id = request.headers.get("X-Vendeur")
    if vendeur_id:
        qs = qs.filter(vendeur_id=vendeur_id)
    membres = list(qs[:2])
    if not membres:
        raise PermissionDenied("Vous n'avez pas accès à un espace vendeur.")
    if len(membres) > 1:
        raise PermissionDenied("Précisez le vendeur avec l'en-tête X-Vendeur.")
    request._membre_vendeur = membres[0]
    return membres[0]


def vendeur_courant(request, rubrique="lecture", exiger_actif=False):
    membre = membre_courant(request)
    roles = ROLES_RUBRIQUE[rubrique if request.method not in ("GET", "HEAD", "OPTIONS") else "lecture"]
    if membre.role not in roles:
        raise PermissionDenied("Votre rôle dans l'équipe ne permet pas cette action.")
    if exiger_actif and membre.vendeur.statut not in membre.vendeur.STATUTS_VENTE:
        raise PermissionDenied("Votre compte vendeur n'est pas actif.")
    return membre.vendeur


class EspaceVendeurMixin:
    """À utiliser dans les vues de l'espace vendeur : définit `rubrique` et utilise `self.vendeur`."""

    rubrique = "lecture"
    exiger_vendeur_actif = False

    @property
    def vendeur(self):
        if getattr(self, "swagger_fake_view", False):
            return None  # génération du schéma OpenAPI
        return vendeur_courant(self.request, self.rubrique, self.exiger_vendeur_actif)
