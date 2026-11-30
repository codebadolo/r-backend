# Mise en production de RohStore

Un serveur Linux (Ubuntu 24.04 conseillé, 2 vCPU / 4 Go de RAM au minimum) avec Docker. Trois sites :

| Site | Rôle | Conteneur |
|---|---|---|
| `DOMAINE_BOUTIQUE` | boutique (acheteurs, vendeurs) — dépôt `Projet-RohStore` | `boutique` (Nginx) |
| `DOMAINE_API` | API Django + médias — dépôt `r-backend` | `api` (gunicorn) |
| `DOMAINE_ADMIN` | back-office du personnel — dépôt `r-admin` | `admin` (Nginx) |

Caddy termine le HTTPS (certificats Let's Encrypt automatiques). PostgreSQL, Redis, les tâches planifiées et les
sauvegardes tournent dans des conteneurs à côté.

## 1. Informations à fournir avant la mise en ligne

Toutes ces valeurs vont dans `.env.prod` (modèle : `.env.prod.example`, valeurs vides).

| Information | Variable(s) | Bloquant ? |
|---|---|---|
| Hébergeur / serveur | — | oui |
| Domaines + DNS | `DOMAINE_BOUTIQUE`, `DOMAINE_API`, `DOMAINE_ADMIN`, `EMAIL_LETSENCRYPT` | oui |
| Premier administrateur | `ROHSTORE_ADMIN_*` | oui |
| Fournisseur e-mail (SMTP) | `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | oui (codes du personnel, factures) |
| Fournisseur SMS / WhatsApp | `ROHSTORE_SMS_BACKEND`, `ROHSTORE_WHATSAPP_BACKEND` | oui (inscription par SMS) |
| Passerelle de paiement | `ROHSTORE_PASSERELLE_PAIEMENT`, `ROHSTORE_PASSERELLE_SECRET` | oui pour vendre au public |
| Sentry (erreurs) | `SENTRY_DSN` | non |
| Textes légaux (CGV, mentions, confidentialité, cookies) | back-office → documents légaux | oui |

Tant qu'un fournisseur n'est pas configuré, `python manage.py check --deploy` l'affiche (avertissements
`rohstore.W001` à `W009`) : SMS et e-mails sont alors seulement écrits dans les journaux, les paiements simulés.

### Serveur de recette

Pour une recette avant le choix de la passerelle : `BOUTIQUE_PARCOURS_SIMULES=true` et
`ROHSTORE_PAIEMENT_SIMULATION_CONFIRMABLE=true` affichent, sur la page de paiement, les boutons « Paiement
accepté / refusé / annulé » (réponse simulée de l'opérateur, enregistrée comme un vrai webhook). **Jamais en
production** : `check --deploy` le signale (`rohstore.W010`).

## 2. Préparer le serveur

```sh
# Docker (https://docs.docker.com/engine/install/ubuntu/) puis :
sudo ufw allow 22,80,443/tcp && sudo ufw enable
mkdir ~/rohstore && cd ~/rohstore
git clone https://github.com/codebadolo/r-backend.git
git clone https://github.com/codebadolo/r-admin.git
git clone https://github.com/BARGO-Constant/Projet-RohStore.git
# (se placer sur les branches à déployer)
cd r-backend/deploiement
cp .env.prod.example .env.prod && chmod 600 .env.prod   # compléter les valeurs
```

## 3. Premier démarrage

```sh
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker-compose.prod.yml logs -f migration   # « Administrateur … créé »
docker compose --env-file .env.prod -f docker-compose.prod.yml exec api python manage.py check --deploy
curl https://$DOMAINE_API/api/sante/     # {"statut": "ok", "base": "ok", "cache": "ok"}
```

Puis :
1. vider `ROHSTORE_ADMIN_MOT_DE_PASSE` dans `.env.prod` ;
2. se connecter au back-office (`https://DOMAINE_ADMIN`) — mot de passe puis code reçu par e-mail ;
3. créer les comptes du personnel (Utilisateurs → Personnel) avec leurs rôles ;
4. compléter le référentiel (catégories et leur « chemin boutique », marques, caractéristiques), les modes de
   livraison, les paramètres et les documents légaux ; valider les premiers vendeurs.

**Ne jamais lancer `seed_demo`, `seed_activite` ni `enrichir_catalogue` en production** (données fictives).

## 4. Mettre à jour

```sh
cd ~/rohstore && git -C r-backend pull && git -C r-admin pull && git -C Projet-RohStore pull
cd r-backend/deploiement
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build   # migrations jouées par « migration »
```

Les adresses de l'API sont intégrées dans les frontends à la construction : changer `DOMAINE_API` impose `--build`.

## 5. Sauvegardes et restauration

- Le service `sauvegarde` fait chaque jour à `SAUVEGARDE_HEURE` h un `pg_dump` + une archive des médias dans
  `DOSSIER_SAUVEGARDES`, conservés `SAUVEGARDE_JOURS` jours.
- Sauvegarde immédiate : `docker compose … exec sauvegarde sh /sauvegarde.sh`.
- **Copier ce dossier hors du serveur** (rclone, rsync, stockage objet) : une sauvegarde sur le même disque ne
  protège pas d'une panne du serveur.
- Restauration : `./restaurer.sh sauvegardes/base_AAAA-MM-JJ_HHMM.dump sauvegardes/medias_AAAA-MM-JJ_HHMM.tar.gz`.
  Tester une restauration au moins une fois avant l'ouverture.

## 6. Surveillance

- Santé : `https://DOMAINE_API/api/sante/` (à brancher sur un service de supervision : UptimeRobot, etc.).
- Journaux : `docker compose … logs -f api taches`.
- Erreurs applicatives : Sentry si `SENTRY_DSN` est renseigné.

## 7. Sécurité en place

- HTTPS partout, HSTS, cookies sécurisés, en-têtes de sécurité (Caddy + Django).
- Personnel : double authentification (mot de passe + code), session de 30 min d'inactivité ; le personnel ne
  peut pas se connecter par code seul.
- Admin Django à une adresse non standard (`DJANGO_ADMIN_URL`), documentation de l'API réservée au personnel.
- Limites anti-abus partagées (Redis) : 5 codes / heure, 20 connexions / heure par adresse.
- Le démarrage échoue si la clé secrète est absente ou trop courte, si les domaines ne sont pas définis ou si la
  base est SQLite.
