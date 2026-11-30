# Architecture et couverture du cahier des charges v0.3

## Principes structurants (repris du CDC)

| Règle du CDC | Implémentation |
|---|---|
| Fiche produit unique, commune à tous les vendeurs ; le vendeur ajoute une **offre** | `catalogue.Produit` (pas de prix) + `offres.Offre` (unique par vendeur × fiche × état) |
| Commande payée en une fois, découpée en **sous-commandes** par vendeur | `commandes.creation.creer_commande` |
| Cycle de vie 6.1 (transitions, statuts définitifs) | `commandes.cycle.TRANSITIONS` / `transitionner()` — aucun autre code ne change un statut |
| Stock réservé à la commande, décrémenté à l'acceptation, libéré sinon | `offres.services.reserver / decrementer / liberer / remettre_en_stock` |
| Aucune commande « Payée » sur déclaration de l'acheteur | `paiements.services.confirmer` appelé uniquement par le webhook signé HMAC |
| Commission = taux (catégorie ou dérogation, à la date) × TTC articles | `finances.services.taux_commission` ; écritures au paiement |
| Net disponible à la clôture, bloqué en litige, reversement au cycle suivant | `finances.Ecriture` (états en_attente / disponible / bloqué) |
| Factures : numérotation continue par émetteur, non modifiables, avoirs | `commandes.Facture` + `commandes.facturation` |
| Montants FCFA entiers, TTC = HT × (1 + TVA) arrondi | `core.montants` ; tous les montants sont des `BigIntegerField` |
| Valeurs « ex. » paramétrables (ADM-PAR) | `core.Parametre` + `core.parametres.DEFAUTS` |
| Cloisonnement (SEC-04) et matrice des droits (annexe A) | `core.permissions.RoleOperateur` (groupes Django), `vendeurs.acces` (rôle dans l'équipe), querysets filtrés |
| Journal d'audit non modifiable (ADM-USR-06) | `core.JournalAudit` (save/delete bloqués) |

## Couverture par module (P1 en priorité)

Légende : ✅ implémenté et testé · 🟢 implémenté · 🟡 partiel / à compléter · ⬜ non commencé

| Module | État | Remarques |
|---|---|---|
| CPT (comptes, entreprise) | 🟢 | Inscription OTP, connexion e-mail/téléphone/code, entreprises + rôles, adresses BF, consentements, export données. Approbation (CPT-16) ✅. Plafonds, centres de coûts (P3) ⬜ |
| SEC | ✅ | Mots de passe, blocage 5 échecs, cloisonnement, masquage données acheteur, codes pour actions sensibles. 2FA personnel (ADM-USR-05) ⬜ |
| NAV / LIS / RCH / FIC | ✅ | Méga-menu avec masquage, filtres techniques + facettes, tri, recherche tolérante, référence/EAN exacte, meilleure offre, prix dégressifs, 30 jours. Variantes (FIC-15) ⬜ |
| CMP / FAV | 🟡 | Favoris + alertes ; comparateur et listes nommées (P2) ⬜ |
| PAN / CDE / PAI | ✅ | Panier multi-vendeurs, contrôles, code promo, tunnel, COD, virement, webhook, doublons. Passerelle réelle à brancher (question ouverte n°3) |
| SUI / RET / AVI | ✅ | Suivi + suivi sans compte, réclamations/médiation, avis achat vérifié + modération |
| MSG (messagerie) | ⬜ | Seuls les échanges liés aux réclamations existent |
| VKY / VPR / VOF / VST | ✅ | Candidature, KYC, contrats, équipe, offres, import CSV, stocks/mouvements/transferts |
| VCD / VLV / VDV / VLT / VFI | ✅ | Acceptation (partielle), expédition, code de livraison, échecs, devis versionnés, finances vendeur |
| VTB (statistiques vendeur) | ⬜ | Les données existent (incidents qualité, écritures) ; endpoints d'agrégation à écrire |
| ADM-VEN / ADM-REF / ADM-MOD / ADM-CDE | ✅ | |
| ADM-FIN / ADM-FAC | 🟢 | Registre `GET /api/admin/factures/` ; rapprochement bancaire (ADM-FIN-04), export comptable, certification FEC (DGI) ⬜ |
| ADM-MKT / ADM-PAR / ADM-LOG | 🟡 | Promotions, codes, paramètres, zones/tarifs ; bannières, page d'accueil, pages de contenu, newsletter ⬜ |
| ADM-TB | 🟢 | `apps/pilotage` → `GET /api/admin/tableau-de-bord/?jours=30` : indicateurs du jour vs J-1/S-1/M-1, file d'actions filtrée par rôle, graphiques, alertes. Taux de conversion et alertes fraude ⬜ (pas de suivi d'audience) |
| ADM-RAP | 🟢 | `apps/pilotage/rapports.py` → `GET /api/admin/rapports/<code>/?debut&fin&dimension` : ventes, commissions, vendeurs, paiements, service client (P1) ; catalogue, recherche, devis, acheteurs (P2). Envoi programmé ⬜ |
| NOT | 🟢 | Centre de notifications, catalogue 6.2, repli WhatsApp→SMS, journal. Heures calmes (NOT-04) ⬜ |

## Questions ouvertes du CDC (§7) et choix provisoires

| # | Choix provisoire dans le code | Où le changer |
|---|---|---|
| 1 | Commission par défaut 10 % | `finances.TauxCommission` |
| 2/3 | Encaissement par RohStore puis reversement ; passerelle « Simulation » | `ROHSTORE_PASSERELLE_PAIEMENT`, `paiements/passerelles.py` |
| 4 | Factures générées, statut FEC « en attente » | `commandes.Facture.certification` |
| 9 | Paiement à la livraison autorisé si tous les vendeurs l'acceptent, plafond 300 000 | `plafond_paiement_livraison` |
| 10 | Facture émise à la livraison | paramètre `facturation_moment` |
| 12 | Commande invité non activée (compte requis) | `paniers.views.CommanderView` |

## Ajouts du 2026-11-22 (back-office)

- `GET /api/admin/factures/` (ADM-FAC, lecture seule), `GET|PATCH /api/admin/entreprises/` (ADM-USR-02),
  `GET /api/admin/personnel/` (annuaire du personnel actif), `GET /api/admin/tableau-de-bord/`, `GET /api/admin/rapports/`.
- Rôle « Lecture seule » : lecture de toutes les rubriques `RoleOperateur` ; journal d'audit réservé à l'administrateur.
- `manage.py seed_activite` : activité de démonstration générée par les vrais services puis antidatée.
- `manage.py enrichir_catalogue` (données dans `core/management/commands/_fiches_demo.py`) : fiches au format d'un
  distributeur IT (modèle étudié : senetic.fr) — 6 types, 112 caractéristiques groupées par section avec unités,
  titres composés, points forts, dimensions, infos fabricant, EAN, produits liés. Sections affichées dans l'ordre
  `Caracteristique.ordre` (`catalogue.serializers.caracteristiques_groupees`).
