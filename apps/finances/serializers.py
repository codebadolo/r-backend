from rest_framework import serializers

from .models import CycleReversement, DerogationCommission, Ecriture, Reversement, TauxCommission


class EcritureSerializer(serializers.ModelSerializer):
    sous_commande = serializers.CharField(source="sous_commande.numero", default=None)

    class Meta:
        model = Ecriture
        fields = ["id", "date", "type", "libelle", "montant", "etat", "sous_commande", "taux", "reversement", "disponible_le"]


class ReversementSerializer(serializers.ModelSerializer):
    vendeur_nom = serializers.CharField(source="vendeur.nom_commercial", read_only=True)

    class Meta:
        model = Reversement
        fields = ["id", "cycle", "vendeur", "vendeur_nom", "montant", "compte", "statut", "reference", "motif_echec",
                  "execute_le", "cree_le"]


class CycleSerializer(serializers.ModelSerializer):
    reversements = ReversementSerializer(many=True, read_only=True)

    class Meta:
        model = CycleReversement
        fields = ["id", "date", "statut", "total", "valide_par", "second_validateur", "execute_le", "reversements"]


class TauxCommissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TauxCommission
        fields = ["id", "categorie", "taux", "date_effet"]


class DerogationSerializer(serializers.ModelSerializer):
    class Meta:
        model = DerogationCommission
        fields = ["id", "vendeur", "categorie", "taux", "debut", "fin"]
