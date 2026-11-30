from rest_framework import serializers

from .models import (
    AvertissementVendeur, Candidature, CompteReversement, DocumentVendeur, Entrepot, HistoriqueCandidature,
    MembreVendeur, Vendeur,
)

CHAMPS_LEGAUX = [
    "raison_sociale", "forme_juridique", "rccm", "ifu", "regime_fiscal", "division_fiscale", "assujetti_tva",
    "date_creation_entreprise",
]
CHAMPS_BOUTIQUE = [
    "nom_commercial", "logo", "banniere", "banniere_mobile", "presentation", "ville", "adresse", "adresse_retrait",
    "horaires", "telephone_contact", "email_contact", "politique_retour_jours", "politique_retour_texte",
    "garantie_defaut_mois", "minimum_commande", "accepte_paiement_livraison", "conge_debut", "conge_fin",
    "conge_message",
]
CHAMPS_ACTIVITE = [
    "distributeur_agree", "marques_distribuees", "nb_produits_estime", "chiffre_affaires_indicatif",
    "point_de_vente_physique", "souhaite_livraison_rohstore",
]


class BoutiquePubliqueSerializer(serializers.ModelSerializer):
    """BTQ-01/03/05 : page boutique (mentions légales obligatoires, pas de contacts directs)."""

    ville_nom = serializers.CharField(source="ville.nom", default=None, read_only=True)
    verifie = serializers.SerializerMethodField()
    en_conge = serializers.BooleanField(read_only=True)
    note = serializers.SerializerMethodField()
    forme_juridique = serializers.StringRelatedField()

    class Meta:
        model = Vendeur
        fields = [
            "id", "slug", "nom_commercial", "logo", "banniere", "banniere_mobile", "presentation", "ville_nom",
            "horaires", "cree_le", "verifie", "note", "nb_notes", "nb_ventes", "en_conge", "conge_fin", "conge_message",
            "politique_retour_jours", "politique_retour_texte", "garantie_defaut_mois", "minimum_commande",
            "accepte_paiement_livraison", "raison_sociale", "forme_juridique", "rccm", "ifu", "adresse",
            "distributeur_agree",
        ]

    def get_verifie(self, obj):
        return obj.statut in Vendeur.STATUTS_VENTE

    def get_note(self, obj):
        from apps.core import parametres

        # AVI : la note n'apparaît qu'à partir de N notes (« Nouveau vendeur » avant)
        if obj.nb_notes < parametres.get("note_vendeur_minimum_avis"):
            return None
        return obj.note_moyenne


class MaBoutiqueSerializer(serializers.ModelSerializer):
    statut_candidature = serializers.CharField(source="candidature.statut", read_only=True)

    class Meta:
        model = Vendeur
        fields = ["id", "slug", "statut", "statut_motif", "statut_candidature", "note_moyenne", "nb_notes", "nb_ventes"] \
            + CHAMPS_BOUTIQUE + CHAMPS_ACTIVITE + CHAMPS_LEGAUX
        read_only_fields = ["slug", "statut", "statut_motif", "note_moyenne", "nb_notes", "nb_ventes"]

    def validate(self, data):
        # VPR-02 : informations légales figées après validation (demande à l'opérateur)
        if self.instance and self.instance.statut != Vendeur.Statut.CANDIDATURE:
            modifies = [c for c in CHAMPS_LEGAUX if c in data and data[c] != getattr(self.instance, c)]
            if modifies:
                raise serializers.ValidationError(
                    {c: "Modifiable uniquement via une demande validée par l'opérateur." for c in modifies})
        from apps.core import parametres  # noqa: F401
        if "politique_retour_jours" in data and data["politique_retour_jours"] < 7:
            raise serializers.ValidationError({"politique_retour_jours": "Au moins égale au minimum de la plateforme (7 jours)."})
        return data


class CandidatureSerializer(serializers.ModelSerializer):
    historique = serializers.SerializerMethodField()

    class Meta:
        model = Candidature
        fields = ["statut", "etape_courante", "envoyee_le", "points_a_corriger", "message_operateur", "motif_refus",
                  "refus_definitif", "decide_le", "historique"]
        read_only_fields = [f for f in fields if f != "etape_courante"]

    def get_historique(self, obj):
        return list(obj.historique.values("statut", "commentaire", "date"))


class CandidatureAdminSerializer(serializers.ModelSerializer):
    vendeur = MaBoutiqueSerializer(read_only=True)

    class Meta:
        model = Candidature
        fields = ["id", "vendeur", "statut", "envoyee_le", "examinateur", "points_a_corriger", "message_operateur",
                  "motif_refus", "refus_definitif", "checklist", "notes_internes", "decide_le"]
        read_only_fields = ["statut", "envoyee_le", "decide_le", "motif_refus", "refus_definitif", "points_a_corriger",
                            "message_operateur"]


class DocumentVendeurSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentVendeur
        fields = ["id", "type", "fichier", "date_expiration", "statut", "commentaire", "cree_le"]
        read_only_fields = ["statut", "commentaire"]

    def validate_fichier(self, f):
        if f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("Fichier trop volumineux (10 Mo maximum).")
        ext = f.name.rsplit(".", 1)[-1].lower()
        if ext not in ("pdf", "jpg", "jpeg", "png", "webp"):
            raise serializers.ValidationError("Formats acceptés : PDF, JPG, PNG, WEBP.")
        return f


class CompteReversementSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompteReversement
        fields = ["id", "type", "operateur_mobile", "numero", "banque", "rib", "titulaire", "justificatif", "statut",
                  "confirme_par_code", "cree_le"]
        read_only_fields = ["statut", "confirme_par_code"]

    def validate(self, data):
        if data.get("type") == CompteReversement.Type.MOBILE_MONEY and not (data.get("numero") and data.get("operateur_mobile")):
            raise serializers.ValidationError("Opérateur et numéro Mobile Money requis.")
        if data.get("type") == CompteReversement.Type.BANQUE and not (data.get("banque") and data.get("rib")):
            raise serializers.ValidationError("Banque et RIB requis.")
        return data


class MembreVendeurSerializer(serializers.ModelSerializer):
    utilisateur_nom = serializers.CharField(source="utilisateur.nom_complet", read_only=True)
    identifiant = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = MembreVendeur
        fields = ["id", "utilisateur", "utilisateur_nom", "identifiant", "role", "actif"]
        read_only_fields = ["utilisateur"]


class EntrepotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Entrepot
        fields = ["id", "nom", "ville", "adresse", "repere", "horaires_enlevement", "contact", "par_defaut", "actif"]


class VendeurAdminSerializer(serializers.ModelSerializer):
    candidature = CandidatureSerializer(read_only=True)
    documents = DocumentVendeurSerializer(many=True, read_only=True)
    comptes_reversement = CompteReversementSerializer(many=True, read_only=True)
    equipe = MembreVendeurSerializer(source="membres", many=True, read_only=True)

    class Meta:
        model = Vendeur
        fields = "__all__"
        read_only_fields = ["statut", "statut_motif", "statut_fin", "note_moyenne", "nb_notes", "nb_ventes", "slug"]


class AvertissementSerializer(serializers.ModelSerializer):
    class Meta:
        model = AvertissementVendeur
        fields = ["id", "vendeur", "motif", "indicateur", "echeance", "emis_par", "cree_le"]
        read_only_fields = ["emis_par", "vendeur"]


class HistoriqueCandidatureSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoriqueCandidature
        fields = ["statut", "auteur", "commentaire", "date"]
