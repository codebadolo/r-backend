"""
Export du catalogue au format attendu par la boutique Projet-RohStore.

La boutique (React) calcule recherche, listes, facettes, fiche et panier avec ses propres moteurs
(src/donnees/*-simulation.js, « spécification exécutable » de ses contrats d'API). Ces moteurs lisent un
objet de la forme de `CATALOGUE_EXEMPLE` (src/donnees/catalogue-exemple.js) :

    { categories, marques, vendeurs, produits, quartiers, quartiersExpress, pointsRelais,
      libellesCaracteristiques, villes, synonymes }

Ce module produit exactement cette forme à partir des modèles du backend : la boutique garde sa structure
de données, le backend reste la source de vérité (prix, stock, vendeurs, promotions, livraison).

Règles de visibilité : seules les offres « achetables » (offre active, fiche publiée, vendeur autorisé à
vendre et pas en congé) sont exportées ; un produit publié sans offre achetable apparaît « indisponible ».
"""
import re
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Min, Prefetch, Sum
from django.utils import timezone

from apps.avis.models import AvisProduit, Moderation
from apps.catalogue.models import Caracteristique, Categorie, Etat, Marque, Produit, Synonyme, ValeurCaracteristique
from apps.commandes.models import LigneCommande, SousCommande, StatutSC
from apps.core.models import Ville
from apps.livraisons import services as livraison
from apps.livraisons.models import ModeLivraison, PointRelais, TypeMode
from apps.offres.models import HistoriquePrix, Offre
from apps.promotions.services import meilleure_promotion
from apps.vendeurs.models import Vendeur

# États du backend → états de la boutique (neuf / reconditionne / occasion)
ETATS = {
    Etat.NEUF: "neuf",
    Etat.RECONDITIONNE_A: "reconditionne",
    Etat.RECONDITIONNE_B: "reconditionne",
    Etat.RECONDITIONNE_C: "reconditionne",
    Etat.OCCASION: "occasion",
}
# Modes de livraison du backend → clés des grilles tarifaires de la boutique
MODES = {
    TypeMode.STANDARD: "domicile",
    TypeMode.ROHSTORE: "domicile",
    TypeMode.EXPRESS: "express",
    TypeMode.POINT_RELAIS: "relais",
}
# Filtres techniques : type du référentiel → type attendu par les facettes de la boutique
TYPES_FILTRE = {
    Caracteristique.TypeFiltre.CASES: "cases",
    Caracteristique.TypeFiltre.CURSEUR: "curseur",
    Caracteristique.TypeFiltre.OUI_NON: "oui",
}
# Moyens de paiement proposés par tous les vendeurs (Mobile Money, carte, virement : encaissés par l'opérateur)
PAIEMENTS_COMMUNS = ["orange-money", "moov-money", "carte", "virement"]


def _iso(dt):
    return dt.isoformat() if dt else None


def _nombre(d):
    """Decimal → int si entier, sinon float (JSON lisible par la boutique)."""
    if d is None:
        return None
    f = float(d)
    return int(f) if f.is_integer() else f


def _url(request, champ_fichier):
    if not champ_fichier:
        return ""
    url = champ_fichier.url
    return request.build_absolute_uri(url) if request is not None else url


# --------------------------------------------------------------------------------------- catégories

def chemin_categorie(cat, cache=None):
    """Chemin de la catégorie dans le méga-menu : `chemin_boutique`, sinon chemin du parent + slug."""
    cache = {} if cache is None else cache
    if cat.pk in cache:
        return cache[cat.pk]
    if cat.chemin_boutique:
        chemin = cat.chemin_boutique.strip("/")
    elif cat.parent_id:
        chemin = f"{chemin_categorie(cat.parent, cache)}/{cat.slug}"
    else:
        chemin = cat.slug
    cache[cat.pk] = chemin
    return chemin


def _filtres_techniques(type_produit):
    if type_produit is None:
        return None
    filtres = []
    for c in type_produit.caracteristiques.all():
        if not c.filtrable:
            continue
        type_filtre = c.type_filtre or (
            Caracteristique.TypeFiltre.OUI_NON if c.format == Caracteristique.Format.BOOLEEN
            else Caracteristique.TypeFiltre.CURSEUR if c.format == Caracteristique.Format.NOMBRE
            else Caracteristique.TypeFiltre.CASES)
        f = {"id": c.code, "libelle": c.nom, "type": TYPES_FILTRE[type_filtre]}
        if f["type"] == "curseur":
            f["unite"] = c.unite
            f["pas"] = 1
        filtres.append(f)
    return filtres or None


def _categories(cache):
    categories = []
    qs = (Categorie.objects.filter(active=True).select_related("parent", "type_produit")
          .prefetch_related("type_produit__caracteristiques").order_by("ordre", "nom"))
    for c in qs:
        racine = c.ancetres()[0] if c.parent_id else c
        entree = {"slug": chemin_categorie(c, cache), "nom": c.nom, "famille": racine.nom}
        if c.texte_intro:
            entree["intro"] = c.texte_intro
        if c.icone:
            entree["icone"] = c.icone
        filtres = _filtres_techniques(c.type_produit)
        if filtres:
            entree["filtresTechniques"] = filtres
        categories.append(entree)
    return categories


# --------------------------------------------------------------------------------------- vendeurs

def _tarifs(vendeur, modes_defaut, villes_actives):
    """Grille { ville: { domicile|express|relais: [prix TTC, jours min, jours max] } } + franco domicile."""
    propres = [m for m in vendeur.modes_livraison.all() if m.actif]
    modes = propres or modes_defaut
    if not vendeur.adresse_retrait:
        modes = [m for m in modes if m.type != TypeMode.RETRAIT]
    tarifs, franco = defaultdict(dict), None
    for m in modes:
        cle = MODES.get(m.type)
        if cle is None:
            continue
        prix = livraison.cout(m, 0, 0)
        villes = [v.nom for v in m.villes.all()] or villes_actives
        for ville in villes:
            actuel = tarifs[ville].get(cle)
            if actuel is None or prix < actuel[0]:
                tarifs[ville][cle] = [prix, m.delai_jours, m.delai_jours + 2]
        if cle == "domicile" and m.gratuit_a_partir_de is not None:
            franco = m.gratuit_a_partir_de if franco is None else min(franco, m.gratuit_a_partir_de)
    return dict(tarifs), franco


def _statut_vendeur(v):
    if v.en_conge:
        return "conge"
    return "actif" if v.statut in Vendeur.STATUTS_VENTE else "suspendu"


def _vendeurs(vendeurs, delais):
    modes_defaut = list(ModeLivraison.objects.filter(vendeur__isnull=True, actif=True).prefetch_related("villes", "tranches"))
    villes_actives = list(Ville.objects.filter(active=True).order_by("ordre", "nom").values_list("nom", flat=True))
    ventes = dict(SousCommande.objects.filter(statut=StatutSC.LIVREE).values("vendeur")
                  .annotate(n=Count("id")).values_list("vendeur", "n"))
    resultat = []
    for v in vendeurs:
        tarifs, franco = _tarifs(v, modes_defaut, villes_actives)
        entree = {
            "slug": v.slug,
            "nom": v.nom_commercial,
            "ville": v.ville.nom if v.ville_id else "",
            "note": _nombre(v.note_moyenne),
            "nbNotes": v.nb_notes,
            "statut": _statut_vendeur(v),
            "verifie": v.statut == Vendeur.Statut.ACTIF,
            "nbVentes": ventes.get(v.pk, 0),
            "delaiMoyenExpeditionJours": delais.get(v.pk),
            "assujettiTVA": v.assujetti_tva,
            "retourJours": v.politique_retour_jours,
            "paiements": PAIEMENTS_COMMUNS,
            "adresseRetrait": v.adresse_retrait,
            "tarifs": tarifs,
            "villesLivrees": list(tarifs),
        }
        if v.minimum_commande:
            entree["minimumCommandeTTC"] = v.minimum_commande
        if franco is not None:
            entree["francoDomicileTTC"] = franco
        if v.en_conge and v.conge_fin:
            entree["congeJusquau"] = _iso(v.conge_fin)
        resultat.append(entree)
    return resultat


# --------------------------------------------------------------------------------------- produits

def _segments(texte):
    """« Texte avec **gras** » → [{texte, gras}] (format des paragraphes de la fiche)."""
    return [{"texte": m[2:-2], "gras": True} if m.startswith("**") else {"texte": m}
            for m in re.split(r"(\*\*[^*]+\*\*)", texte) if m]


def description_en_blocs(texte):
    """Texte simple (paragraphes, « - » pour les listes, « ## » pour les titres) → blocs de la fiche."""
    blocs = []
    for bloc in re.split(r"\n\s*\n", (texte or "").strip()):
        lignes = [l.strip() for l in bloc.splitlines() if l.strip()]
        if not lignes:
            continue
        if lignes[0].startswith("#"):
            blocs.append({"type": "titre", "texte": lignes[0].lstrip("# ").strip()})
            lignes = lignes[1:]
        if lignes and all(l.startswith(("- ", "• ")) for l in lignes):
            blocs.append({"type": "liste", "elements": [_segments(l[2:].strip()) for l in lignes]})
        elif lignes:
            blocs.append({"type": "paragraphe", "contenu": _segments(" ".join(lignes))})
    return blocs


def _fiche(p, valeurs, request):
    """Contenu riche de la fiche (même forme que FICHES_EXEMPLE de fic-donnees.js)."""
    groupes = defaultdict(list)
    for vc in valeurs:
        c = vc.caracteristique
        if c.format == Caracteristique.Format.NOMBRE and vc.valeur_nombre is not None:
            ligne = {"libelle": c.nom, "valeur": _nombre(vc.valeur_nombre)}
            if c.unite:
                ligne["unite"] = c.unite
        else:
            ligne = {"libelle": c.nom, "valeur": vc.valeur_affichee()}
        if ligne["valeur"] not in ("", None):
            groupes[c.groupe or "Généralités"].append(ligne)
    generalites = [{"libelle": "Marque", "valeur": p.marque.nom}]
    if p.gamme:
        generalites.append({"libelle": "Gamme", "valeur": p.gamme})
    if p.modele:
        generalites.append({"libelle": "Modèle", "valeur": p.modele})
    generalites.append({"libelle": "Référence fabricant", "valeur": p.reference_fabricant})
    groupes_ordonnes = [{"groupe": "Généralités", "lignes": generalites + groupes.pop("Généralités", [])}]
    groupes_ordonnes += [{"groupe": g, "lignes": l} for g, l in groupes.items()]
    logistique = []
    if p.poids_kg:
        logistique.append({"libelle": "Poids", "valeur": _nombre(p.poids_kg), "unite": "kg"})
    if p.longueur_mm and p.largeur_mm and p.hauteur_mm:
        logistique.append({"libelle": "Dimensions (L × l × H)", "valeur": f"{p.longueur_mm} × {p.largeur_mm} × {p.hauteur_mm}", "unite": "mm"})
    if logistique:
        groupes_ordonnes.append({"groupe": "Données logistiques", "lignes": logistique})

    medias = [{"type": "image", "src": _url(request, i.image), "alt": i.texte_alternatif or p.titre}
              for i in sorted(p.images.all(), key=lambda i: (not i.principale, i.ordre))]
    medias += [{"type": "video", "src": v.url, "titre": v.titre} for v in p.videos.all()]
    fabricant = p.fabricant_infos or {}
    fiche = {
        "pointsForts": list(p.points_forts or []),
        "description": description_en_blocs(p.description),
        "auteurDescription": {"type": "vendeur", "nom": p.cree_par_vendeur.nom_commercial} if p.cree_par_vendeur_id
        else {"type": "operateur", "nom": "RohStore"},
        "caracteristiques": groupes_ordonnes,
        "documents": [{"type": d.type.replace("_", "-"), "nom": d.nom, "langue": d.langue, "url": _url(request, d.fichier)}
                      for d in p.documents.all()],
        "securite": {
            "fabricant": {"nom": fabricant.get("nom") or p.marque.nom, **({"site": fabricant["site"]} if fabricant.get("site") else {})},
            "representant": fabricant.get("representant") or "Importateur ou représentant local à confirmer",
            "avertissements": fabricant.get("avertissements") or [],
            "consigne": p.consignes_securite or "Conserver la notice et suivre les consignes du fabricant.",
        },
    }
    if medias:
        fiche["medias"] = medias
    return fiche


def _lignes(texte):
    return [l.strip("-• ").strip() for l in (texte or "").splitlines() if l.strip("-• ").strip()]


def _avis(p):
    """Avis publiés, au format de genererAvis (fic-donnees.js) : la boutique n'invente alors aucun avis."""
    avis = []
    for a in p.avis.all():
        if a.statut != Moderation.PUBLIE:
            continue
        vendeur = a.ligne_commande.sous_commande.vendeur
        initiale = f" {a.auteur.nom[:1]}." if a.auteur.nom else ""
        avis.append({
            "id": f"a{a.pk}",
            "auteur": f"{a.auteur.prenom or 'Client'}{initiale}",
            "date": a.cree_le.date().isoformat(),
            "note": a.note,
            "titre": a.titre,
            "commentaire": a.commentaire,
            "positifs": _lignes(a.points_positifs),
            "negatifs": _lignes(a.points_negatifs),
            "photos": [],
            "recommande": a.recommande if a.recommande is not None else a.note >= 3,
            "achatVerifie": True,  # un avis est toujours rattaché à une ligne de commande (AVI-01)
            "utiles": a.nb_utile,
            "vendeur": vendeur.slug,
            "reponseVendeur": {"vendeur": vendeur.nom_commercial, "date": a.reponse_le.date().isoformat(), "texte": a.reponse_vendeur}
            if a.reponse_vendeur and a.reponse_statut == Moderation.PUBLIE and a.reponse_le else None,
        })
    return avis


def _offre(o, maintenant, plus_bas_30j):
    etat = ETATS.get(o.etat, "neuf")
    stock = max(0, o.dispo or 0)
    prix_ht = o.prix_ht
    entree = {
        "id": o.vendeur.slug if o.etat == Etat.NEUF else f"{o.vendeur.slug}-{o.etat}",
        "idServeur": o.pk,
        "vendeur": o.vendeur.slug,
        "etat": etat,
        "prixHT": prix_ht,
        "stock": stock,
        "delaiJours": (o.delai_sur_commande_jours or o.delai_expedition_jours) if stock == 0 and o.vente_sur_commande
        else o.delai_expedition_jours,
        "paiementLivraison": o.paiement_livraison and o.vendeur.accepte_paiement_livraison,
        "minimum": o.quantite_min,
        "multiple": o.multiple,
        "garantie": {"mois": o.garantie_mois, "type": o.garantie_type} if o.garantie_mois else None,
    }
    if o.etat != Etat.NEUF:
        entree["grade"] = o.get_etat_display()
    if o.vente_sur_commande:
        entree["surCommande"] = True
    if o.reference_vendeur:
        entree["refVendeur"] = o.reference_vendeur
    if o.poids_kg:
        entree["poidsKg"] = _nombre(o.poids_kg)
    paliers = sorted(o.paliers.all(), key=lambda x: x.quantite_min)
    if paliers:
        entree["paliers"] = [{"aPartirDe": x.quantite_min, "prixHT": x.prix_ht} for x in paliers]
    promo, remise = meilleure_promotion(o, prix_ht)
    if promo is not None and remise > 0:
        entree["prixHT"] = prix_ht - remise
        entree["promo"] = {
            "debut": _iso(promo.debut),
            "fin": _iso(promo.fin),
            # Prix barré = prix le plus bas des 30 derniers jours, hors promotion (LIS-10)
            "prixPlusBas30jHT": min(prix_ht, plus_bas_30j.get(o.pk, prix_ht)),
            "type": "flash" if promo.vente_flash else "promotion",
        }
    return entree


def construire_catalogue(request=None):
    maintenant = timezone.now()
    cache_chemins = {}
    offres = list(
        Offre.objects.achetables().avec_disponible()
        .select_related("vendeur", "vendeur__ville")
        .prefetch_related("paliers")
    )
    offres_par_produit = defaultdict(list)
    for o in offres:
        offres_par_produit[o.produit_id].append(o)
    plus_bas_30j = dict(
        HistoriquePrix.objects.filter(offre__in=offres, date__gte=maintenant - timedelta(days=30))
        .values("offre").annotate(m=Min("prix_ht")).values_list("offre", "m"))
    ventes = dict(
        LigneCommande.objects.filter(sous_commande__commande__cree_le__gte=maintenant - timedelta(days=30))
        .values("produit").annotate(n=Sum("quantite")).values_list("produit", "n"))

    valeurs_qs = ValeurCaracteristique.objects.select_related("caracteristique").prefetch_related("valeurs_liste") \
        .order_by("caracteristique__ordre", "caracteristique__nom")
    produits_qs = (
        Produit.objects.filter(statut=Produit.Statut.PUBLIEE)
        .select_related("marque", "categorie", "categorie__parent", "cree_par_vendeur")
        .prefetch_related(Prefetch("caracteristiques", queryset=valeurs_qs), "eans", "images", "videos", "documents",
                          Prefetch("avis", queryset=AvisProduit.objects.select_related("auteur", "ligne_commande__sous_commande__vendeur")))
        .order_by("id")
    )

    libelles, produits = {}, []
    for p in produits_qs:
        valeurs = list(p.caracteristiques.all())
        caracs, mesures = {}, {}
        for vc in valeurs:
            c = vc.caracteristique
            libelles[c.code] = c.nom
            if c.format == Caracteristique.Format.NOMBRE and vc.valeur_nombre is not None:
                mesures[c.code] = _nombre(vc.valeur_nombre)
            # Carte produit (sur_carte) et facettes (filtrable) lisent produit.caracteristiques[code]
            if c.sur_carte or c.filtrable:
                valeur = vc.valeur_affichee()
                if valeur:
                    caracs[c.code] = valeur
        images = [_url(request, i.image) for i in sorted(p.images.all(), key=lambda i: (not i.principale, i.ordre))]
        eans = [e.code for e in p.eans.all()]
        avis = _avis(p)
        produits.append({
            "id": p.id,
            "slug": p.slug,
            "nom": p.titre,
            "marque": p.marque.slug,
            "ref": p.reference_fabricant,
            "ean": eans[0] if eans else None,
            "eans": eans,
            "sku": p.sku,
            "categorie": chemin_categorie(p.categorie, cache_chemins),
            "image": images[0] if images else "",
            "images": images,
            "note": {"moyenne": _nombre(p.note_moyenne), "nb": p.nb_avis} if p.nb_avis else None,
            "ventes30j": ventes.get(p.id, 0),
            "miseEnLigne": _iso(p.cree_le),
            "caracteristiques": caracs,
            "mesures": mesures,
            "poidsKg": _nombre(p.poids_kg),
            "nbQuestions": 0,
            "finSerie": any(o.fin_de_serie for o in offres_par_produit[p.id]),
            "offres": [_offre(o, maintenant, plus_bas_30j) for o in offres_par_produit[p.id]],
            "fiche": _fiche(p, valeurs, request),
            "avis": avis,
        })

    vendeurs_ids = {o.vendeur_id for o in offres}
    delais = defaultdict(list)
    for o in offres:
        delais[o.vendeur_id].append(o.delai_expedition_jours)
    delais_moyens = {k: round(sum(v) / len(v)) for k, v in delais.items()}
    vendeurs = (Vendeur.objects.filter(pk__in=vendeurs_ids) | Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE)) \
        .distinct().select_related("ville").prefetch_related("modes_livraison__villes", "modes_livraison__tranches")

    quartiers = defaultdict(list)
    for v in Ville.objects.filter(active=True).prefetch_related("quartiers").order_by("ordre", "nom"):
        quartiers[v.nom] = [q.nom for q in v.quartiers.all()]
    points_relais = {}
    for pr in PointRelais.objects.filter(actif=True).select_related("ville").order_by("nom"):
        points_relais.setdefault(pr.ville.nom, pr.nom)

    categories = _categories(cache_chemins)
    decimaux = {code for p in produits for code, v in p["mesures"].items() if isinstance(v, float)}
    for c in categories:
        for f in c.get("filtresTechniques", []):
            if f["type"] == "curseur" and f["id"] in decimaux:
                f["pas"] = 0.1

    return {
        "categories": categories,
        "marques": [{"slug": m.slug, "nom": m.nom} for m in Marque.objects.order_by("ordre", "nom")],
        "vendeurs": _vendeurs(vendeurs, delais_moyens),
        "produits": produits,
        "quartiers": dict(quartiers),
        "quartiersExpress": {},
        "pointsRelais": points_relais,
        "villes": list(quartiers),
        "libellesCaracteristiques": libelles,
        "synonymes": [{"id": f"s{s.pk}", "termes": s.liste()} for s in Synonyme.objects.all()],
        "genereLe": _iso(maintenant),
    }
