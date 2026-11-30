"""
Initialisation d'une base de production, sans aucune donnée de démonstration.

    python manage.py initialiser_production

- applique les migrations (référentiels du Burkina, rôles du personnel, paramètres par défaut) ;
- crée le premier administrateur à partir de ROHSTORE_ADMIN_EMAIL / ROHSTORE_ADMIN_MOT_DE_PASSE
  (+ ROHSTORE_ADMIN_PRENOM, ROHSTORE_ADMIN_NOM, ROHSTORE_ADMIN_TELEPHONE facultatifs), s'il n'existe pas.

Idempotente : peut être relancée à chaque déploiement. Ne lance jamais seed_demo / seed_activite.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Prépare une base de production : migrations et premier administrateur (sans données de démonstration)."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, verbosity=1)
        Utilisateur = get_user_model()

        email = (os.environ.get("ROHSTORE_ADMIN_EMAIL") or "").strip().lower()
        mot_de_passe = os.environ.get("ROHSTORE_ADMIN_MOT_DE_PASSE") or ""
        if Utilisateur.objects.filter(is_superuser=True).exists():
            self.stdout.write("Un administrateur existe déjà : aucun compte créé.")
            return
        if not email or not mot_de_passe:
            raise CommandError("Aucun administrateur : définir ROHSTORE_ADMIN_EMAIL et ROHSTORE_ADMIN_MOT_DE_PASSE puis relancer.")
        try:
            validate_password(mot_de_passe)
        except ValidationError as e:
            raise CommandError("Mot de passe administrateur refusé : " + " ".join(e.messages)) from e

        admin = Utilisateur.objects.create_user(
            email=email, password=mot_de_passe,
            telephone=(os.environ.get("ROHSTORE_ADMIN_TELEPHONE") or None),
            prenom=os.environ.get("ROHSTORE_ADMIN_PRENOM") or "Administrateur",
            nom=os.environ.get("ROHSTORE_ADMIN_NOM") or "RohStore",
            is_staff=True, is_superuser=True, email_verifie=True,
        )
        groupe = Group.objects.filter(name="admin").first()
        if groupe:
            admin.groups.add(groupe)
        self.stdout.write(self.style.SUCCESS(
            f"Administrateur {email} créé. Retirez ROHSTORE_ADMIN_MOT_DE_PASSE de l'environnement."))
