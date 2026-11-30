FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod \
    DJANGO_MEDIA_ROOT=/donnees/media

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 60 --retries 10 -r requirements.txt

COPY . .
# Fichiers statiques (admin Django, Swagger) collectés à la construction : valeurs factices, jamais utilisées à l'exécution
RUN DJANGO_SECRET_KEY=construction-de-l-image-uniquement-valeur-factice-0123456789 \
    DJANGO_ALLOWED_HOSTS=construction ROHSTORE_AUTORISER_SQLITE=1 \
    python manage.py collectstatic --noinput \
 && useradd --system --uid 1000 --home /app rohstore \
 && mkdir -p /donnees/media && chown -R rohstore /donnees

USER rohstore
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/sante/', timeout=4).status == 200 else 1)"

# Le proxy (Caddy) termine le HTTPS ; gunicorn sert l'API en HTTP sur le réseau interne
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", \
     "--access-logfile", "-", "--forwarded-allow-ips", "*"]
