# RohStore — backend (API Django REST)

Marketplace multi-vendeurs burkinabè, conforme au **cahier des charges v0.3** (`../Cahier_des_charges_RohStore_v0.3.docx`).
Français, FCFA sans centimes, heure de Ouagadougou, Mobile Money en priorité.

## Démarrage

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env                       # puis adapter
.venv/bin/python manage.py migrate         # crée aussi les référentiels Burkina + rôles opérateur
.venv/bin/python manage.py seed_demo       # (développement) catalogue, vendeurs, offres, comptes de démo
.venv/bin/python manage.py runserver 127.0.0.1:8004
```

- Documentation interactive : <http://127.0.0.1:8004/api/docs/> (Swagger) et `/api/redoc/`
- Back-office Django (Unfold) : <http://127.0.0.1:8004/admin/>
- Tests (critères d'acceptation du CDC) : `DJANGO_SETTINGS_MODULE=config.settings.test .venv/bin/python manage.py test apps`
- Tâche périodique (toutes les 5 min, cron) : `manage.py traiter_echeances` — expirations de paiement,
  sous-commandes non acceptées, relances, confirmation auto de livraison, clôtures (net vendeur disponible).

Paramètres : `config/settings/{base,dev,test,prod}.py`, secrets en variables d'environnement (`.env.example`).
Les délais, seuils et plafonds « ex. » du CDC sont dans `core.Parametre` (ADM-PAR), modifiables sans développement
(`apps/core/parametres.py` donne les valeurs par défaut).

## Organisation

```
config/            réglages et routage (trois espaces : /api/, /api/vendeur/, /api/admin/)
apps/core          socle : référentiels, paramètres ADM-PAR, journal d'audit, permissions, FCFA, jours ouvrés
apps/comptes       utilisateurs (e-mail ou téléphone), OTP, consentements, entreprises, adresses      CPT SEC ADM-USR
apps/vendeurs      vendeurs, candidature/KYC, équipe, entrepôts, compte de reversement               VKY VPR ADM-VEN BTQ
apps/catalogue     catégories, marques, types/caractéristiques, fiches uniques, recherche            ADM-REF FIC LIS RCH FAV
apps/offres        offres vendeurs, prix dégressifs, stocks/mouvements, meilleure offre              VOF VST
apps/paniers       panier multi-vendeurs, contrôles, tunnel « Commander »                             PAN
apps/commandes     commande → sous-commandes, cycle de vie 6.1, factures/avoirs                      CDE SUI VCD ADM-CDE ADM-FAC
apps/paiements     paiements (webhook signé), remboursements, avoirs                                  PAI ADM-FIN
apps/livraisons    modes/tarifs, dates estimées, points relais, transporteurs, tentatives            VLV ADM-LOG
apps/devis         demandes, devis versionnés, négociation, acceptation → commande                   DEM VDV ADM-DEV
apps/promotions    promotions, codes promo, règles de cumul                                           VPM ADM-MKT
apps/avis          avis produits, notes vendeurs, questions/réponses, modération                      AVI ADM-MOD
apps/litiges       réclamations, propositions, médiation, tickets SAV                                 RET VLT ADM-SAV
apps/finances      commissions, grand livre vendeur, cycles de reversement                            VFI ADM-FIN
apps/notifications centre de notifications, modèles de messages, canaux SMS/WhatsApp/e-mail           NOT
```

Chaque app suit le même découpage : `models.py` (données), `services.py` (règles métier, seules à modifier
les états), `serializers.py`, `views.py`, `urls.py` (routes boutique / `urlpatterns_espace` / `urlpatterns_admin`),
`admin.py`, `tests/`. Détails et couverture du cahier : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Authentification

`POST /api/comptes/connexion/` `{identifiant: e-mail ou téléphone, mot_de_passe}` (ou `{identifiant, code}` reçu via
`POST /api/comptes/code/`) → `{token}`. Envoyer ensuite `Authorization: Token <token>`.
Espace vendeur : si l'utilisateur appartient à plusieurs vendeurs, ajouter l'en-tête `X-Vendeur: <id>`.
Panier visiteur : renvoyer la `cle` reçue dans l'en-tête `X-Panier`, puis `POST /api/panier/fusionner/` après connexion.
