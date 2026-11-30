from rest_framework import serializers

from .models import Avoir, Paiement, Remboursement


class PaiementSerializer(serializers.ModelSerializer):
    commande = serializers.CharField(source="commande.numero")

    class Meta:
        model = Paiement
        fields = ["id", "reference_interne", "commande", "moyen", "operateur", "numero_masque", "montant", "frais_passerelle",
                  "reference_transaction", "reference_virement", "banque", "statut", "motif_echec", "cree_le", "confirme_le"]


class RemboursementSerializer(serializers.ModelSerializer):
    commande = serializers.CharField(source="commande.numero")

    class Meta:
        model = Remboursement
        fields = ["id", "commande", "sous_commande", "montant", "moyen", "motif", "automatique", "statut", "reference",
                  "cree_le", "execute_le"]


class AvoirSerializer(serializers.ModelSerializer):
    class Meta:
        model = Avoir
        fields = ["id", "montant", "solde", "expire_le", "origine", "cree_le"]
