from rest_framework import serializers

from .models import AvisProduit, NoteVendeur, Question, Reponse


class AvisProduitSerializer(serializers.ModelSerializer):
    auteur = serializers.SerializerMethodField()
    achat_verifie = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()

    class Meta:
        model = AvisProduit
        fields = ["id", "produit", "ligne_commande", "auteur", "note", "titre", "commentaire", "points_positifs",
                  "points_negatifs", "recommande", "achat_verifie", "photos", "statut", "motif_refus", "reponse_vendeur",
                  "reponse_le", "nb_utile", "cree_le"]
        read_only_fields = ["produit", "statut", "motif_refus", "reponse_vendeur", "reponse_le", "nb_utile"]

    def get_auteur(self, obj):
        return f"{obj.auteur.prenom} {obj.auteur.nom[:1]}.".strip()

    def get_achat_verifie(self, obj):
        return True

    def get_photos(self, obj):
        return [p.image.url for p in obj.photos.all()]

    def validate_ligne_commande(self, ligne):
        user = self.context["request"].user
        sc = ligne.sous_commande
        if sc.commande.acheteur_id != user.id:
            raise serializers.ValidationError("Cet article ne fait pas partie de vos commandes.")
        if sc.statut not in ("livree", "cloturee"):
            raise serializers.ValidationError("Vous pourrez donner votre avis après la livraison.")
        if AvisProduit.objects.filter(ligne_commande=ligne).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Vous avez déjà donné votre avis sur cet article.")
        return ligne


class NoteVendeurSerializer(serializers.ModelSerializer):
    class Meta:
        model = NoteVendeur
        fields = ["id", "sous_commande", "vendeur", "conformite", "rapidite", "communication", "commentaire", "statut", "cree_le"]
        read_only_fields = ["vendeur", "statut"]

    def validate_sous_commande(self, sc):
        if sc.commande.acheteur_id != self.context["request"].user.id or sc.statut not in ("livree", "cloturee"):
            raise serializers.ValidationError("Vous pourrez noter ce vendeur après la livraison.")
        return sc


class ReponseSerializer(serializers.ModelSerializer):
    auteur = serializers.SerializerMethodField()

    class Meta:
        model = Reponse
        fields = ["id", "auteur", "vendeur", "texte", "statut", "cree_le"]
        read_only_fields = ["vendeur", "statut"]

    def get_auteur(self, obj):
        return obj.vendeur.nom_commercial if obj.vendeur else obj.auteur.prenom


class QuestionSerializer(serializers.ModelSerializer):
    reponses = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = ["id", "produit", "texte", "statut", "reponses", "cree_le"]
        read_only_fields = ["statut"]

    def get_reponses(self, obj):
        return ReponseSerializer(obj.reponses.filter(statut="publie"), many=True).data
