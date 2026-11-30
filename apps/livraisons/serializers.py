from rest_framework import serializers

from .models import Livreur, ModeLivraison, PointRelais, TentativeLivraison, TrancheTarif, Transporteur


class TrancheTarifSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrancheTarif
        fields = ["id", "borne_min", "borne_max", "prix"]


class ModeLivraisonSerializer(serializers.ModelSerializer):
    tranches = TrancheTarifSerializer(many=True, required=False)

    class Meta:
        model = ModeLivraison
        fields = ["id", "type", "nom", "villes", "quartiers_exclus", "type_tarif", "tarif_fixe", "gratuit_a_partir_de",
                  "delai_jours", "heure_limite", "actif", "tranches"]

    def _tranches(self, mode, tranches):
        if tranches is not None:
            mode.tranches.all().delete()
            TrancheTarif.objects.bulk_create([TrancheTarif(mode=mode, **t) for t in tranches])

    def create(self, data):
        tranches = data.pop("tranches", None)
        mode = super().create(data)
        self._tranches(mode, tranches)
        return mode

    def update(self, instance, data):
        tranches = data.pop("tranches", None)
        mode = super().update(instance, data)
        self._tranches(mode, tranches)
        return mode


class PointRelaisSerializer(serializers.ModelSerializer):
    class Meta:
        model = PointRelais
        fields = ["id", "nom", "ville", "adresse", "repere", "horaires", "telephone", "capacite", "actif"]


class TransporteurSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transporteur
        fields = ["id", "nom", "telephone", "email", "format_suivi", "url_suivi", "actif"]


class LivreurSerializer(serializers.ModelSerializer):
    class Meta:
        model = Livreur
        fields = ["id", "nom", "telephone", "actif"]


class TentativeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TentativeLivraison
        fields = ["id", "motif", "commentaire", "nouvelle_date", "date"]
