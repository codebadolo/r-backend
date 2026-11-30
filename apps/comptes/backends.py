from datetime import timedelta

from django.contrib.auth.backends import ModelBackend
from django.utils import timezone

from apps.core import parametres

from .models import Utilisateur
from .telephone import normaliser_telephone


def trouver_utilisateur(identifiant):
    if not identifiant:
        return None
    identifiant = identifiant.strip()
    if "@" in identifiant:
        return Utilisateur.objects.filter(email__iexact=identifiant).first()
    return Utilisateur.objects.filter(telephone=normaliser_telephone(identifiant)).first()


class EmailOuTelephoneBackend(ModelBackend):
    """CPT-03 : connexion par e-mail ou téléphone ; SEC-02 : blocage après N échecs."""

    def authenticate(self, request, username=None, password=None, identifiant=None, **kwargs):
        identifiant = identifiant or username or kwargs.get("email")
        user = trouver_utilisateur(identifiant)
        if user is None:
            Utilisateur().set_password(password)  # temps constant
            return None
        if user.est_bloque():
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            if user.echecs_connexion:
                user.echecs_connexion = 0
                user.save(update_fields=["echecs_connexion"])
            return user
        user.echecs_connexion += 1
        champs = ["echecs_connexion"]
        if user.echecs_connexion >= parametres.get("connexion_max_echecs"):
            user.bloque_jusqu_au = timezone.now() + timedelta(minutes=parametres.get("connexion_blocage_minutes"))
            user.echecs_connexion = 0
            champs.append("bloque_jusqu_au")
            from apps.notifications.services import notifier

            notifier("securite.compte_bloque", [user], {"minutes": parametres.get("connexion_blocage_minutes")})
        user.save(update_fields=champs)
        return None
