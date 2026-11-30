#!/bin/sh
# Restauration d'une sauvegarde RohStore (depuis r-backend/deploiement/, sur le serveur).
#   ./restaurer.sh sauvegardes/base_2026-12-01_0200.dump [sauvegardes/medias_2026-12-01_0200.tar.gz]
# ATTENTION : remplace la base actuelle. L'API et les tâches sont arrêtées pendant l'opération.
set -eu

BASE="${1:?Fichier base_*.dump à restaurer}"
MEDIAS="${2:-}"
COMPOSE="docker compose --env-file .env.prod -f docker-compose.prod.yml"

printf "Restaurer %s ? La base actuelle sera remplacée. Taper OUI : " "$BASE"
read -r reponse
[ "$reponse" = "OUI" ] || { echo "Abandon."; exit 1; }

$COMPOSE stop api taches
$COMPOSE exec -T postgres sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$BASE"
if [ -n "$MEDIAS" ]; then
  $COMPOSE run --rm --no-deps -T --entrypoint sh -v "$(pwd)/$MEDIAS:/medias.tar.gz:ro" api \
    -c 'rm -rf /donnees/media/* && tar -xzf /medias.tar.gz -C /donnees'
fi
$COMPOSE start api taches
echo "Restauration terminée."
