from .base import *  # noqa: F401,F403

SECRET_KEY = "tests"
DEBUG = False
# SQLite en mémoire par défaut ; PostgreSQL (comme en production) si DB_ENGINE est défini, par exemple en CI
if not env("DB_ENGINE"):  # noqa: F405
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
ROHSTORE_SMS_BACKEND = "apps.notifications.canaux.MemoireSMS"
ROHSTORE_WHATSAPP_BACKEND = "apps.notifications.canaux.MemoireWhatsApp"
ROHSTORE_PASSERELLE_SECRET = "secret-de-test"
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_CLASSES": []}  # noqa: F405
