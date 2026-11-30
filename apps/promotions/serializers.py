from rest_framework import serializers

from .models import CodePromo, Promotion


class PromotionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Promotion
        fields = ["id", "nom", "vendeur", "type_remise", "valeur", "offres", "produits", "categories", "marques",
                  "vendeurs_cibles", "quantite_min", "type_client", "debut", "fin", "financeur", "part_operateur_pct",
                  "vente_flash", "stock_promo", "vendu_promo", "active", "validee_operateur"]
        read_only_fields = ["vendeur", "vendu_promo"]

    def validate(self, data):
        if data.get("debut") and data.get("fin") and data["fin"] <= data["debut"]:
            raise serializers.ValidationError("La date de fin doit suivre la date de début.")
        if data.get("type_remise") == "pourcentage" and not (0 < data.get("valeur", 0) < 100):
            raise serializers.ValidationError({"valeur": "Pourcentage entre 0 et 100."})
        return data


class CodePromoSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodePromo
        fields = ["id", "code", "vendeur", "type_remise", "valeur", "montant_minimum", "utilisations_max",
                  "utilisations_par_client", "premier_achat", "categories", "debut", "fin", "cumulable", "financeur", "active"]
        read_only_fields = ["vendeur"]
