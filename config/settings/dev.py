from .base import *  # noqa: F401,F403
from .base import env

DEBUG = True
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-uniquement-ne-pas-utiliser-en-production")
CORS_ALLOW_ALL_ORIGINS = False

# Boutique Projet-RohStore (Vite, port 3102) : toujours autorisée en développement,
# même si CORS_ALLOWED_ORIGINS est fixé par l'environnement du conteneur.
for _origine in ("http://localhost:3102", "http://127.0.0.1:3102"):
    if _origine not in CORS_ALLOWED_ORIGINS:  # noqa: F405
        CORS_ALLOWED_ORIGINS.append(_origine)  # noqa: F405

# Codes à usage unique renvoyés dans la réponse (aucun SMS réel en développement)
ROHSTORE_EXPOSER_CODE_DEV = True

# Limites anti-abus relevées pour les tests locaux (production : otp 5/h, connexion 20/h, voir base.py)
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {**REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "otp": "100/hour", "connexion": "200/hour", "contact": "100/hour"},  # noqa: F405
}

# Paiements simulés confirmables depuis la boutique (boutons « simuler la réponse de l'opérateur »)
ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE = True
