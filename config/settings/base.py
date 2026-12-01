"""
Paramètres communs RohStore (marketplace multi-vendeurs).

Les valeurs sensibles viennent des variables d'environnement (voir .env.example).
Les valeurs métier modifiables par l'opérateur (délais, seuils, plafonds…) ne sont
PAS ici : elles sont dans le modèle core.Parametre (module ADM-PAR du cahier des charges).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None):
    """Variable d'environnement ; vide = non définie (les modèles .env.prod laissent des lignes vides)."""
    valeur = os.environ.get(name)
    return default if valeur is None or valeur.strip() == "" else valeur


def env_bool(name, default=False):
    return str(env(name, default)).lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [v.strip() for v in env(name, default).split(",") if v.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.inlines",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Tiers
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
    "corsheaders",
    "drf_yasg",
    # RohStore
    "apps.core",
    "apps.comptes",
    "apps.vendeurs",
    "apps.catalogue",
    "apps.offres",
    "apps.paniers",
    "apps.commandes",
    "apps.paiements",
    "apps.livraisons",
    "apps.devis",
    "apps.promotions",
    "apps.avis",
    "apps.litiges",
    "apps.finances",
    "apps.notifications",
    "apps.pilotage",
    "apps.boutique",
    "apps.messagerie",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # fichiers statiques (admin Django, Swagger) servis par gunicorn
    "corsheaders.middleware.CorsMiddleware",  # doit précéder CommonMiddleware
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": env("DB_ENGINE", "django.db.backends.sqlite3"),
        "NAME": env("DB_NAME", str(BASE_DIR / "db.sqlite3")),
        "USER": env("DB_USER", ""),
        "PASSWORD": env("DB_PASSWORD", ""),
        "HOST": env("DB_HOST", ""),
        "PORT": env("DB_PORT", ""),
    }
}

AUTH_USER_MODEL = "comptes.Utilisateur"
AUTHENTICATION_BACKENDS = ["apps.comptes.backends.EmailOuTelephoneBackend"]

# SEC-01 : au moins 8 caractères, lettres et chiffres, refus des mots de passe courants
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "apps.comptes.validators.LettresEtChiffresValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.PaginationStandard",
    "PAGE_SIZE": 24,
    "DEFAULT_THROTTLE_RATES": {"otp": "5/hour", "connexion": "20/hour", "contact": "10/hour"},
    "EXCEPTION_HANDLER": "apps.core.exceptions.gestionnaire_exceptions",
}

# Boutique au Burkina Faso : français, FCFA, heure de Ouagadougou (section 1)
LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Ouagadougou"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
# Production : volume monté (photos produits, justificatifs RCCM/IFU), servi par le proxy
MEDIA_ROOT = env("DJANGO_MEDIA_ROOT") or BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# En-têtes propres à l'API : X-Vendeur (membre de plusieurs vendeurs), X-Panier (panier d'un visiteur)
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-vendeur", "x-panier")

CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3100,http://127.0.0.1:3100,"
    "http://localhost:3102,http://127.0.0.1:3102",
)

# Taille max des pièces jointes (DEM-03 : 10 Mo par fichier)
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# Envoi des messages (NOT) : backends interchangeables
ROHSTORE_SMS_BACKEND = env("ROHSTORE_SMS_BACKEND", "apps.notifications.canaux.ConsoleSMS")
ROHSTORE_WHATSAPP_BACKEND = env("ROHSTORE_WHATSAPP_BACKEND", "apps.notifications.canaux.ConsoleWhatsApp")
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587") or 587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "RohStore <no-reply@rohstore.bf>")

# Passerelle de paiement (question ouverte n°3 du CDC) : simulation par défaut
ROHSTORE_PASSERELLE_PAIEMENT = env("ROHSTORE_PASSERELLE_PAIEMENT", "apps.paiements.passerelles.Simulation")
ROHSTORE_PASSERELLE_SECRET = env("ROHSTORE_PASSERELLE_SECRET", "")
# Développement / recette : l'acheteur peut simuler la réponse de l'opérateur (passerelle Simulation uniquement)
ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE = env_bool("ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE", False)

# Cache partagé entre les workers (limites anti-abus, cache du catalogue boutique) : Redis si REDIS_URL est défini
REDIS_URL = env("REDIS_URL", "")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "")

# Exposition publique de la documentation de l'API (Swagger / ReDoc) et adresse de l'admin Django
ROHSTORE_DOCS_PUBLIQUES = env_bool("ROHSTORE_DOCS_PUBLIQUES", True)
DJANGO_ADMIN_URL = env("DJANGO_ADMIN_URL", "admin/").strip("/") + "/"

# RECETTE uniquement (aucun fournisseur SMS / e-mail encore branché) : les codes à usage unique sont rendus
# dans la réponse et affichés à l'écran. Ne jamais activer sur un site ouvert au public (check --deploy : W011).
# Adresse publique de la boutique (liens dans les e-mails : confirmation newsletter…)
ROHSTORE_URL_BOUTIQUE = env("ROHSTORE_URL_BOUTIQUE", "http://localhost:3102")
ROHSTORE_CODES_RECETTE = env_bool("ROHSTORE_CODES_RECETTE", False)

# SEC : double authentification du personnel opérateur (code à usage unique après le mot de passe)
ROHSTORE_2FA_PERSONNEL = env_bool("ROHSTORE_2FA_PERSONNEL", False)

# Suivi des erreurs (Sentry) : activé seulement si SENTRY_DSN est renseigné
SENTRY_DSN = env("SENTRY_DSN", "")

UNFOLD = {"SITE_TITLE": "RohStore", "SITE_HEADER": "RohStore — back-office"}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", "INFO")},
}
