from rest_framework import serializers

from .models import MessageReclamation, Proposition, Reclamation, Ticket


class PropositionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Proposition
        fields = ["id", "type", "montant", "message", "statut", "motif_refus_acheteur", "cree_le"]
        read_only_fields = ["statut", "motif_refus_acheteur"]


class MessageReclamationSerializer(serializers.ModelSerializer):
    class Meta:
        model = MessageReclamation
        fields = ["id", "role", "texte", "date"]


class ReclamationSerializer(serializers.ModelSerializer):
    lignes = serializers.SerializerMethodField()
    propositions = PropositionSerializer(many=True, read_only=True)
    messages = serializers.SerializerMethodField()
    pieces = serializers.SerializerMethodField()
    sous_commande_numero = serializers.CharField(source="sous_commande.numero", read_only=True)

    class Meta:
        model = Reclamation
        fields = ["id", "numero", "sous_commande", "sous_commande_numero", "motif", "description", "solution_souhaitee",
                  "statut", "echeance_reponse", "garantie", "decision", "montant_rembourse", "frais_a_charge",
                  "motif_decision", "decide_le", "lignes", "propositions", "messages", "pieces", "cree_le"]

    def get_lignes(self, obj):
        return [{"ligne": l.ligne_commande_id, "titre": l.ligne_commande.titre, "quantite": l.quantite} for l in obj.lignes.all()]

    def get_messages(self, obj):
        voir_interne = self.context.get("personnel", False)
        qs = obj.messages.all() if voir_interne else obj.messages.filter(interne=False)
        return MessageReclamationSerializer(qs, many=True).data

    def get_pieces(self, obj):
        return [p.fichier.url for p in obj.pieces.all()]


class TicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        fields = ["id", "numero", "nom", "contact", "canal", "motif", "commande", "message", "piece_jointe", "priorite",
                  "statut", "agent", "satisfaction", "cree_le"]
        read_only_fields = ["numero", "statut", "agent", "priorite"]
