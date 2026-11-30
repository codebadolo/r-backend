from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.comptes.telephone import masquer_telephone
from apps.core import parametres

from .models import Commande, Facture, HistoriqueStatut, LigneCommande, SousCommande


class LigneCommandeSerializer(serializers.ModelSerializer):
    produit_slug = serializers.CharField(source="produit.slug", read_only=True)

    class Meta:
        model = LigneCommande
        fields = ["id", "produit", "produit_slug", "titre", "reference_fabricant", "reference_vendeur", "etat", "quantite",
                  "quantite_refusee", "prix_public_ht", "prix_unitaire_ht", "taux_tva", "total_ht", "total_tva",
                  "total_ttc", "numeros_serie"]


class HistoriqueSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoriqueStatut
        fields = ["de", "vers", "motif", "date"]


class SousCommandeAcheteurSerializer(serializers.ModelSerializer):
    vendeur = serializers.SerializerMethodField()
    lignes = LigneCommandeSerializer(many=True, read_only=True)
    historique = HistoriqueSerializer(many=True, read_only=True)
    statut_acheteur = serializers.CharField(read_only=True)
    code_livraison = serializers.SerializerMethodField()

    class Meta:
        model = SousCommande
        fields = ["id", "numero", "vendeur", "statut", "statut_acheteur", "lignes", "mode_livraison_nom",
                  "frais_livraison_ttc", "total_articles_ttc", "remise_ttc", "total_ttc", "montant_rembourse",
                  "date_livraison_min", "date_livraison_max", "transporteur_nom", "numero_suivi", "code_livraison",
                  "expediee_le", "livree_le", "cloture_prevue_le", "annulation_demandee", "historique"]

    def get_vendeur(self, obj):
        return {"id": obj.vendeur_id, "nom": obj.vendeur.nom_commercial, "slug": obj.vendeur.slug}

    def get_code_livraison(self, obj):
        # SUI-04 : code visible par l'acheteur une fois la sous-commande acceptée
        return obj.code_livraison if obj.statut in ("acceptee", "expediee", "en_livraison", "disponible_retrait", "echec_livraison") else None


class CommandeSerializer(serializers.ModelSerializer):
    sous_commandes = SousCommandeAcheteurSerializer(many=True, read_only=True)
    statut_global = serializers.CharField(read_only=True)
    passee_par = serializers.CharField(source="acheteur.nom_complet", read_only=True)

    class Meta:
        model = Commande
        fields = ["id", "numero", "cree_le", "passee_par", "entreprise", "statut_global", "statut_paiement", "moyen_paiement",
                  "approbation", "adresse_livraison", "adresse_facturation", "reference_client", "total_ht", "total_tva",
                  "total_livraison", "total_remise", "total_ttc", "expire_le", "paye_le", "sous_commandes"]


class CommandeListeSerializer(serializers.ModelSerializer):
    statut_global = serializers.CharField(read_only=True)
    nb_vendeurs = serializers.SerializerMethodField()

    class Meta:
        model = Commande
        fields = ["id", "numero", "cree_le", "total_ttc", "statut_global", "statut_paiement", "moyen_paiement", "nb_vendeurs"]

    def get_nb_vendeurs(self, obj):
        return obj.sous_commandes.count()


class SousCommandeVendeurSerializer(serializers.ModelSerializer):
    """VCD-03 ; SEC-05 : coordonnées visibles après acceptation, masquées 30 jours après clôture."""

    lignes = LigneCommandeSerializer(many=True, read_only=True)
    historique = HistoriqueSerializer(many=True, read_only=True)
    acheteur = serializers.SerializerMethodField()
    adresse = serializers.SerializerMethodField()
    net_vendeur = serializers.IntegerField(read_only=True)
    reference_client = serializers.CharField(source="commande.reference_client", read_only=True)
    date_commande = serializers.DateTimeField(source="commande.cree_le", read_only=True)

    class Meta:
        model = SousCommande
        fields = ["id", "numero", "date_commande", "statut", "acheteur", "adresse", "lignes", "mode_livraison_type",
                  "mode_livraison_nom", "frais_livraison_ttc", "total_articles_ttc", "remise_ttc", "total_ttc",
                  "commission_taux", "commission_montant", "net_vendeur", "paiement_a_la_livraison",
                  "echeance_acceptation", "date_expedition_promise", "reference_client", "transporteur_nom",
                  "numero_suivi", "nb_colis", "entrepot", "annulation_demandee", "annulation_motif", "historique"]

    def _visible(self, obj):
        if obj.statut in ("attente_paiement", "payee", "refusee", "expiree", "annulee"):
            return False
        limite = timedelta(days=parametres.get("masquage_donnees_acheteur_jours"))
        if obj.statut in ("cloturee", "remboursee") and obj.modifie_le < timezone.now() - limite:
            return False
        return True

    def get_acheteur(self, obj):
        a = obj.commande.adresse_livraison
        return {"nom": a.get("destinataire"), "ville": a.get("ville")}

    def get_adresse(self, obj):
        a = dict(obj.commande.adresse_livraison)
        if not self._visible(obj):
            return {"ville": a.get("ville"), "quartier": a.get("quartier"),
                    "telephone": masquer_telephone(a.get("telephone", ""))}
        return a


class FactureSerializer(serializers.ModelSerializer):
    class Meta:
        model = Facture
        fields = ["id", "type", "numero", "sous_commande", "facture_origine", "emetteur", "destinataire", "lignes",
                  "total_ht", "total_tva", "total_ttc", "tva_par_taux", "moyen_paiement", "reference_client", "emise_le",
                  "certification", "identifiant_fec", "qr_code_fec"]


class FactureAdminSerializer(serializers.ModelSerializer):
    """ADM-FAC : consultation seule (une facture émise n'est jamais modifiée)."""

    emetteur_nom = serializers.SerializerMethodField()
    destinataire_nom = serializers.SerializerMethodField()
    sous_commande_numero = serializers.CharField(source="sous_commande.numero", default=None, read_only=True)
    facture_origine_numero = serializers.CharField(source="facture_origine.numero", default=None, read_only=True)

    class Meta:
        model = Facture
        fields = ["id", "type", "numero", "emetteur_vendeur", "emetteur_nom", "destinataire_nom", "sous_commande",
                  "sous_commande_numero", "facture_origine_numero", "emetteur", "destinataire", "lignes", "total_ht",
                  "total_tva", "total_ttc", "tva_par_taux", "moyen_paiement", "reference_client", "emise_le",
                  "certification", "identifiant_fec", "certifiee_le"]
        read_only_fields = fields

    def get_emetteur_nom(self, obj):
        return (obj.emetteur or {}).get("raison_sociale") or (obj.emetteur_vendeur.nom_commercial if obj.emetteur_vendeur_id else "RohStore")

    def get_destinataire_nom(self, obj):
        d = obj.destinataire or {}
        return d.get("raison_sociale") or d.get("nom") or d.get("destinataire") or ""
