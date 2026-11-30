"""
Activité de démonstration (développement uniquement) pour le back-office : ~45 jours de commandes passées par les
vrais services métier (création, paiement, acceptation, expédition, livraison, clôture, réclamations), puis
antidatées ; et des éléments en attente pour toutes les files d'actions du tableau de bord.

    python manage.py seed_demo && python manage.py seed_activite
"""
import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.avis.models import AvisProduit, Moderation, NoteVendeur, Question, Signalement
from apps.catalogue.models import Categorie, Marque, Produit, RechercheSansResultat
from apps.commandes.creation import creer_commande
from apps.commandes.cycle import transitionner
from apps.commandes.models import Commande, Facture, HistoriqueStatut, SousCommande, StatutSC
from apps.comptes.models import Adresse, Entreprise, MembreEntreprise, Utilisateur
from apps.core import parametres
from apps.core.exceptions import RegleMetier
from apps.core.models import Parametre, Ville
from apps.devis.models import DemandeDevis, Devis, LigneDemande
from apps.finances import services as finances
from apps.finances.models import Ecriture, TauxCommission
from apps.litiges import services as litiges
from apps.litiges.models import Reclamation, Ticket
from apps.offres import services as offres_services
from apps.offres.models import MouvementStock, Offre, Stock
from apps.paiements.models import Paiement, Remboursement
from apps.paiements.services import confirmer, initier
from apps.promotions.models import CodePromo, Promotion
from apps.vendeurs.models import Candidature, CompteReversement, Entrepot, MembreVendeur, Vendeur

from .seed_demo import MOT_DE_PASSE

S = StatutSC
NB_COMMANDES = 180
JOURS = 45

PRENOMS = ["Awa", "Issouf", "Mariam", "Boukary", "Salimata", "Adama", "Fatimata", "Abdoulaye", "Aminata", "Ousmane",
           "Rasmata", "Seydou", "Kadiatou", "Hamidou", "Alizèta", "Drissa", "Habibou", "Zénabo", "Moussa", "Clarisse",
           "Paul", "Nafissatou", "Yacouba", "Bintou", "Lassané", "Édith", "Inoussa", "Rokia", "Tiémoko", "Pélagie"]
NOMS = ["Ouédraogo", "Sawadogo", "Kaboré", "Traoré", "Compaoré", "Zongo", "Ilboudo", "Kambou", "Sanou", "Coulibaly",
        "Nikiéma", "Bationo", "Somé", "Diallo", "Zoungrana", "Tapsoba", "Yaméogo", "Ouattara", "Kiendrébéogo", "Bambara"]
VILLES = ["Ouagadougou"] * 10 + ["Bobo-Dioulasso"] * 4 + ["Koudougou", "Banfora", "Ouahigouya", "Kaya"]

PRODUITS_SUP = [
    ("Ordinateurs portables", "Dell", "Dell Latitude 5440 i5 16 Go 512 Go", "LAT5440-I5", 585000),
    ("Ordinateurs portables", "Lenovo", "Lenovo IdeaPad Slim 3 i3 8 Go 256 Go", "82XB0034FE", 310000),
    ("Ordinateurs portables", "HP", "HP 250 G9 Celeron 8 Go 256 Go", "6S7B4EA", 215000),
    ("Switches", "Cisco", "Cisco CBS250-24T-4G 24 ports", "CBS250-24T-4G", 265000),
    ("Switches", "TP-Link", "TP-Link TL-SG108PE 8 ports PoE", "TL-SG108PE", 42000),
    ("Switches", "Ubiquiti", "UniFi Switch Lite 8 PoE", "USW-LITE-8-POE", 98000),
    ("Onduleurs", "APC", "APC Smart-UPS 3000 VA", "SMT3000IC", 890000),
    ("Onduleurs", "Eaton", "Eaton Ellipse ECO 650 VA", "EL650USBFR", 62000),
    ("Onduleurs", "Mecer", "Mecer 2 kVA on-line", "ME-2000-WTU", 410000),
]

GROUPES_PARAMETRES = {
    "tva_": ("Fiscalité", "Taux de TVA normal (%)"),
    "delai_paiement_mobile_money_minutes": ("Délais", "Délai de paiement Mobile Money (minutes)"),
    "delai_paiement_virement_heures": ("Délais", "Délai de paiement par virement (heures)"),
    "delai_acceptation_vendeur_heures": ("Délais", "Délai d'acceptation par le vendeur (heures ouvrées)"),
    "delai_reclamation_jours": ("Délais", "Délai de réclamation après livraison (jours)"),
    "delai_reponse_reclamation_heures": ("Délais", "Délai de réponse du vendeur à une réclamation (heures)"),
    "delai_non_reception_jours": ("Délais", "Jours après la date estimée avant réclamation pour non-réception"),
    "delai_reponse_devis_heures": ("Délais", "Délai de réponse à une demande de devis (heures)"),
    "validite_devis_jours": ("Délais", "Validité par défaut d'un devis (jours)"),
    "delai_confirmation_auto_livraison_jours": ("Délais", "Confirmation automatique de livraison (jours)"),
    "masquage_donnees_acheteur_jours": ("Délais", "Masquage des coordonnées acheteur pour le vendeur (jours)"),
    "reversement_seuil_minimum": ("Finances", "Seuil minimum de reversement (FCFA)"),
    "double_validation_seuil": ("Finances", "Montant nécessitant une double validation (FCFA)"),
    "facturation_moment": ("Finances", "Émission de la facture : « expedition » ou « livraison »"),
    "frais_fixe_sous_commande": ("Finances", "Frais fixes par sous-commande (FCFA)"),
    "commande_minimum_global": ("Commandes", "Montant minimum de commande (FCFA)"),
    "plafond_paiement_livraison": ("Commandes", "Plafond du paiement à la livraison (FCFA)"),
    "panier_max_lignes": ("Commandes", "Nombre maximal de lignes par panier"),
    "panier_max_vendeurs": ("Commandes", "Nombre maximal de vendeurs par panier"),
    "livraison_max_tentatives": ("Commandes", "Nombre de tentatives de livraison"),
    "meilleure_offre_ecart_prix_pct": ("Meilleure offre", "Écart de prix toléré (%)"),
    "meilleure_offre_note_minimum": ("Meilleure offre", "Note minimale du vendeur"),
    "note_vendeur_minimum_avis": ("Qualité vendeurs", "Nombre d'avis minimum pour afficher la note"),
    "prix_anormal_ecart_pct": ("Qualité vendeurs", "Écart déclenchant un « prix anormal » (%)"),
    "connexion_max_echecs": ("Sécurité", "Échecs de connexion avant blocage"),
    "connexion_blocage_minutes": ("Sécurité", "Durée du blocage (minutes)"),
    "otp_validite_minutes": ("Sécurité", "Validité d'un code à usage unique (minutes)"),
}


class Command(BaseCommand):
    help = "Génère ~45 jours d'activité de démonstration (DEBUG uniquement)."

    def add_arguments(self, parser):
        parser.add_argument("--commandes", type=int, default=NB_COMMANDES)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_activite est réservé au développement (DEBUG=True).")
        if Commande.objects.count() >= 50:
            self.stdout.write(self.style.WARNING("Activité déjà présente (≥ 50 commandes) : rien à faire."))
            return
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.rng = random.Random(2026)
        self.maintenant = timezone.now()
        self.bilan = {"commandes": 0, "echecs": 0}

        self.referentiel()
        self.offres = list(Offre.objects.filter(statut="active").select_related("vendeur", "produit"))
        self.acheteurs = self.creer_acheteurs()
        self.entreprises = self.creer_entreprises()

        dates = sorted(self.date_aleatoire() for _ in range(options["commandes"]))
        for t in dates:
            self.commande_historique(t)
        self.files_en_attente()
        self.contenus()
        # Fiches détaillées (caractéristiques groupées, titres, points forts) sur l'ensemble du catalogue
        call_command("enrichir_catalogue", stdout=open("/dev/null", "w"))
        self.stdout.write(self.style.SUCCESS(
            f"Activité générée : {self.bilan['commandes']} commandes ({self.bilan['echecs']} ignorées par les règles métier), "
            f"{Reclamation.objects.count()} réclamations, {Ticket.objects.count()} tickets, "
            f"{AvisProduit.objects.count()} avis. Comptes : mot de passe « {MOT_DE_PASSE} »."))

    # ------------------------------------------------------------------ référentiel, catalogue, comptes
    def referentiel(self):
        for cle, valeur in parametres.DEFAUTS.items():
            groupe, description = next((v for k, v in GROUPES_PARAMETRES.items() if cle.startswith(k)), ("Divers", cle))
            Parametre.objects.get_or_create(cle=cle, defaults={"valeur": valeur, "groupe": groupe, "description": description})
        il_y_a = timezone.localdate() - timedelta(days=JOURS + 15)
        for nom, taux in (("Informatique", 8), ("Réseau", 10), ("Énergie et onduleurs", 12)):
            cat = Categorie.objects.filter(nom=nom).first()
            if cat:
                TauxCommission.objects.get_or_create(categorie=cat, date_effet=il_y_a, defaults={"taux": taux})
                for sous in cat.enfants.all() if hasattr(cat, "enfants") else Categorie.objects.filter(parent=cat):
                    TauxCommission.objects.get_or_create(categorie=sous, date_effet=il_y_a, defaults={"taux": taux})
        admin = Utilisateur.objects.get(email="admin@rohstore.bf")
        for role in ("gestionnaire_vendeurs", "moderateur", "logistique", "marketing", "lecture"):
            u = Utilisateur.objects.filter(email=f"{role}@rohstore.bf").first() or Utilisateur.objects.create_user(
                email=f"{role}@rohstore.bf", password=MOT_DE_PASSE, prenom=role.replace("_", " ").title(), nom="RohStore",
                is_staff=True, email_verifie=True)
            u.groups.add(Group.objects.get_or_create(name=role)[0])
        vendeurs = list(Vendeur.objects.filter(statut="actif"))
        for cat_nom, marque_nom, titre, ref, prix in PRODUITS_SUP:
            cat = Categorie.objects.get(nom=cat_nom)
            marque, _ = Marque.objects.get_or_create(nom=marque_nom)
            p, cree = Produit.objects.get_or_create(reference_fabricant=ref, marque=marque, defaults={
                "titre": titre, "categorie": cat, "statut": "publiee", "cree_par": admin,
                "description": f"{titre} — fiche de démonstration.", "points_forts": ["Garantie 12 mois"]})
            if cree:
                p.reindexer()
                for j, v in enumerate(vendeurs):
                    if self.rng.random() < 0.35:
                        continue
                    o = Offre.objects.create(vendeur=v, produit=p, prix_ht=int(prix * (1 + 0.04 * j)), statut="active",
                                             reference_vendeur=f"{v.slug[:4].upper()}-{ref}", garantie_mois=12,
                                             delai_expedition_jours=1 + j % 2)
                    Stock.objects.create(offre=o, entrepot=v.entrepots.first(), seuil_alerte=3)
                    offres_services.enregistrer_prix(o)
        # Ancienneté des vendeurs et du personnel de démonstration
        Vendeur.objects.filter(statut="actif").update(cree_le=self.maintenant - timedelta(days=120))
        Utilisateur.objects.filter(is_staff=True).update(date_joined=self.maintenant - timedelta(days=150))
        # Stock confortable pour la simulation
        for s in Stock.objects.select_related("offre"):
            if s.quantite_physique < 150:
                offres_services.mouvement_manuel(s, MouvementStock.Type.ENTREE, 200, admin, "Réassort de démonstration")
        for o in Offre.objects.filter(statut__in=["active", "rupture"]):
            offres_services.maj_statut_disponibilite(o)
        # Une offre en rupture sur un produit populaire (alerte « rupture sur meilleure vente »)
        self.admin = admin

    def creer_acheteurs(self):
        villes = {v.nom: v for v in Ville.objects.all()}
        acheteurs = [Utilisateur.objects.get(email="acheteur@demo.bf")]
        if not acheteurs[0].adresses.exists():
            Adresse.objects.create(utilisateur=acheteurs[0], destinataire="Awa Ouédraogo", telephone=acheteurs[0].telephone or "+22670000001",
                                   ville=villes["Ouagadougou"], repere="Ouaga 2000, près du rond-point", par_defaut=True)
        for i in range(36):
            prenom, nom = PRENOMS[i % len(PRENOMS)], NOMS[(i * 7) % len(NOMS)]
            email = f"{prenom.lower().replace('è', 'e').replace('é', 'e')}.{nom.lower().replace('é', 'e').replace('è', 'e')}{i}@demo.bf"
            u = Utilisateur.objects.filter(email=email).first()
            if u is None:
                u = Utilisateur.objects.create_user(email=email, telephone=f"+22665{i:06d}", password=MOT_DE_PASSE,
                                                    prenom=prenom, nom=nom, email_verifie=True)
                ville = villes.get(VILLES[i % len(VILLES)], villes["Ouagadougou"])
                Adresse.objects.create(utilisateur=u, destinataire=f"{prenom} {nom}", telephone=u.telephone, ville=ville,
                                       repere=f"Secteur {1 + i % 30}, à côté de la mosquée", par_defaut=True)
                Utilisateur.objects.filter(pk=u.pk).update(date_joined=self.maintenant - timedelta(days=self.rng.randint(0, JOURS + 20)))
            acheteurs.append(u)
        return acheteurs

    def creer_entreprises(self):
        ouaga = Ville.objects.get(nom="Ouagadougou")
        commercial = Utilisateur.objects.get(email="commercial@rohstore.bf")
        res = []
        for i, (rs, secteur, verifiee) in enumerate((("SONABEL — Direction informatique", "entreprise", True),
                                                     ("ONG Tin Tua", "ong", True),
                                                     ("Lycée Philippe Zinda Kaboré", "enseignement", False),
                                                     ("Cabinet Kaboré & Associés", "entreprise", False))):
            e, cree = Entreprise.objects.get_or_create(raison_sociale=rs, defaults={
                "secteur": secteur, "rccm": f"BF-OUA-2019-B-{1200 + i}", "ifu": f"00{4521 + i}87K", "ville": ouaga,
                "email": f"achats{i}@entreprise.bf", "telephone": f"+2262530{i:04d}", "verifiee": verifiee,
                "paiement_a_terme": i == 0, "plafond_encours": 5_000_000 if i == 0 else 0,
                "commercial_referent": commercial if i < 2 else None})
            if cree:
                for j, role in enumerate(("admin", "acheteur")):
                    MembreEntreprise.objects.create(entreprise=e, utilisateur=self.acheteurs[1 + i * 2 + j], role=role)
            res.append(e)
        return res

    # ------------------------------------------------------------------ commandes historiques
    def date_aleatoire(self):
        jours = int((self.rng.random() ** 1.15) * JOURS)
        base = self.maintenant - timedelta(days=jours)
        if jours == 0:
            debut = timezone.localtime(self.maintenant).replace(hour=0, minute=5)
            secondes = max(int((self.maintenant - debut).total_seconds()) - 600, 60)
            return debut + timedelta(seconds=self.rng.randint(0, secondes))
        return timezone.localtime(base).replace(hour=self.rng.randint(7, 21), minute=self.rng.randint(0, 59))

    def lignes(self):
        n = self.rng.choices([1, 2, 3], weights=[6, 3, 1])[0]
        choix = self.rng.sample(self.offres, n)
        return [(o, self.rng.choices([1, 2, 3, 5], weights=[8, 3, 1, 1])[0]) for o in choix]

    def commande_historique(self, t):
        acheteur = self.rng.choice(self.acheteurs[1:])
        entreprise = next((m.entreprise for m in acheteur.entreprises.all()), None) if self.rng.random() < 0.6 else None
        moyen = self.rng.choices(["mobile_money", "carte", "virement", "livraison"], weights=[62, 15, 10, 13])[0]
        age = (self.maintenant - t).total_seconds() / 86400
        try:
            with transaction.atomic():
                cde = creer_commande(acheteur, self.lignes(), acheteur.adresses.first(), moyen, accepte_cgv=True,
                                     entreprise=entreprise)
        except RegleMetier:
            try:
                with transaction.atomic():
                    moyen = "mobile_money"
                    cde = creer_commande(acheteur, self.lignes(), acheteur.adresses.first(), moyen, accepte_cgv=True)
            except RegleMetier:
                self.bilan["echecs"] += 1
                return
        self.bilan["commandes"] += 1
        # Paiement (parfois après un ou deux échecs)
        if moyen != "livraison":
            if moyen == "virement" and age < 2 and self.rng.random() < 0.6:
                initier(cde, "virement")  # reste à rapprocher par le comptable
                self.antidater(cde, t)
                return
            operateur = self.rng.choice(["orange", "orange", "moov", "telecel", "wave", "coris"]) if moyen == "mobile_money" else ""
            for _ in range(self.rng.choices([0, 1, 2], weights=[85, 12, 3])[0]):
                p = Paiement.objects.create(commande=cde, moyen=moyen, operateur=operateur, montant=cde.total_ttc, statut="en_attente")
                confirmer(p.reference_interne, f"TX-E-{p.pk}", cde.total_ttc, succes=False,
                          motif=self.rng.choice(["Solde insuffisant", "Délai de validation dépassé", "Code PIN erroné"]))
            p = Paiement.objects.create(commande=cde, moyen="mobile_money" if moyen == "mobile_money" else moyen,
                                        operateur=operateur, montant=cde.total_ttc, statut="en_attente",
                                        reference_virement=f"VIR-{cde.numero}" if moyen == "virement" else "")
            confirmer(p.reference_interne, f"TX-{cde.numero}", cde.total_ttc)
        for sc in cde.sous_commandes.all():
            self.faire_avancer(sc, age)
        self.antidater(cde, t)

    def faire_avancer(self, sc, age):
        """Avance la sous-commande selon son ancienneté (jours)."""
        r = self.rng.random()
        gerant = sc.vendeur.membres.first().utilisateur
        try:
            if age < 0.4:
                if r < 0.5:
                    return
                transitionner(sc, S.ACCEPTEE, gerant)
                return
            if r < 0.04:
                transitionner(sc, S.REFUSEE, gerant, "Rupture de stock chez le vendeur")
                return
            if r < 0.07:
                transitionner(sc, S.ANNULEE, None, "Annulation demandée par l'acheteur")
                return
            transitionner(sc, S.ACCEPTEE, gerant)
            if age < 1.2 and r < 0.5:
                return
            transitionner(sc, S.EXPEDIEE, gerant, transporteur_nom=self.rng.choice(["Coursier RohStore", "DHL Ouaga", "STAF Express"]),
                          numero_suivi=f"SV{sc.pk:06d}")
            if age < 2 and r < 0.6:
                return
            transitionner(sc, S.EN_LIVRAISON, gerant)
            if age < 2.5:
                return
            if self.rng.random() < 0.03:
                transitionner(sc, S.ECHEC_LIVRAISON, gerant, "Destinataire injoignable")
                return
            sc.refresh_from_db()
            transitionner(sc, S.LIVREE, gerant, code=sc.code_livraison)
            if age < 9.5:
                return
            if self.rng.random() < 0.05:
                self.reclamation(sc, resolue=True)
                return
            transitionner(sc, S.CLOTUREE, None, "Délai de réclamation écoulé")
        except RegleMetier as e:
            self.stdout.write(self.style.WARNING(f"{sc.numero} : {e}"))

    def reclamation(self, sc, resolue=False, mediation=False):
        sc.refresh_from_db()
        ligne = sc.lignes.first()
        motif = self.rng.choice(["endommage", "non_conforme", "defectueux", "manquant"])
        r = litiges.ouvrir(sc, sc.commande.acheteur, motif, "Le produit reçu ne correspond pas : voir photos jointes.",
                           self.rng.choice(["remboursement", "echange"]), [(ligne, 1)])
        if mediation:
            # Le vendeur n'a pas répondu dans le délai : l'acheteur saisit RohStore (RET-06)
            Reclamation.objects.filter(pk=r.pk).update(echeance_reponse=self.maintenant - timedelta(hours=2))
            r.refresh_from_db()
            litiges.demander_mediation(r, sc.commande.acheteur)
        elif resolue:
            litiges.appliquer(r, "remboursement_partiel", ligne.total_ttc // max(ligne.quantite, 1), self.admin,
                              "Remboursement accordé après examen des photos.", par_operateur=True)
        return r

    def antidater(self, cde, t):
        """Reporte les horodatages de la commande et de ses suites à la date simulée `t`."""
        decalage = self.maintenant - t
        if decalage < timedelta(minutes=5):
            return
        Commande.objects.filter(pk=cde.pk).update(cree_le=t, paye_le=t + timedelta(minutes=3) if cde.paiements.filter(confirme_le__isnull=False).exists() else None,
                                                  expire_le=t + timedelta(minutes=30))
        Commande.objects.filter(pk=cde.pk, moyen_paiement="livraison").update(paye_le=None)
        for p in Paiement.objects.filter(commande=cde):
            Paiement.objects.filter(pk=p.pk).update(cree_le=t + timedelta(minutes=1),
                                                    confirme_le=(t + timedelta(minutes=3)) if p.confirme_le else None)
        Remboursement.objects.filter(commande=cde).update(cree_le=t + timedelta(days=1))
        for sc in SousCommande.objects.filter(commande=cde):
            jalons = {S.PAYEE: timedelta(minutes=3), S.ACCEPTEE: timedelta(hours=self.rng.uniform(1, 20)),
                      S.EXPEDIEE: timedelta(hours=self.rng.uniform(22, 40)), S.EN_LIVRAISON: timedelta(hours=self.rng.uniform(42, 50)),
                      S.LIVREE: timedelta(hours=self.rng.uniform(52, 70))}
            for h in HistoriqueStatut.objects.filter(sous_commande=sc):
                d = jalons.get(h.vers)
                if d is None:
                    d = timedelta(days=9.5) if h.vers in (S.CLOTUREE, S.REMBOURSEE, S.EN_LITIGE) else timedelta(hours=2)
                HistoriqueStatut.objects.filter(pk=h.pk).update(date=min(t + d, self.maintenant))
            dernier = HistoriqueStatut.objects.filter(sous_commande=sc).order_by("-date").values_list("date", flat=True).first()
            maj = {"cree_le": t, "echeance_acceptation": t + timedelta(hours=24), "modifie_le": dernier or t}
            for champ, statut in (("acceptee_le", S.ACCEPTEE), ("expediee_le", S.EXPEDIEE), ("livree_le", S.LIVREE)):
                if getattr(sc, champ, None) or SousCommande.objects.filter(pk=sc.pk).exclude(**{champ: None}).exists():
                    maj[champ] = min(t + jalons[statut], self.maintenant)
            if "acceptee_le" in maj:
                maj["date_expedition_promise"] = (t + timedelta(days=2)).date()
            if "livree_le" in maj:
                maj["cloture_prevue_le"] = maj["livree_le"] + timedelta(days=7)
            SousCommande.objects.filter(pk=sc.pk).update(**maj)
            Ecriture.objects.filter(sous_commande=sc).update(date=t + timedelta(minutes=3))
            Ecriture.objects.filter(sous_commande=sc, etat="disponible").update(disponible_le=min(t + timedelta(days=10), self.maintenant))
            Facture.objects.filter(sous_commande=sc).update(emise_le=maj.get("livree_le", t))

    # ------------------------------------------------------------------ files d'actions du tableau de bord
    def files_en_attente(self):
        rng = self.rng
        # Réclamations récentes sur des sous-commandes livrées (dans le délai) — dont 3 en médiation
        livrees = list(SousCommande.objects.filter(statut=S.LIVREE, cloture_prevue_le__gt=self.maintenant)[:7])
        for i, sc in enumerate(livrees):
            try:
                r = self.reclamation(sc, mediation=i < 3)
                Reclamation.objects.filter(pk=r.pk).update(cree_le=self.maintenant - timedelta(hours=rng.randint(5, 60)))
            except RegleMetier:
                pass
        # Sous-commandes payées non encore acceptées, dont l'échéance approche
        for acheteur in self.acheteurs[10:14]:
            with transaction.atomic():
                cde = creer_commande(acheteur, self.lignes()[:1], acheteur.adresses.first(), "mobile_money", accepte_cgv=True)
            p = Paiement.objects.create(commande=cde, moyen="mobile_money", operateur="orange", montant=cde.total_ttc, statut="en_attente")
            confirmer(p.reference_interne, f"TX-{cde.numero}", cde.total_ttc)
            self.antidater(cde, self.maintenant - timedelta(hours=rng.uniform(20, 23)))
        # Sous-commandes proches de l'échéance d'acceptation / en retard d'expédition
        for sc in SousCommande.objects.filter(statut=S.PAYEE)[:4]:
            SousCommande.objects.filter(pk=sc.pk).update(echeance_acceptation=self.maintenant + timedelta(hours=rng.uniform(0.5, 3.5)))
        for sc in SousCommande.objects.filter(statut=S.ACCEPTEE)[:3]:
            SousCommande.objects.filter(pk=sc.pk).update(date_expedition_promise=timezone.localdate() - timedelta(days=rng.randint(1, 3)))
        # Pic d'échecs de paiement sur les dernières 24 h (alerte ADM-TB-04)
        cibles = list(Commande.objects.filter(statut_paiement="payee").order_by("-cree_le")[:8])
        for cde in cibles:
            p = Paiement.objects.create(commande=cde, moyen="mobile_money", operateur="moov", montant=cde.total_ttc, statut="en_attente")
            Paiement.objects.filter(pk=p.pk).update(statut="echoue", motif_echec="Service opérateur indisponible",
                                                    cree_le=self.maintenant - timedelta(hours=rng.uniform(0.5, 20)))
        # Candidatures vendeurs
        ouaga = Ville.objects.get(nom="Ouagadougou")
        for nom, statut in (("Sahel Digital", "envoyee"), ("Faso Réseaux Pro", "examen"), ("Koudougou Bureautique", "complements"),
                            ("Banfora Energie Solaire", "envoyee")):
            v, cree = Vendeur.objects.get_or_create(nom_commercial=nom, defaults={
                "raison_sociale": f"{nom} SARL", "rccm": f"BF-OUA-2025-B-{rng.randint(1000, 9999)}", "ifu": f"00{rng.randint(10000, 99999)}X",
                "ville": ouaga, "statut": "candidature", "adresse": "Ouagadougou"})
            if cree:
                u = Utilisateur.objects.create_user(email=f"gerant-{v.slug}@demo.bf", password=MOT_DE_PASSE, prenom="Gérant", nom=nom)
                MembreVendeur.objects.create(vendeur=v, utilisateur=u, role="gerant")
                Candidature.objects.create(vendeur=v, statut=statut, envoyee_le=self.maintenant - timedelta(days=rng.randint(1, 6)),
                                           points_a_corriger=["Joindre le RCCM à jour"] if statut == "complements" else [])
                Vendeur.objects.filter(pk=v.pk).update(cree_le=self.maintenant - timedelta(days=rng.randint(3, 12)))
        v, cree = Vendeur.objects.get_or_create(nom_commercial="Ouaga Discount Info", defaults={
            "raison_sociale": "ODI SARL", "rccm": "BF-OUA-2021-B-0777", "ifu": "00555777Y", "ville": ouaga, "statut": "suspendu",
            "statut_motif": "Taux d'annulation supérieur au seuil de la charte qualité"})
        if cree:
            Entrepot.objects.create(vendeur=v, nom="Dépôt", ville=ouaga, par_defaut=True)
            CompteReversement.objects.create(vendeur=v, type="mobile_money", operateur_mobile="moov", numero="+22676000000",
                                             titulaire="ODI", statut="en_validation")
        # Fiches et offres à modérer
        vendeur = Vendeur.objects.get(nom_commercial="TechBurkina")
        cat = Categorie.objects.get(nom="Ordinateurs portables")
        for titre, ref in (("Asus VivoBook 15 i5 8 Go 512 Go", "X1504VA-NJ"), ("Acer Aspire 3 Ryzen 5 8 Go", "A315-24P"),
                           ("MSI Modern 14 i3 8 Go", "MOD14-C12M")):
            marque, _ = Marque.objects.get_or_create(nom=titre.split()[0])
            p, cree = Produit.objects.get_or_create(reference_fabricant=ref, marque=marque, defaults={
                "titre": titre, "categorie": cat, "statut": "moderation", "cree_par_vendeur": vendeur,
                "description": "Fiche proposée par le vendeur."})
            if cree:
                o = Offre.objects.create(vendeur=vendeur, produit=p, prix_ht=330000, statut="en_attente")
                Stock.objects.create(offre=o, entrepot=vendeur.entrepots.first())
        for o in Offre.objects.filter(statut="active", vendeur__nom_commercial="Bobo Informatique")[:2]:
            Offre.objects.filter(pk=o.pk).update(statut="en_attente", motif_retenue=f"Prix anormal : {int(o.prix_ht * 0.4):,} FCFA HT, 60 % sous le prix médian".replace(",", " "))
        # Avis, notes et questions
        for i, sc in enumerate(SousCommande.objects.filter(statut=S.CLOTUREE).select_related("commande")[:40]):
            ligne = sc.lignes.first()
            if hasattr(ligne, "avis"):
                continue
            note = rng.choices([5, 4, 3, 2, 1], weights=[45, 30, 12, 8, 5])[0]
            AvisProduit.objects.create(
                produit=ligne.produit, auteur=sc.commande.acheteur, ligne_commande=ligne, note=note,
                titre=["Très bon produit", "Conforme à la description", "Correct", "Déçu", "À éviter"][5 - note],
                commentaire="Livraison rapide à Ouagadougou, produit conforme et bien emballé. Je recommande." if note >= 4
                else "Le produit fonctionne mais l'emballage était abîmé à la livraison.",
                recommande=note >= 4, statut=Moderation.EN_ATTENTE if i < 6 else Moderation.PUBLIE)
            if i % 2 == 0 and not hasattr(sc, "note_vendeur"):
                NoteVendeur.objects.create(sous_commande=sc, vendeur=sc.vendeur, auteur=sc.commande.acheteur,
                                           conformite=min(5, note + 1), rapidite=note, communication=4,
                                           statut=Moderation.EN_ATTENTE if i < 4 else Moderation.PUBLIE)
        avis_publie = AvisProduit.objects.filter(statut=Moderation.PUBLIE).first()
        if avis_publie:
            Signalement.objects.get_or_create(avis=avis_publie, auteur=self.acheteurs[3], defaults={"motif": "faux"})
        for texte in ("Est-ce que ce modèle supporte le PoE+ sur tous les ports ?", "La garantie est-elle valable au Burkina ?"):
            Question.objects.get_or_create(produit=Produit.objects.filter(statut="publiee").first(), auteur=self.acheteurs[5],
                                           texte=texte)
        # Tickets service client
        motifs = ["Suivi de livraison", "Problème de paiement", "Facture", "Retour produit", "Compte", "Autre"]
        statuts = ["nouveau", "nouveau", "en_cours", "attente_client", "attente_vendeur", "resolu", "ferme"]
        for i in range(16):
            a = self.acheteurs[1 + i]
            t = Ticket.objects.create(numero=f"TK{timezone.localdate():%y%m}-{900 + i:05d}", demandeur=a, nom=a.nom_complet,
                                      contact=a.email, canal=rng.choice(["formulaire", "email", "whatsapp"]), motif=rng.choice(motifs),
                                      message="Bonjour, je n'ai pas de nouvelles de ma commande, pouvez-vous m'aider ?",
                                      priorite=rng.choice(["basse", "normale", "normale", "haute"]), statut=statuts[i % len(statuts)],
                                      commande=a.commandes.first(), satisfaction=rng.randint(3, 5) if i % len(statuts) >= 5 else None)
            Ticket.objects.filter(pk=t.pk).update(cree_le=self.maintenant - timedelta(days=rng.uniform(0, 20)))
        # Devis confiés à l'équipe commerciale
        produits = list(Produit.objects.filter(statut="publiee")[:6])
        for i, e in enumerate(self.entreprises[:3]):
            acheteur = e.membres.first().utilisateur
            d = DemandeDevis.objects.create(numero=f"DV{timezone.localdate():%y%m}-{100 + i:04d}", acheteur=acheteur, entreprise=e,
                                            nom=f"Équipement salle informatique {i + 1}", confier_rohstore=True, statut="envoyee",
                                            envoyee_le=self.maintenant - timedelta(days=i), budget_indicatif=3_000_000 + i * 1_000_000,
                                            message="Merci de nous faire une offre incluant l'installation.")
            for p in produits[i:i + 3]:
                LigneDemande.objects.create(demande=d, produit=p, designation=p.titre, quantite=rng.choice([5, 10, 20]),
                                            transmise_rohstore=True)
            devis = Devis.objects.create(demande=d, vendeur=None, statut=["a_repondre", "envoye", "modification_demandee"][i],
                                         echeance_reponse=self.maintenant + timedelta(hours=24 - i * 10),
                                         conditions_paiement="50 % à la commande, solde à la livraison")
            self.lignes_devis(devis, d)
        # Cycle de reversement calculé, à valider par le comptable
        try:
            finances.calculer_cycle(timezone.localdate())
        except RegleMetier:
            pass

    @staticmethod
    def lignes_devis(devis, demande):
        from apps.devis.models import LigneDevis

        for l in demande.lignes.select_related("produit"):
            offre = Offre.objects.filter(produit=l.produit, statut="active").order_by("prix_ht").first()
            LigneDevis.objects.create(devis=devis, ligne_demande=l, offre=offre, designation=l.designation, quantite=l.quantite,
                                      prix_unitaire_ht=offre.prix_ht if offre else None, remise_pct=5 if devis.statut != "a_repondre" else 0,
                                      taux_tva=18)

    def contenus(self):
        debut = self.maintenant - timedelta(days=10)
        fin = self.maintenant + timedelta(days=20)
        rohstore = Vendeur.objects.filter(est_operateur=True).first()
        Promotion.objects.get_or_create(nom="Rentrée scolaire — portables", defaults={
            "vendeur": rohstore, "type_remise": "pourcentage", "valeur": 7, "debut": debut, "fin": fin, "active": True,
            "validee_operateur": True})
        Promotion.objects.get_or_create(nom="Vente flash onduleurs", defaults={
            "type_remise": "pourcentage", "valeur": 12, "debut": self.maintenant + timedelta(days=2),
            "fin": self.maintenant + timedelta(days=3), "vente_flash": True, "active": True, "validee_operateur": False,
            "vendeur": Vendeur.objects.get(nom_commercial="TechBurkina")})
        for code, valeur, mini in (("BIENVENUE10", 10, 50000), ("FASO5000", 5000, 150000), ("PRO2026", 5, 500000)):
            CodePromo.objects.get_or_create(code=code, defaults={
                "type_remise": "pourcentage" if valeur < 100 else "montant", "valeur": valeur, "montant_minimum": mini,
                "debut": debut, "fin": fin, "active": True, "premier_achat": code == "BIENVENUE10"})
        self.referentiels_complementaires()
        for terme, n in (("imprimante laser", 42), ("starlink", 31), ("routeur 4g", 27), ("macbook", 19), ("panneau solaire", 15),
                         ("disque ssd 1to", 11), ("caméra ip", 9)):
            RechercheSansResultat.objects.update_or_create(terme=terme, defaults={"nombre": n})

    def referentiels_complementaires(self):
        from apps.catalogue.models import RedirectionRecherche, Synonyme, TermeInterdit
        from apps.finances.models import DerogationCommission
        from apps.livraisons.models import PointRelais, Transporteur

        for termes in ("onduleur, ups, inverseur", "switch, commutateur, hub", "ordinateur portable, laptop, pc portable", "routeur, box"):
            Synonyme.objects.get_or_create(termes=termes)
        for mot, url in (("soldes", "/promotions"), ("apc", "/m/apc"), ("ubiquiti", "/m/ubiquiti")):
            RedirectionRecherche.objects.get_or_create(mot_cle=mot, defaults={"url": url})
        for terme in ("contrefaçon", "copie conforme", "cracké"):
            TermeInterdit.objects.get_or_create(terme=terme)
        for nom, tel in (("Coursier RohStore", "+22625300000"), ("DHL Ouagadougou", "+22625301010"), ("STAF Express", "+22625302020")):
            Transporteur.objects.get_or_create(nom=nom, defaults={"telephone": tel, "actif": True})
        villes = {v.nom: v for v in Ville.objects.all()}
        for nom, ville, adresse in (("Relais Zogona", "Ouagadougou", "Avenue Charles de Gaulle, Zogona"),
                                    ("Relais Ouaga 2000", "Ouagadougou", "Boulevard Mouammar Kadhafi"),
                                    ("Relais Koko", "Bobo-Dioulasso", "Rue du marché, Koko")):
            PointRelais.objects.get_or_create(nom=nom, defaults={"ville": villes[ville], "adresse": adresse,
                                                                 "horaires": "Lun–sam 8 h–19 h", "actif": True})
        tech = Vendeur.objects.filter(nom_commercial="TechBurkina").first()
        info = Categorie.objects.filter(nom="Informatique").first()
        if tech:
            DerogationCommission.objects.get_or_create(vendeur=tech, categorie=info, defaults={
                "taux": 7, "debut": timezone.localdate() - timedelta(days=30), "fin": timezone.localdate() + timedelta(days=60)})
