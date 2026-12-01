#!/bin/sh
# Déploiement de RohStore depuis le poste de développement :
#   ./deployer.sh            (depuis r-backend/deploiement/, avec .env.prod rempli)
# Envoie les trois projets sur le serveur (rsync, sans node_modules, bases locales ni secrets locaux),
# puis construit et (re)démarre la pile. Les migrations et l'administrateur sont gérés par le service « migration ».
set -eu

SERVEUR="${SERVEUR:-rohuser@179.67.215.43}"
CLE="${CLE:-$HOME/.ssh/rohstore_vps}"
DISTANT="/home/rohuser/rohstore"
ICI="$(cd "$(dirname "$0")" && pwd)"
RACINE="$(cd "$ICI/../.." && pwd)"   # dossier qui contient r-backend, r-admin et Projet-RohStore

[ -f "$ICI/.env.prod" ] || { echo "Créez d'abord $ICI/.env.prod (modèle : .env.prod.example)"; exit 1; }
SSH="ssh -i $CLE -o StrictHostKeyChecking=accept-new"

for projet in r-backend r-admin Projet-RohStore; do
  echo "== Envoi de $projet"
  rsync -az --delete -e "$SSH" \
    --exclude '.git' --exclude 'node_modules' --exclude '.venv' --exclude '__pycache__' --exclude '*.pyc' \
    --exclude '*.sqlite3' --exclude 'media/' --exclude 'staticfiles/' --exclude 'build/' --exclude 'dist/' \
    --exclude '.env' --exclude '.env.local' --exclude '.env.*.local' --exclude 'deploiement/sauvegardes/' \
    --exclude 'r-admin_sauvegarde_*' --exclude 'deploiement/.env.prod' \
    "$RACINE/$projet/" "$SERVEUR:$DISTANT/$projet/"
done

echo "== Configuration de production"
# scp + chmod : le rsync de macOS (openrsync) ne connaît pas --chmod
scp -q -i "$CLE" "$ICI/.env.prod" "$SERVEUR:$DISTANT/r-backend/deploiement/.env.prod"
$SSH "$SERVEUR" "chmod 600 $DISTANT/r-backend/deploiement/.env.prod"

echo "== Construction et démarrage"
$SSH "$SERVEUR" "cd $DISTANT/r-backend/deploiement && docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build --remove-orphans && docker image prune -f >/dev/null && docker compose --env-file .env.prod -f docker-compose.prod.yml ps"
