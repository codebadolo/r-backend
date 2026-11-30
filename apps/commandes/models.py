"""
Commandes (CDE, SUI, VCD, ADM-CDE, section 6.1).

Commande = ensemble des achats payés en une fois. Sous-commande = partie d'une commande qui concerne
un seul vendeur ; unité de préparation, d'expédition, de facturation et de reversement.
"""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class StatutSC(models.TextChoices):
    ATTENTE_PAIEMENT = "attente_paiement", "En attente de paiement"
    PAYEE = "payee", "Payée"
    ACCEPTEE = "acceptee", "Acceptée"
    REFUSEE = "refusee", "Refusée"
    EXPIREE = "expiree", "Expirée"
    ANNULEE = "annulee", "Annulée"
    EXPEDIEE = "expediee", "Expédiée"
    EN_LIVRAISON = "en_livraison", "En livraison"
    DISPONIBLE_RETRAIT = "disponible_retrait", "Disponible au retrait"
    ECHEC_LIVRAISON = "echec_livraison", "Échec de livraison"
    LIVREE = "livree", "Livrée"
    EN_LITIGE = "en_litige", "En litige"
    CLOTUREE = "cloturee", "Clôturée"
    REMBOURSEE = "remboursee", "Remboursée"


# Libellés affichés à l'acheteur (SUI, tableau « Statuts affichés à l'acheteur »)
STATUT_ACHETEUR = {
    StatutSC.ATTENTE_PAIEMENT: "En attente de paiement",
    StatutSC.PAYEE: "Confirmée",
    StatutSC.ACCEPTEE: "En préparation",
    StatutSC.EXPEDIEE: "Expédiée",
    StatutSC.EN_LIVRAISON: "En cours de livraison",
    StatutSC.ECHEC_LIVRAISON: "En cours de livraison",
    StatutSC.DISPONIBLE_RETRAIT: "Prête à retirer",
    StatutSC.LIVREE: "Livrée",
    StatutSC.CLOTUREE: "Terminée",
    StatutSC.ANNULEE: "Annulée",
    StatutSC.REFUSEE: "Annulée",
    StatutSC.EXPIREE: "Annulée",
    StatutSC.EN_LITIGE: "Réclamation en cours",
    StatutSC.REMBOURSEE: "Remboursée",
}

# Ordre d'avancement pour le statut global (« statut de la sous-commande la moins avancée »)
AVANCEMENT = [
    StatutSC.ATTENTE_PAIEMENT, StatutSC.PAYEE, StatutSC.ACCEPTEE, StatutSC.EXPEDIEE, StatutSC.ECHEC_LIVRAISON,
    StatutSC.EN_LIVRAISON, StatutSC.DISPONIBLE_RETRAIT, StatutSC.LIVREE, StatutSC.EN_LITIGE, StatutSC.CLOTUREE,
]


class Commande(ModeleHorodate):
    class StatutPaiement(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        PAYEE = "payee", "Payée"
        A_LA_LIVRAISON = "a_la_livraison", "À la livraison"
        EXPIREE = "expiree", "Expirée"
        REMBOURSEE = "remboursee", "Remboursée"
        PARTIELLEMENT_REMBOURSEE = "partiellement_remboursee", "Partiellement remboursée"

    class Approbation(models.TextChoices):
        NON_REQUISE = "non_requise", "Non requise"
        EN_ATTENTE = "en_attente", "En attente d'approbation"
        APPROUVEE = "approuvee", "Approuvée"
        REFUSEE = "refusee", "Refusée"

    class MoyenPaiement(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        CARTE = "carte", "Carte bancaire"
        VIREMENT = "virement", "Virement bancaire"
        LIVRAISON = "livraison", "Paiement à la livraison"
        BON_COMMANDE = "bon_commande", "Bon de commande administratif"

    numero = models.CharField(max_length=30, unique=True)
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="commandes")
    entreprise = models.ForeignKey("comptes.Entreprise", null=True, blank=True, on_delete=models.PROTECT, related_name="commandes")
    adresse_livraison = models.JSONField()
    adresse_facturation = models.JSONField()
    reference_client = models.CharField(max_length=100, blank=True, help_text="CDE-10 : votre référence / bon de commande")
    moyen_paiement = models.CharField(max_length=20, choices=MoyenPaiement.choices)
    statut_paiement = models.CharField(max_length=30, choices=StatutPaiement.choices, default=StatutPaiement.EN_ATTENTE)
    approbation = models.CharField(max_length=20, choices=Approbation.choices, default=Approbation.NON_REQUISE)
    approuve_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    total_ht = models.PositiveBigIntegerField(default=0)
    total_tva = models.PositiveBigIntegerField(default=0)
    total_livraison = models.PositiveBigIntegerField(default=0)
    total_remise = models.PositiveBigIntegerField(default=0)
    total_ttc = models.PositiveBigIntegerField(default=0)
    code_promo = models.ForeignKey("promotions.CodePromo", null=True, blank=True, on_delete=models.SET_NULL)
    expire_le = models.DateTimeField(null=True, blank=True, help_text="Fin de réservation du stock si non payée")
    cgv_documents = models.JSONField(default=list, blank=True, help_text="CDE-11 : versions acceptées")
    cgv_acceptees_le = models.DateTimeField(null=True, blank=True)
    devis = models.ForeignKey("devis.Devis", null=True, blank=True, on_delete=models.SET_NULL, related_name="commandes")
    paye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return self.numero

    @property
    def statut_global(self):
        """SUI : statut de la sous-commande la moins avancée, ou « Partiellement … »."""
        scs = list(self.sous_commandes.all())
        actives = [sc for sc in scs if sc.statut in AVANCEMENT]
        if not actives:
            statuts = {sc.statut for sc in scs}
            if statuts == {StatutSC.REMBOURSEE}:
                return STATUT_ACHETEUR[StatutSC.REMBOURSEE]
            return STATUT_ACHETEUR[StatutSC.ANNULEE]
        moins = min(actives, key=lambda sc: AVANCEMENT.index(sc.statut))
        statuts = {sc.statut for sc in actives}
        if len(statuts) > 1:
            if StatutSC.EXPEDIEE in statuts or StatutSC.EN_LIVRAISON in statuts:
                return "Partiellement expédiée"
            if StatutSC.LIVREE in statuts or StatutSC.CLOTUREE in statuts:
                return "Partiellement livrée"
        return STATUT_ACHETEUR[moins.statut]


class SousCommande(ModeleHorodate):
    commande = models.ForeignKey(Commande, on_delete=models.CASCADE, related_name="sous_commandes")
    vendeur = models.ForeignKey("vendeurs.Vendeur", on_delete=models.PROTECT, related_name="sous_commandes")
    numero = models.CharField(max_length=40, unique=True)
    statut = models.CharField(max_length=30, choices=StatutSC.choices, default=StatutSC.ATTENTE_PAIEMENT, db_index=True)
    # Livraison choisie
    mode_livraison = models.ForeignKey("livraisons.ModeLivraison", null=True, blank=True, on_delete=models.SET_NULL)
    mode_livraison_type = models.CharField(max_length=20, blank=True)
    mode_livraison_nom = models.CharField(max_length=150, blank=True)
    point_relais = models.ForeignKey("livraisons.PointRelais", null=True, blank=True, on_delete=models.SET_NULL)
    frais_livraison_ttc = models.PositiveBigIntegerField(default=0)
    date_livraison_min = models.DateField(null=True, blank=True)
    date_livraison_max = models.DateField(null=True, blank=True)
    # Montants (figés au paiement — 6.1)
    total_articles_ht = models.PositiveBigIntegerField(default=0)
    total_articles_tva = models.PositiveBigIntegerField(default=0)
    total_articles_ttc = models.PositiveBigIntegerField(default=0)
    remise_ttc = models.PositiveBigIntegerField(default=0)
    remise_operateur_ttc = models.PositiveBigIntegerField(default=0, help_text="Part de remise financée par RohStore")
    total_ttc = models.PositiveBigIntegerField(default=0)
    commission_taux = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    commission_montant = models.PositiveBigIntegerField(default=0)
    montant_rembourse = models.PositiveBigIntegerField(default=0)
    paiement_a_la_livraison = models.BooleanField(default=False)
    encaisse_livraison = models.PositiveBigIntegerField(null=True, blank=True)
    encaisse_moyen = models.CharField(max_length=20, blank=True)
    # Échéances
    echeance_acceptation = models.DateTimeField(null=True, blank=True)
    relance_envoyee = models.BooleanField(default=False)
    date_expedition_promise = models.DateField(null=True, blank=True)
    cloture_prevue_le = models.DateTimeField(null=True, blank=True, help_text="Fin du délai de réclamation")
    # Expédition / livraison (VCD-06..10)
    entrepot = models.ForeignKey("vendeurs.Entrepot", null=True, blank=True, on_delete=models.SET_NULL)
    transporteur = models.ForeignKey("livraisons.Transporteur", null=True, blank=True, on_delete=models.SET_NULL)
    transporteur_nom = models.CharField(max_length=150, blank=True)
    numero_suivi = models.CharField(max_length=100, blank=True)
    nb_colis = models.PositiveSmallIntegerField(default=1)
    livreur = models.ForeignKey("livraisons.Livreur", null=True, blank=True, on_delete=models.SET_NULL)
    code_livraison = models.CharField(max_length=6, blank=True)
    preuve_livraison = models.ImageField(upload_to="commandes/preuves/", null=True, blank=True)
    acceptee_le = models.DateTimeField(null=True, blank=True)
    expediee_le = models.DateTimeField(null=True, blank=True)
    livree_le = models.DateTimeField(null=True, blank=True)
    # Annulation demandée (SUI-06 / VCD-12)
    annulation_demandee = models.BooleanField(default=False)
    annulation_motif = models.TextField(blank=True)
    motif_refus = models.TextField(blank=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "sous-commande"

    def __str__(self):
        return self.numero

    @property
    def statut_acheteur(self):
        return STATUT_ACHETEUR.get(self.statut, self.get_statut_display())

    @property
    def net_vendeur(self):
        return self.total_ttc - self.commission_montant


class LigneCommande(models.Model):
    sous_commande = models.ForeignKey(SousCommande, on_delete=models.CASCADE, related_name="lignes")
    offre = models.ForeignKey("offres.Offre", on_delete=models.PROTECT, related_name="lignes_commande")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT, related_name="+")
    # Instantané (la fiche ou l'offre peuvent changer ensuite)
    titre = models.CharField(max_length=500)
    reference_fabricant = models.CharField(max_length=100, blank=True)
    reference_vendeur = models.CharField(max_length=100, blank=True)
    etat = models.CharField(max_length=20)
    quantite = models.PositiveIntegerField()
    quantite_refusee = models.PositiveIntegerField(default=0)
    prix_public_ht = models.PositiveBigIntegerField()
    prix_unitaire_ht = models.PositiveBigIntegerField(help_text="Après prix dégressif, promotion ou prix négocié")
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2)
    total_ht = models.PositiveBigIntegerField()
    total_tva = models.PositiveBigIntegerField()
    total_ttc = models.PositiveBigIntegerField()
    commission_taux = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    commission_montant = models.PositiveBigIntegerField(default=0)
    promotion = models.ForeignKey("promotions.Promotion", null=True, blank=True, on_delete=models.SET_NULL)
    remise_operateur_ttc = models.PositiveBigIntegerField(default=0)
    allocation = models.JSONField(default=dict, blank=True, help_text="{stock_id: quantité} réservée par entrepôt")
    numeros_serie = models.JSONField(default=list, blank=True)

    @property
    def quantite_effective(self):
        return self.quantite - self.quantite_refusee


class HistoriqueStatut(models.Model):
    """SUI-02 / ADM-CDE-02 : historique horodaté (qui, quoi, quand)."""

    sous_commande = models.ForeignKey(SousCommande, on_delete=models.CASCADE, related_name="historique")
    de = models.CharField(max_length=30, blank=True)
    vers = models.CharField(max_length=30)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    motif = models.TextField(blank=True)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "pk"]


class Facture(models.Model):
    """
    ADM-FAC : une facture par sous-commande au nom du vendeur ; numérotation continue et sans trou
    par émetteur ; aucune facture émise ne peut être modifiée ni supprimée (les corrections passent par un avoir).
    """

    class Type(models.TextChoices):
        VENTE = "vente", "Facture de vente"
        AVOIR = "avoir", "Avoir"
        COMMISSION = "commission", "Facture de commission"

    class Certification(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        CERTIFIEE = "certifiee", "Certifiée"
        ECHEC = "echec", "Échec de certification"

    type = models.CharField(max_length=20, choices=Type.choices, default=Type.VENTE)
    numero = models.CharField(max_length=40)
    emetteur_vendeur = models.ForeignKey("vendeurs.Vendeur", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="factures", help_text="Vide = RohStore")
    sous_commande = models.ForeignKey(SousCommande, null=True, blank=True, on_delete=models.PROTECT, related_name="factures")
    facture_origine = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="avoirs")
    emetteur = models.JSONField(help_text="Raison sociale, adresse, RCCM, IFU, régime fiscal")
    destinataire = models.JSONField()
    lignes = models.JSONField()
    total_ht = models.BigIntegerField()
    total_tva = models.BigIntegerField()
    total_ttc = models.BigIntegerField()
    tva_par_taux = models.JSONField(default=dict)
    moyen_paiement = models.CharField(max_length=50, blank=True)
    reference_client = models.CharField(max_length=100, blank=True)
    emise_le = models.DateTimeField(auto_now_add=True)
    certification = models.CharField(max_length=20, choices=Certification.choices, default=Certification.EN_ATTENTE)
    identifiant_fec = models.CharField(max_length=100, blank=True)
    qr_code_fec = models.TextField(blank=True)
    certifiee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-emise_le"]
        constraints = [
            models.UniqueConstraint(fields=["emetteur_vendeur", "numero"], name="numero_facture_unique_par_emetteur"),
        ]

    def __str__(self):
        return self.numero

    def save(self, *args, **kwargs):
        if self.pk:
            champs_fec = {"certification", "identifiant_fec", "qr_code_fec", "certifiee_le"}
            if not set(kwargs.get("update_fields") or []) <= champs_fec or not kwargs.get("update_fields"):
                raise ValueError("Une facture émise ne peut pas être modifiée (seule la certification FEC peut être complétée).")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une facture émise ne peut pas être supprimée.")
