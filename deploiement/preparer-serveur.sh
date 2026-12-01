#!/bin/sh
# Préparation d'un VPS Ubuntu 24.04 pour RohStore — à lancer UNE fois, en root :
#   ssh root@IP 'sh -s' < preparer-serveur.sh
# Idempotent : peut être relancé sans dommage.
set -eu

UTILISATEUR=rohuser
export DEBIAN_FRONTEND=noninteractive

echo "== Mises à jour et paquets"
apt-get update -q
apt-get -yq upgrade
apt-get -yq install ca-certificates curl ufw rsync unattended-upgrades fail2ban docker.io docker-compose-v2
systemctl enable --now docker
timedatectl set-timezone Africa/Ouagadougou

echo "== Utilisateur $UTILISATEUR (déploiement, membre du groupe docker)"
id "$UTILISATEUR" >/dev/null 2>&1 || adduser --disabled-password --gecos "RohStore" "$UTILISATEUR"
usermod -aG docker "$UTILISATEUR"
install -d -m 700 -o "$UTILISATEUR" -g "$UTILISATEUR" "/home/$UTILISATEUR/.ssh"
# Mêmes clés SSH autorisées que root (celles installées pour le déploiement)
if [ -f /root/.ssh/authorized_keys ]; then
  install -m 600 -o "$UTILISATEUR" -g "$UTILISATEUR" /root/.ssh/authorized_keys "/home/$UTILISATEUR/.ssh/authorized_keys"
fi
install -d -o "$UTILISATEUR" -g "$UTILISATEUR" "/home/$UTILISATEUR/rohstore"

echo "== Mémoire d'échange (2 Go) si absente"
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== Pare-feu : SSH, HTTP, HTTPS uniquement"
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "== SSH : connexion par clé uniquement (mot de passe désactivé) — 01- : sshd retient la première valeur lue"
if [ -s "/home/$UTILISATEUR/.ssh/authorized_keys" ]; then
  cat > /etc/ssh/sshd_config.d/01-rohstore.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
CONF
  systemctl reload ssh || systemctl reload sshd
else
  echo "   (aucune clé SSH installée : mot de passe laissé actif)"
fi

echo "== Mises à jour de sécurité automatiques"
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "Serveur prêt. Docker : $(docker --version)"
