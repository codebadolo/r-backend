from rest_framework import serializers

from . import services
from .models import DemandeDevis, Devis, LigneDemande, LigneDevis, PieceJointeDemande


class LigneDemandeSerializer(serializers.ModelSerializer):
    transmise_a_nom = serializers.CharField(source="transmise_a.nom_commercial", default=None, read_only=True)

    class Meta:
        model = LigneDemande
        fields = ["id", "produit", "offre", "vendeur_souhaite", "designation", "marque", "reference", "quantite",
                  "commentaire", "piece_jointe", "transmise_a", "transmise_a_nom", "transmise_rohstore"]
        read_only_fields = ["transmise_a", "transmise_rohstore"]

    def validate(self, data):
        if not data.get("produit") and not data.get("designation") and not data.get("reference"):
            raise serializers.ValidationError("Choisissez un produit ou décrivez la ligne libre (désignation ou référence).")
        if data.get("offre") and data.get("produit") and data["offre"].produit_id != data["produit"].pk:
            raise serializers.ValidationError({"offre": "Cette offre ne correspond pas au produit."})
        if data.get("offre") and not data.get("produit"):
            data["produit"] = data["offre"].produit
        return data


class LigneDevisSerializer(serializers.ModelSerializer):
    prix_net_ht = serializers.IntegerField(read_only=True)
    prix_public_ht = serializers.IntegerField(source="offre.prix_ht", default=None, read_only=True)

    class Meta:
        model = LigneDevis
        fields = ["id", "ligne_demande", "offre", "designation", "quantite", "prix_unitaire_ht", "remise_pct", "prix_net_ht",
                  "prix_public_ht", "taux_tva", "delai_jours", "commentaire", "declinee", "motif_declin", "est_service"]


class DevisSerializer(serializers.ModelSerializer):
    lignes = LigneDevisSerializer(many=True, read_only=True)
    vendeur_nom = serializers.SerializerMethodField()
    totaux = serializers.SerializerMethodField()

    class Meta:
        model = Devis
        fields = ["id", "demande", "vendeur", "vendeur_nom", "version", "statut", "echeance_reponse", "valide_jusqu_au",
                  "frais_livraison_ttc", "conditions_paiement", "message", "demande_modification", "prix_cibles",
                  "motif_refus", "envoye_le", "lignes", "totaux", "pieces_demande"]
        read_only_fields = ["demande", "vendeur", "version", "statut", "echeance_reponse", "demande_modification",
                            "prix_cibles", "motif_refus", "envoye_le"]

    pieces_demande = serializers.SerializerMethodField()

    def get_pieces_demande(self, obj):
        req = self.context.get("request")
        url = lambda f: req.build_absolute_uri(f.url) if req else f.url  # noqa: E731
        pieces = [{"nom": p.nom, "url": url(p.fichier)} for p in obj.demande.pieces.all()]
        pieces += [{"nom": l.ligne_demande.piece_jointe.name.rsplit("/", 1)[-1], "url": url(l.ligne_demande.piece_jointe)}
                   for l in obj.lignes.select_related("ligne_demande") if l.ligne_demande_id and l.ligne_demande.piece_jointe]
        return pieces

    def get_vendeur_nom(self, obj):
        return obj.vendeur.nom_commercial if obj.vendeur else "RohStore — équipe commerciale"

    def get_totaux(self, obj):
        return services.total(obj)


class DemandeDevisSerializer(serializers.ModelSerializer):
    lignes = LigneDemandeSerializer(many=True, read_only=True)
    devis = serializers.SerializerMethodField()

    class Meta:
        model = DemandeDevis
        fields = ["id", "numero", "nom", "entreprise", "date_livraison_souhaitee", "ville", "adresse", "budget_indicatif",
                  "mode_paiement_envisage", "message", "confier_rohstore", "statut", "envoyee_le", "lignes", "devis",
                  "pieces", "cree_le"]
        read_only_fields = ["numero", "statut", "envoyee_le"]

    pieces = serializers.SerializerMethodField()

    def get_pieces(self, obj):
        return PieceJointeSerializer(obj.pieces.all(), many=True, context=self.context).data

    def get_devis(self, obj):
        # L'acheteur ne voit que les devis envoyés (pas les brouillons des vendeurs)
        qs = obj.devis.exclude(statut__in=[Devis.Statut.A_REPONDRE, Devis.Statut.REPRIS]).prefetch_related("lignes")
        return DevisSerializer(qs, many=True).data

    def validate_entreprise(self, e):
        if e and not e.membres.filter(utilisateur=self.context["request"].user, actif=True).exists():
            raise serializers.ValidationError("Vous n'êtes pas membre de cette entreprise.")
        return e


class PieceJointeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PieceJointeDemande
        fields = ["id", "fichier", "nom"]
