#!/bin/sh
# Sauvegarde RohStore : base PostgreSQL (format custom de pg_dump) + médias, dans /sauvegardes.
#   sh sauvegarde.sh            → une sauvegarde immédiate
#   sh sauvegarde.sh boucle     → une sauvegarde par jour à SAUVEGARDE_HEURE (service « sauvegarde »)
# Restauration : voir restaurer.sh et DEPLOIEMENT.md.
set -eu
umask 077  # sauvegardes lisibles par root seulement (données clients)

DOSSIER=/sauvegardes
JOURS="${SAUVEGARDE_JOURS:-14}"

sauvegarder() {
  horodatage=$(date +%Y-%m-%d_%H%M)
  mkdir -p "$DOSSIER"
  pg_dump --format=custom --no-owner --file="$DOSSIER/base_$horodatage.dump.tmp"
  mv "$DOSSIER/base_$horodatage.dump.tmp" "$DOSSIER/base_$horodatage.dump"
  if [ -d /donnees/media ]; then
    tar -czf "$DOSSIER/medias_$horodatage.tar.gz" -C /donnees media
  fi
  # Rotation : on ne garde que les JOURS derniers jours
  find "$DOSSIER" -name 'base_*.dump' -mtime +"$JOURS" -delete
  find "$DOSSIER" -name 'medias_*.tar.gz' -mtime +"$JOURS" -delete
  echo "$(date -Iseconds) sauvegarde terminée : base_$horodatage.dump"
}

if [ "${1:-}" = "boucle" ]; then
  HEURE="${SAUVEGARDE_HEURE:-02}"
  derniere=""
  while true; do
    jour=$(date +%Y-%m-%d)
    if [ "$(date +%H)" = "$HEURE" ] && [ "$derniere" != "$jour" ]; then
      sauvegarder || echo "$(date -Iseconds) ÉCHEC de la sauvegarde"
      derniere="$jour"
    fi
    sleep 300
  done
else
  sauvegarder
fi
