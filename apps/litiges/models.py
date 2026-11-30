"""Réclamations et litiges (RET, VLT, ADM-SAV-05/06) ; tickets du service client (ADM-SAV-01)."""
from django.conf import settings
from django.db import models

from apps.core.models import ModeleHorodate


class Reclamation(ModeleHorodate):
    class Motif(models.TextChoices):
        NON_RECU = "non_recu", "Non reçu"
        ENDOMMAGE = "endommage", "Produit endommagé"
        NON_CONFORME = "non_conforme", "Non conforme à la description"
        DEFECTUEUX = "defectueux", "Produit défectueux"
        MANQUANT = "manquant", "Article manquant"
        ERREUR = "erreur", "Erreur de produit"
        RETRACTATION = "retractation", "Rétractation / changement d'avis"

    class Solution(models.TextChoices):
        REMBOURSEMENT = "remboursement", "Remboursement"
        ECHANGE = "echange", "Échange"
        REPARATION = "reparation", "Réparation"
        AVOIR = "avoir", "Avoir"

    class Statut(models.TextChoices):
        OUVERTE = "ouverte", "Ouverte"
        ATTENTE_VENDEUR = "attente_vendeur", "En attente du vendeur"
        PROPOSITION = "proposition", "Proposition du vendeur"
        RETOUR_EN_COURS = "retour_en_cours", "Retour en cours"
        MEDIATION = "mediation", "En médiation RohStore"
        RESOLUE = "resolue", "Résolue"
        REJETEE = "rejetee", "Rejetée"
        FERMEE = "fermee", "Fermée"

    STATUTS_OUVERTS = (Statut.OUVERTE, Statut.ATTENTE_VENDEUR, Statut.PROPOSITION, Statut.RETOUR_EN_COURS, Statut.MEDIATION)
    # Frais de retour à la charge du vendeur pour ces motifs (RET règles)
    MOTIFS_VENDEUR_EN_TORT = (Motif.NON_RECU, Motif.ENDOMMAGE, Motif.NON_CONFORME, Motif.DEFECTUEUX, Motif.MANQUANT, Motif.ERREUR)

    numero = models.CharField(max_length=30, unique=True)
    sous_commande = models.ForeignKey("commandes.SousCommande", on_delete=models.PROTECT, related_name="reclamations")
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reclamations")
    motif = models.CharField(max_length=20, choices=Motif.choices)
    description = models.TextField()
    solution_souhaitee = models.CharField(max_length=20, choices=Solution.choices)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.ATTENTE_VENDEUR, db_index=True)
    echeance_reponse = models.DateTimeField(null=True, blank=True)
    garantie = models.BooleanField(default=False, help_text="RET-08 : demande de prise en charge en garantie")
    # Décision (ADM-SAV-06)
    decision = models.CharField(max_length=30, blank=True)
    montant_rembourse = models.PositiveBigIntegerField(default=0)
    frais_a_charge = models.CharField(max_length=20, blank=True)
    motif_decision = models.TextField(blank=True)
    decide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decide_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "réclamation"


class LigneReclamation(models.Model):
    reclamation = models.ForeignKey(Reclamation, on_delete=models.CASCADE, related_name="lignes")
    ligne_commande = models.ForeignKey("commandes.LigneCommande", on_delete=models.PROTECT)
    quantite = models.PositiveIntegerField()


class PieceReclamation(models.Model):
    reclamation = models.ForeignKey(Reclamation, on_delete=models.CASCADE, related_name="pieces")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fichier = models.FileField(upload_to="reclamations/")
    date = models.DateTimeField(auto_now_add=True)


class Proposition(ModeleHorodate):
    """RET-04 / VLT-02."""

    class Type(models.TextChoices):
        REMBOURSEMENT_TOTAL = "remboursement_total", "Remboursement total"
        REMBOURSEMENT_PARTIEL = "remboursement_partiel", "Remboursement partiel"
        ECHANGE = "echange", "Échange"
        REPARATION = "reparation", "Réparation"
        RETOUR = "retour", "Retour du produit avant décision"
        REFUS = "refus", "Refus motivé"

    reclamation = models.ForeignKey(Reclamation, on_delete=models.CASCADE, related_name="propositions")
    type = models.CharField(max_length=30, choices=Type.choices)
    montant = models.PositiveBigIntegerField(default=0)
    message = models.TextField()
    statut = models.CharField(max_length=20, choices=[("en_attente", "En attente"), ("acceptee", "Acceptée"),
                                                      ("refusee", "Refusée")], default="en_attente")
    motif_refus_acheteur = models.TextField(blank=True)


class MessageReclamation(models.Model):
    """Historique des échanges ; un message de l'opérateur est marqué « RohStore » (MSG-06)."""

    reclamation = models.ForeignKey(Reclamation, on_delete=models.CASCADE, related_name="messages")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=20, choices=[("acheteur", "Acheteur"), ("vendeur", "Vendeur"), ("rohstore", "RohStore")])
    texte = models.TextField()
    interne = models.BooleanField(default=False, help_text="Note interne non visible des parties")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]


class Ticket(ModeleHorodate):
    """ADM-SAV-01."""

    class Statut(models.TextChoices):
        NOUVEAU = "nouveau", "Nouveau"
        EN_COURS = "en_cours", "En cours"
        ATTENTE_CLIENT = "attente_client", "En attente du client"
        ATTENTE_VENDEUR = "attente_vendeur", "En attente du vendeur"
        RESOLU = "resolu", "Résolu"
        FERME = "ferme", "Fermé"

    numero = models.CharField(max_length=30, unique=True)
    demandeur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="tickets")
    nom = models.CharField(max_length=150, blank=True)
    contact = models.CharField(max_length=254, blank=True)
    canal = models.CharField(max_length=20, choices=[("formulaire", "Formulaire"), ("email", "E-mail"), ("whatsapp", "WhatsApp"),
                                                     ("telephone", "Téléphone")], default="formulaire")
    motif = models.CharField(max_length=100)
    commande = models.ForeignKey("commandes.Commande", null=True, blank=True, on_delete=models.SET_NULL)
    message = models.TextField()
    piece_jointe = models.FileField(upload_to="tickets/", null=True, blank=True)
    priorite = models.CharField(max_length=10, choices=[("basse", "Basse"), ("normale", "Normale"), ("haute", "Haute")], default="normale")
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.NOUVEAU)
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="tickets_assignes")
    satisfaction = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
