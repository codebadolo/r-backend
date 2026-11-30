from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import ALLOWED_HOSTS, DATABASES, SECRET_KEY, SENTRY_DSN, env, env_bool

DEBUG = False
if not SECRET_KEY or len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY doit être défini en production (50 caractères au moins).")
if not ALLOWED_HOSTS or ALLOWED_HOSTS == ["localhost", "127.0.0.1"]:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS doit contenir le domaine de l'API.")
# Noms internes (sonde de santé Docker, réseau entre conteneurs) ; seul le proxy est exposé à Internet
ALLOWED_HOSTS = [*ALLOWED_HOSTS, "127.0.0.1", "localhost", "api"]
if DATABASES["default"]["ENGINE"].endswith("sqlite3") and not env_bool("ROHSTORE_AUTORISER_SQLITE", False):
    raise ImproperlyConfigured("SQLite n'est pas supporté en production : configurer PostgreSQL (DB_ENGINE, DB_NAME…).")

# HTTPS derrière le proxy (Caddy) : il transmet X-Forwarded-Proto
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_REDIRECT_EXEMPT = [r"^api/sante/$"]  # sonde de santé interne (HTTP entre conteneurs)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# Préchargement HSTS (liste des navigateurs) : engagement difficile à annuler, à décider une fois le domaine stabilisé
SILENCED_SYSTEM_CHECKS = ["security.W021"]
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# SEC-03 : 30 min d'inactivité dans le back-office (sessions)
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True

# Connexions persistantes à PostgreSQL
DATABASES["default"]["CONN_MAX_AGE"] = int(env("DB_CONN_MAX_AGE", "60"))

# Fichiers statiques compressés et versionnés (WhiteNoise)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Valeurs sûres par défaut en production (modifiables par l'environnement)
ROHSTORE_DOCS_PUBLIQUES = env_bool("ROHSTORE_DOCS_PUBLIQUES", False)
ROHSTORE_2FA_PERSONNEL = env_bool("ROHSTORE_2FA_PERSONNEL", True)

if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(dsn=SENTRY_DSN, environment=env("SENTRY_ENVIRONMENT", "production"),
                    traces_sample_rate=float(env("SENTRY_TRACES_SAMPLE_RATE", "0") or 0), send_default_pii=False)
