from django.db import transaction
from rest_framework import serializers

from apps.core import montants

from .models import (
    AlerteProduit, Caracteristique, Categorie, CodeEAN, DocumentProduit, Favori, ImageProduit, Marque, Produit,
    ProduitLie, RedirectionRecherche, Synonyme, TermeInterdit, TypeProduit, ValeurAutorisee, ValeurCaracteristique,
    VideoProduit,
)
from .recherche import compacter, sans_accents


# ----------------------------------------------------------------------------- Référentiel
class ValeurAutoriseeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ValeurAutorisee
        fields = ["id", "caracteristique", "valeur", "variantes", "ordre"]


class CaracteristiqueSerializer(serializers.ModelSerializer):
    valeurs_autorisees = ValeurAutoriseeSerializer(many=True, read_only=True)

    class Meta:
        model = Caracteristique
        fields = ["id", "type_produit", "nom", "code", "groupe", "format", "unite", "obligatoire", "filtrable",
                  "type_filtre", "sur_carte", "ordre", "aide", "valeurs_autorisees"]


class TypeProduitSerializer(serializers.ModelSerializer):
    caracteristiques = CaracteristiqueSerializer(many=True, read_only=True)

    class Meta:
        model = TypeProduit
        fields = ["id", "nom", "modele_titre", "caracteristiques"]


class CategorieSerializer(serializers.ModelSerializer):
    niveau = serializers.IntegerField(read_only=True)

    class Meta:
        model = Categorie
        fields = ["id", "nom", "slug", "parent", "type_produit", "image", "icone", "texte_intro", "texte_bas_page",
                  "seo_titre", "seo_description", "ordre", "active", "reglementee", "taux_commission_defaut",
                  "etats_autorises", "niveau"]

    def validate_parent(self, parent):
        if parent and self.instance:
            p = parent
            while p is not None:
                if p.pk == self.instance.pk:
                    raise serializers.ValidationError("Une catégorie ne peut pas être son propre ancêtre.")
                p = p.parent
        if parent and parent.niveau >= 3:
            raise serializers.ValidationError("Trois niveaux maximum : famille › catégorie › sous-catégorie.")
        return parent


class FilAriane(serializers.Serializer):
    nom = serializers.CharField()
    slug = serializers.CharField()


class MarqueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Marque
        fields = ["id", "nom", "slug", "logo", "description", "site_officiel", "pays", "page_active", "recommandee", "ordre"]


# ----------------------------------------------------------------------------- Boutique
def _bloc_offre(r, contexte_ht=False):
    """Représentation publique d'une offre évaluée (voir offres.services.evaluer_offres)."""
    from apps.offres.services import prix_plus_bas_30j, tranche_disponibilite

    o = r["offre"]
    return {
        "id": o.id,
        "vendeur": {"id": o.vendeur_id, "nom": o.vendeur.nom_commercial, "slug": o.vendeur.slug,
                    "note": o.vendeur.note_moyenne, "nb_ventes": o.vendeur.nb_ventes,
                    "ville": o.vendeur.ville.nom if o.vendeur.ville_id else None},
        "etat": o.etat,
        "prix_ht": o.prix_ht,
        "prix_ttc": r["prix_ttc"],
        "taux_tva": o.taux_tva,
        "assujetti_tva": o.vendeur.assujetti_tva,
        "prix_plus_bas_30j": prix_plus_bas_30j(o),
        "frais_livraison": r["frais_livraison"],
        "prix_livre": r["prix_livre"],
        "delai_jours": r["delai"],
        "disponibilite": tranche_disponibilite(r["disponible"]) if r["disponible"] > 0 else "sur_commande",
        "garantie_mois": o.garantie_mois,
        "paiement_livraison": o.paiement_livraison,
        "quantite_min": o.quantite_min,
        "multiple": o.multiple,
        "fin_de_serie": o.fin_de_serie,
        "prix_degressifs": [{"a_partir_de": p.quantite_min, "prix_ht": p.prix_ht} for p in o.paliers.all()],
    }


class ProduitCarteSerializer(serializers.ModelSerializer):
    """LIS-10 : contenu de la carte produit (un produit = une carte, quelle que soit le nombre d'offres)."""

    marque = serializers.CharField(source="marque.nom")
    image = serializers.SerializerMethodField()
    caracteristiques_cles = serializers.SerializerMethodField()
    meilleure_offre = serializers.SerializerMethodField()
    nb_offres = serializers.SerializerMethodField()

    class Meta:
        model = Produit
        fields = ["id", "slug", "sku", "titre", "marque", "reference_fabricant", "image", "note_moyenne", "nb_avis",
                  "caracteristiques_cles", "meilleure_offre", "nb_offres", "cree_le"]

    def get_image(self, obj):
        img = obj.image_principale
        req = self.context.get("request")
        return req.build_absolute_uri(img.url) if img and req else (img.url if img else None)

    def get_caracteristiques_cles(self, obj):
        limite = 8 if self.context.get("vue") == "liste" else 3
        vals = [v for v in obj.caracteristiques.all() if v.caracteristique.sur_carte]
        vals.sort(key=lambda v: v.caracteristique.ordre)
        return [{"nom": v.caracteristique.nom, "valeur": v.valeur_affichee()} for v in vals[:limite]]

    def _evaluation(self, obj):
        cache = self.context.setdefault("_eval", {})
        if obj.pk not in cache:
            from apps.offres.services import evaluer_offres, meilleure_offre

            f = self.context.get("filtres_offres", {})
            cache[obj.pk] = (meilleure_offre(obj, self.context.get("ville"), **f),
                             evaluer_offres(obj, self.context.get("ville"), **f))
        return cache[obj.pk]

    def get_meilleure_offre(self, obj):
        best, toutes = self._evaluation(obj)
        if not best:
            return None
        bloc = _bloc_offre(best)
        autres = [r for r in toutes if r["offre"].pk != best["offre"].pk]
        bloc["autres_offres"] = len(autres)
        bloc["autres_des"] = min((r["prix_ttc"] for r in autres), default=None)
        return bloc

    def get_nb_offres(self, obj):
        return len(self._evaluation(obj)[1])


class ValeurCaracteristiqueLectureSerializer(serializers.ModelSerializer):
    nom = serializers.CharField(source="caracteristique.nom")
    code = serializers.CharField(source="caracteristique.code")
    groupe = serializers.CharField(source="caracteristique.groupe")
    valeur = serializers.CharField(source="valeur_affichee")

    class Meta:
        model = ValeurCaracteristique
        fields = ["code", "nom", "groupe", "valeur"]


class ImageProduitSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImageProduit
        fields = ["id", "produit", "image", "texte_alternatif", "principale", "ordre"]


class DocumentProduitSerializer(serializers.ModelSerializer):
    taille = serializers.SerializerMethodField()

    class Meta:
        model = DocumentProduit
        fields = ["id", "produit", "type", "nom", "langue", "fichier", "taille"]

    def get_taille(self, obj):
        try:
            return obj.fichier.size
        except (OSError, ValueError):
            return None


class VideoProduitSerializer(serializers.ModelSerializer):
    class Meta:
        model = VideoProduit
        fields = ["id", "produit", "titre", "url", "ordre"]


def caracteristiques_groupees(produit):
    """FIC-21 : sections dans l'ordre défini sur le type de produit (Gestion, PoE, Connectivité…)."""
    groupes = {}
    vals = sorted(produit.caracteristiques.select_related("caracteristique").prefetch_related("valeurs_liste"),
                  key=lambda v: (v.caracteristique.ordre, v.caracteristique.pk))
    for v in vals:
        affichee = v.valeur_affichee()
        if affichee in ("", None):
            continue
        groupes.setdefault(v.caracteristique.groupe or "Généralités", []).append(
            {"code": v.caracteristique.code, "nom": v.caracteristique.nom, "valeur": affichee})
    return [{"groupe": g, "valeurs": lst} for g, lst in groupes.items()]


class ProduitDetailSerializer(ProduitCarteSerializer):
    """FIC : fiche complète."""

    marque = MarqueSerializer(read_only=True)
    fil_ariane = serializers.SerializerMethodField()
    eans = serializers.SlugRelatedField(many=True, read_only=True, slug_field="code")
    images = ImageProduitSerializer(many=True, read_only=True)
    videos = VideoProduitSerializer(many=True, read_only=True)
    documents = DocumentProduitSerializer(many=True, read_only=True)
    caracteristiques = serializers.SerializerMethodField()
    offres = serializers.SerializerMethodField()
    produits_lies = serializers.SerializerMethodField()

    class Meta(ProduitCarteSerializer.Meta):
        fields = ProduitCarteSerializer.Meta.fields + [
            "fil_ariane", "eans", "description", "points_forts", "images", "videos", "documents", "caracteristiques",
            "offres", "produits_lies", "fabricant_infos", "consignes_securite", "poids_kg", "longueur_mm",
            "largeur_mm", "hauteur_mm", "seo_titre", "seo_description",
        ]

    def get_fil_ariane(self, obj):
        chaine = obj.categorie.ancetres() + [obj.categorie]
        return [{"nom": c.nom, "slug": c.slug} for c in chaine]

    def get_caracteristiques(self, obj):
        """FIC-21 : regroupées par thème."""
        return caracteristiques_groupees(obj)

    def get_offres(self, obj):
        """FIC-17/18 : tableau des offres, trié par prix livré par défaut."""
        _, toutes = self._evaluation(obj)
        tri = self.context.get("tri_offres", "prix_livre")
        cle = {"prix": lambda r: r["prix_ttc"], "delai": lambda r: r["delai"],
               "note": lambda r: -(r["note"] or 0)}.get(tri, lambda r: r["prix_livre"])
        return [_bloc_offre(r) for r in sorted(toutes, key=cle)]

    def get_produits_lies(self, obj):
        liens = obj.liens.select_related("lie__marque").filter(lie__statut=Produit.Statut.PUBLIEE)
        return [{"type": l.type, "slug": l.lie.slug, "titre": l.lie.titre, "marque": l.lie.marque.nom} for l in liens]


# ----------------------------------------------------------------------------- Écriture (opérateur / vendeur)
class ValeurEntreeSerializer(serializers.Serializer):
    caracteristique = serializers.PrimaryKeyRelatedField(queryset=Caracteristique.objects.all())
    valeur = serializers.JSONField()


def verifier_termes_interdits(*textes):
    termes = list(TermeInterdit.objects.values_list("terme", flat=True))
    texte = sans_accents(" ".join(t or "" for t in textes)).lower()
    for t in termes:
        if sans_accents(t).lower() in texte:
            raise serializers.ValidationError(f"Produit interdit sur la plateforme (« {t} »).")


class ProduitEcritureSerializer(serializers.ModelSerializer):
    eans = serializers.ListField(child=serializers.RegexField(r"^\d{8,14}$"), required=False, write_only=True)
    valeurs = ValeurEntreeSerializer(many=True, required=False, write_only=True)
    # Lecture (back-office) : fiche complète telle qu'affichée en boutique
    eans_codes = serializers.SerializerMethodField()
    caracteristiques = serializers.SerializerMethodField()
    valeurs_saisies = serializers.SerializerMethodField()
    fil_ariane = serializers.SerializerMethodField()
    produits_lies = serializers.SerializerMethodField()

    class Meta:
        model = Produit
        fields = ["id", "titre", "slug", "sku", "marque", "categorie", "reference_fabricant", "gamme", "modele",
                  "description", "points_forts", "mots_cles", "statut", "motif_refus", "poids_kg", "longueur_mm",
                  "largeur_mm", "hauteur_mm", "fabricant_infos", "consignes_securite", "seo_titre", "seo_description",
                  "eans", "valeurs", "cree_par_vendeur", "cree_le", "modifie_le", "eans_codes", "caracteristiques",
                  "valeurs_saisies", "fil_ariane", "produits_lies"]
        read_only_fields = ["sku", "cree_par_vendeur", "cree_le", "modifie_le"]

    def get_eans_codes(self, obj):
        return list(obj.eans.values_list("code", flat=True))

    def get_caracteristiques(self, obj):
        return caracteristiques_groupees(obj) if self.context.get("view") is None or getattr(self.context["view"], "action", "") != "list" else []

    def get_valeurs_saisies(self, obj):
        """Valeurs brutes pour pré-remplir le formulaire d'édition."""
        if self.context.get("view") is not None and getattr(self.context["view"], "action", "") == "list":
            return []
        res = []
        for v in obj.caracteristiques.select_related("caracteristique").prefetch_related("valeurs_liste"):
            f = v.caracteristique.format
            if f == Caracteristique.Format.NOMBRE:
                valeur = float(v.valeur_nombre) if v.valeur_nombre is not None else None
            elif f == Caracteristique.Format.BOOLEEN:
                valeur = v.valeur_booleen
            elif f == Caracteristique.Format.LISTE:
                valeur = next((x.valeur for x in v.valeurs_liste.all()), None)
            elif f == Caracteristique.Format.LISTE_MULTIPLE:
                valeur = [x.valeur for x in v.valeurs_liste.all()]
            else:
                valeur = v.valeur_texte
            res.append({"caracteristique": v.caracteristique_id, "valeur": valeur})
        return res

    def get_fil_ariane(self, obj):
        return [c.nom for c in obj.categorie.ancetres() + [obj.categorie]] if obj.categorie_id else []

    def get_produits_lies(self, obj):
        return [{"id": l.lie_id, "type": l.type, "titre": l.lie.titre, "reference": l.lie.reference_fabricant}
                for l in obj.liens.select_related("lie")]

    def validate_points_forts(self, v):
        if v and not (isinstance(v, list) and len(v) <= 6):
            raise serializers.ValidationError("3 à 6 points forts au maximum.")
        return v

    def validate(self, data):
        inst = self.instance
        marque = data.get("marque", getattr(inst, "marque", None))
        ref = data.get("reference_fabricant", getattr(inst, "reference_fabricant", ""))
        categorie = data.get("categorie", getattr(inst, "categorie", None))
        verifier_termes_interdits(data.get("titre"), data.get("description"), data.get("mots_cles"))
        # Contrôle de doublon immédiat sur la référence et l'EAN (VOF-05, ADM-REF-09)
        compact = compacter(ref)
        doublon = Produit.objects.filter(marque=marque).exclude(statut="fusionnee")
        if inst:
            doublon = doublon.exclude(pk=inst.pk)
        for p in doublon.filter(texte_recherche__contains=compact):
            if compacter(p.reference_fabricant) == compact:
                raise serializers.ValidationError(
                    {"reference_fabricant": f"Cette fiche existe déjà ({p.sku}) : ajoutez-y votre offre.",
                     "fiche_existante": p.slug})
        for code in data.get("eans", []):
            e = CodeEAN.objects.filter(code=code).exclude(produit=inst).select_related("produit").first()
            if e:
                raise serializers.ValidationError(
                    {"eans": f"L'EAN {code} appartient déjà à la fiche {e.produit.sku} : ajoutez-y votre offre.",
                     "fiche_existante": e.produit.slug})
        # Caractéristiques obligatoires du type (VOF-05)
        type_produit = categorie.type_effectif() if categorie else None
        if "valeurs" in data or not inst:
            fournies = {v["caracteristique"].pk for v in data.get("valeurs", [])}
            if type_produit:
                manquantes = type_produit.caracteristiques.filter(obligatoire=True).exclude(pk__in=fournies)
                if manquantes.exists():
                    raise serializers.ValidationError(
                        {"valeurs": "Caractéristiques obligatoires manquantes : " + ", ".join(m.nom for m in manquantes)})
            for v in data.get("valeurs", []):
                if type_produit and v["caracteristique"].type_produit_id != type_produit.pk:
                    raise serializers.ValidationError({"valeurs": f"« {v['caracteristique'].nom} » ne correspond pas au type."})
        return data

    def _enregistrer_valeurs(self, produit, valeurs):
        for entree in valeurs:
            c, brut = entree["caracteristique"], entree["valeur"]
            vc, _ = ValeurCaracteristique.objects.get_or_create(produit=produit, caracteristique=c)
            vc.valeur_texte, vc.valeur_nombre, vc.valeur_booleen = "", None, None
            if c.format == Caracteristique.Format.NOMBRE:
                try:
                    vc.valeur_nombre = brut
                    float(brut)
                except (TypeError, ValueError):
                    raise serializers.ValidationError({"valeurs": f"« {c.nom} » doit être un nombre."})
            elif c.format == Caracteristique.Format.BOOLEEN:
                vc.valeur_booleen = bool(brut)
            elif c.format in (Caracteristique.Format.LISTE, Caracteristique.Format.LISTE_MULTIPLE):
                brut = brut if isinstance(brut, list) else [brut]
                autorisees = []
                for b in brut:
                    va = self._valeur_normalisee(c, b)
                    if va is None:
                        raise serializers.ValidationError({"valeurs": f"Valeur « {b} » non autorisée pour « {c.nom} »."})
                    autorisees.append(va)
                vc.save()
                vc.valeurs_liste.set(autorisees)
            else:
                vc.valeur_texte = str(brut)
            vc.save()

    @staticmethod
    def _valeur_normalisee(caracteristique, brut):
        """ADM-REF-04 : rapproche « 8Go », « 8 GB » de la valeur normalisée « 8 Go »."""
        if isinstance(brut, int):
            return caracteristique.valeurs_autorisees.filter(pk=brut).first()
        cible = compacter(str(brut))
        for va in caracteristique.valeurs_autorisees.all():
            if compacter(va.valeur) == cible or cible in [compacter(x) for x in va.variantes]:
                return va
        return None

    @transaction.atomic
    def create(self, data):
        eans, valeurs = data.pop("eans", []), data.pop("valeurs", [])
        produit = super().create(data)
        for code in eans:
            CodeEAN.objects.create(produit=produit, code=code)
        self._enregistrer_valeurs(produit, valeurs)
        produit.reindexer()
        return produit

    @transaction.atomic
    def update(self, instance, data):
        eans, valeurs = data.pop("eans", None), data.pop("valeurs", None)
        produit = super().update(instance, data)
        if eans is not None:
            produit.eans.exclude(code__in=eans).delete()
            for code in eans:
                CodeEAN.objects.get_or_create(produit=produit, code=code)
        if valeurs is not None:
            self._enregistrer_valeurs(produit, valeurs)
        produit.reindexer()
        return produit


class ProduitLieSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProduitLie
        fields = ["id", "produit", "lie", "type", "ordre"]


class SynonymeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Synonyme
        fields = ["id", "termes"]


class RedirectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RedirectionRecherche
        fields = ["id", "mot_cle", "url"]


class TermeInterditSerializer(serializers.ModelSerializer):
    class Meta:
        model = TermeInterdit
        fields = ["id", "terme"]


class FavoriSerializer(serializers.ModelSerializer):
    produit_detail = ProduitCarteSerializer(source="produit", read_only=True)

    class Meta:
        model = Favori
        fields = ["id", "produit", "produit_detail", "cree_le"]


class AlerteProduitSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlerteProduit
        fields = ["id", "produit", "type", "prix_reference", "active", "cree_le"]
        read_only_fields = ["prix_reference", "active"]


def formater_prix(valeur):
    return montants.format_fcfa(valeur)
