from django.db import transaction
from rest_framework import serializers

from apps.vendeurs.models import Entrepot

from . import services
from .models import MouvementStock, Offre, PrixDegressif, Stock


class PrixDegressifSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrixDegressif
        fields = ["quantite_min", "prix_ht"]


class StockSerializer(serializers.ModelSerializer):
    entrepot_nom = serializers.CharField(source="entrepot.nom", read_only=True)
    disponible = serializers.IntegerField(read_only=True)
    produit = serializers.CharField(source="offre.produit.titre", read_only=True)

    class Meta:
        model = Stock
        fields = ["id", "offre", "produit", "entrepot", "entrepot_nom", "quantite_physique", "quantite_reservee",
                  "disponible", "seuil_alerte", "emplacement"]
        read_only_fields = ["offre", "quantite_physique", "quantite_reservee"]


class StockInitialSerializer(serializers.Serializer):
    entrepot = serializers.PrimaryKeyRelatedField(queryset=Entrepot.objects.all())
    quantite = serializers.IntegerField(min_value=0)
    seuil_alerte = serializers.IntegerField(min_value=0, required=False, default=0)


class OffreSerializer(serializers.ModelSerializer):
    produit_titre = serializers.CharField(source="produit.titre", read_only=True)
    produit_slug = serializers.CharField(source="produit.slug", read_only=True)
    prix_ttc = serializers.IntegerField(read_only=True)
    stock_total = serializers.SerializerMethodField()
    paliers = PrixDegressifSerializer(many=True, required=False)
    stocks_initiaux = StockInitialSerializer(many=True, required=False, write_only=True)
    est_meilleure_offre = serializers.SerializerMethodField()

    class Meta:
        model = Offre
        fields = [
            "id", "produit", "produit_titre", "produit_slug", "reference_vendeur", "etat", "commentaire_etat", "prix_ht",
            "taux_tva", "prix_ttc", "cout_revient_ht", "delai_expedition_jours", "quantite_min", "multiple",
            "garantie_mois", "garantie_type", "vente_sur_commande", "delai_sur_commande_jours", "paiement_livraison",
            "fin_de_serie", "poids_kg", "statut", "motif_refus", "motif_retenue", "paliers", "stocks_initiaux",
            "stock_total", "est_meilleure_offre", "cree_le", "modifie_le",
        ]
        read_only_fields = ["statut", "motif_refus", "motif_retenue", "cree_le", "modifie_le"]

    def get_stock_total(self, obj):
        return obj.stock_disponible()

    def get_est_meilleure_offre(self, obj):
        best = services.meilleure_offre(obj.produit)
        return bool(best and best["offre"].pk == obj.pk)

    def validate(self, data):
        vendeur = self.context["vendeur"]
        produit = data.get("produit", getattr(self.instance, "produit", None))
        etat = data.get("etat", getattr(self.instance, "etat", "neuf"))
        if self.instance and "produit" in data and data["produit"] != self.instance.produit:
            raise serializers.ValidationError({"produit": "La fiche d'une offre ne peut pas être changée."})
        cat = produit.categorie
        if etat not in cat.etats_permis():
            raise serializers.ValidationError({"etat": "Cet état n'est pas autorisé dans cette catégorie."})
        autorisees = set(vendeur.categories_autorisees.values_list("pk", flat=True))
        chaine = {c.pk for c in cat.ancetres()} | {cat.pk}
        if (autorisees and not autorisees & chaine) or (cat.reglementee and not autorisees & chaine):
            raise serializers.ValidationError({"produit": "Catégorie non autorisée pour votre boutique."})
        if produit.statut in ("refusee", "desactivee", "fusionnee"):
            raise serializers.ValidationError({"produit": "Cette fiche n'accepte pas d'offres."})
        qs = Offre.objects.filter(vendeur=vendeur, produit=produit, etat=etat)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Vous avez déjà une offre sur cette fiche dans cet état.")
        for st in data.get("stocks_initiaux", []):
            if st["entrepot"].vendeur_id != vendeur.pk:
                raise serializers.ValidationError({"stocks_initiaux": "Entrepôt inconnu."})
        q_min, mult = data.get("quantite_min", 1), data.get("multiple", 1)
        if q_min < 1 or mult < 1:
            raise serializers.ValidationError("Quantité minimale et multiple doivent être ≥ 1.")
        if data.get("vente_sur_commande") and not data.get("delai_sur_commande_jours"):
            raise serializers.ValidationError({"delai_sur_commande_jours": "Délai obligatoire pour la vente sur commande."})
        if not vendeur.assujetti_tva:
            data["taux_tva"] = 0  # vendeur non assujetti : vente sans TVA (6.1)
        return data

    def _statut_initial(self, offre):
        if services.prix_anormal(offre):
            offre.statut, offre.motif_retenue = Offre.Statut.EN_ATTENTE, "Prix anormal : vérification avant publication"
        elif offre.produit.statut != "publiee":
            offre.statut, offre.motif_retenue = Offre.Statut.EN_ATTENTE, ""
        else:
            offre.statut, offre.motif_retenue = Offre.Statut.ACTIVE, ""

    @transaction.atomic
    def create(self, data):
        paliers = data.pop("paliers", [])
        stocks = data.pop("stocks_initiaux", [])
        offre = Offre(vendeur=self.context["vendeur"], **data)
        self._statut_initial(offre)
        offre.save()
        for p in paliers:
            PrixDegressif.objects.create(offre=offre, **p)
        if not stocks:
            defaut = offre.vendeur.entrepots.filter(actif=True).first()
            if defaut:
                Stock.objects.create(offre=offre, entrepot=defaut)
        user = self.context["request"].user
        for st in stocks:
            stock = Stock.objects.create(offre=offre, entrepot=st["entrepot"], seuil_alerte=st.get("seuil_alerte", 0))
            if st["quantite"]:
                services.mouvement_manuel(stock, MouvementStock.Type.ENTREE, st["quantite"], user, "Stock initial")
        services.enregistrer_prix(offre)
        services.maj_statut_disponibilite(offre)
        return offre

    @transaction.atomic
    def update(self, instance, data):
        paliers = data.pop("paliers", None)
        data.pop("stocks_initiaux", None)
        prix_change = "prix_ht" in data and data["prix_ht"] != instance.prix_ht
        offre = super().update(instance, data)
        if paliers is not None:
            offre.paliers.all().delete()
            for p in paliers:
                PrixDegressif.objects.create(offre=offre, **p)
        if prix_change:
            if services.prix_anormal(offre) and offre.statut == Offre.Statut.ACTIVE:
                offre.statut, offre.motif_retenue = Offre.Statut.EN_ATTENTE, "Prix anormal : vérification avant publication"
                offre.save(update_fields=["statut", "motif_retenue"])
            services.enregistrer_prix(offre)
        return offre


class MouvementSerializer(serializers.ModelSerializer):
    auteur = serializers.StringRelatedField()

    class Meta:
        model = MouvementStock
        fields = ["id", "stock", "type", "quantite", "motif", "reference", "auteur", "date"]


class MouvementEntreeSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["entree", "perte", "casse", "correction"])
    quantite = serializers.IntegerField()
    motif = serializers.CharField(required=False, allow_blank=True, default="")


class OffreAdminSerializer(serializers.ModelSerializer):
    vendeur_nom = serializers.CharField(source="vendeur.nom_commercial", read_only=True)
    produit_titre = serializers.CharField(source="produit.titre", read_only=True)
    prix_ttc = serializers.IntegerField(read_only=True)

    class Meta:
        model = Offre
        fields = ["id", "vendeur", "vendeur_nom", "produit", "produit_titre", "etat", "prix_ht", "prix_ttc", "statut",
                  "motif_refus", "motif_retenue", "cree_le", "modifie_le"]
        read_only_fields = fields


class ImportFichierSerializer(serializers.Serializer):
    fichier = serializers.FileField(help_text="CSV : reference_vendeur;prix_ht;stock")
