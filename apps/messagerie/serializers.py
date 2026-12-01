from rest_framework import serializers

from .models import Conversation, Message


class MessageSerializer(serializers.ModelSerializer):
    texte = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "role", "texte", "coordonnees_masquees", "date", "signale", "masque"]

    def get_texte(self, obj):
        return "Message masqué par RohStore." if obj.masque else obj.texte


class ConversationSerializer(serializers.ModelSerializer):
    vendeur_nom = serializers.CharField(source="vendeur.nom_commercial", read_only=True)
    vendeur_slug = serializers.CharField(source="vendeur.slug", read_only=True)
    acheteur_nom = serializers.SerializerMethodField()
    produit_titre = serializers.CharField(source="produit.titre", default=None, read_only=True)
    sous_commande_numero = serializers.CharField(source="sous_commande.numero", default=None, read_only=True)
    dernier = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ["id", "sujet", "vendeur", "vendeur_nom", "vendeur_slug", "acheteur_nom", "produit", "produit_titre",
                  "sous_commande", "sous_commande_numero", "dernier_message_le", "non_lus_acheteur", "non_lus_vendeur",
                  "fermee", "dernier", "cree_le"]

    def get_acheteur_nom(self, obj):
        # Le vendeur ne voit que le prénom et l'initiale (SEC-05)
        return f"{obj.acheteur.prenom} {obj.acheteur.nom[:1]}.".strip()

    def get_dernier(self, obj):
        m = obj.messages.order_by("-date").first()
        return MessageSerializer(m).data if m else None


class ConversationDetailSerializer(ConversationSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta(ConversationSerializer.Meta):
        fields = ConversationSerializer.Meta.fields + ["messages"]
