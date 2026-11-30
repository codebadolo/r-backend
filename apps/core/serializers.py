from rest_framework import serializers

from . import models


class PaysSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Pays
        fields = ["id", "nom", "code"]


class QuartierSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Quartier
        fields = ["id", "nom", "ville", "zone"]


class VilleSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Ville
        fields = ["id", "nom", "pays", "zone", "active", "ordre"]


class ReferentielSimpleSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    nom = serializers.CharField()


class MotifSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Motif
        fields = ["id", "usage", "code", "libelle", "actif"]


class ParametreSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Parametre
        fields = ["id", "cle", "valeur", "groupe", "description", "modifie_le"]


class DocumentLegalSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.DocumentLegal
        fields = ["id", "type", "version", "contenu", "en_vigueur_le"]


class JournalAuditSerializer(serializers.ModelSerializer):
    auteur = serializers.StringRelatedField()

    class Meta:
        model = models.JournalAudit
        fields = ["id", "date", "auteur", "action", "objet_type", "objet_id", "motif", "donnees", "ip"]
