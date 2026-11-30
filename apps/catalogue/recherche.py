"""
Recherche (RCH) : normalisation tolérante aux accents, à la casse, aux pluriels et à la ponctuation
des références. Implémentation portable (SQLite/PostgreSQL) ; pour de gros volumes, brancher un moteur
dédié (PostgreSQL trigram / Meilisearch) derrière les mêmes fonctions.
"""
import difflib
import re
import unicodedata


def sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte or "") if not unicodedata.combining(c))


def compacter(texte):
    """« USW-PRO-24 » / « usw pro 24 » -> « uswpro24 »."""
    return re.sub(r"[^a-z0-9]", "", sans_accents(texte).lower())


def racine(mot):
    """Singulier/pluriel équivalents, fautes de terminaison fréquentes (« onduleure » -> « ondul »)."""
    mot = mot.lower()
    for suffixe in ("eaux", "aux", "es", "s", "x", "e"):
        if len(mot) > 4 and mot.endswith(suffixe):
            return mot[: -len(suffixe)]
    return mot


def jetons(texte):
    return [racine(m) for m in re.findall(r"[a-z0-9]+", sans_accents(texte).lower()) if m]


def texte_indexe(produit):
    parties = [produit.titre, produit.reference_fabricant, produit.gamme, produit.modele, produit.mots_cles, produit.sku]
    if produit.marque_id:
        parties.append(produit.marque.nom)
    if produit.categorie_id:
        parties.append(produit.categorie.nom)
    if produit.pk:
        parties += list(produit.eans.values_list("code", flat=True))
    texte = " ".join(p for p in parties if p)
    return " ".join(jetons(texte)) + " " + compacter(produit.reference_fabricant)


def etendre_synonymes(mots):
    from .models import Synonyme

    etendus = [set([m]) for m in mots]
    for syn in Synonyme.objects.all():
        groupe = [" ".join(jetons(t)) for t in syn.liste()]
        for i, m in enumerate(mots):
            if m in groupe:
                etendus[i].update(groupe)
    return etendus


def filtrer(queryset, requete):
    """Chaque mot (ou un de ses synonymes) doit apparaître ; une référence compacte exacte suffit."""
    from django.db.models import Q

    mots = jetons(requete)
    if not mots:
        return queryset
    cond = Q()
    for variantes in etendre_synonymes(mots):
        ou = Q()
        for v in variantes:
            for sous in v.split():
                ou |= Q(texte_recherche__contains=sous)
        cond &= ou
    compact = compacter(requete)
    if len(compact) >= 4:
        cond |= Q(texte_recherche__contains=compact)
    return queryset.filter(cond)


def correspondance_exacte(requete):
    """RCH-03 : référence fabricant, EAN, SKU ou référence vendeur saisis en entier."""
    from apps.offres.models import Offre

    from .models import CodeEAN, Produit

    brut = requete.strip()
    compact = compacter(brut)
    if not compact:
        return None
    ean = CodeEAN.objects.filter(code=brut).select_related("produit").first()
    if ean:
        return ean.produit
    p = Produit.objects.filter(sku__iexact=brut).first()
    if p:
        return p
    for p in Produit.objects.filter(texte_recherche__contains=compact).only("reference_fabricant", "slug")[:20]:
        if compacter(p.reference_fabricant) == compact:
            return p
    o = Offre.objects.filter(reference_vendeur__iexact=brut).select_related("produit").first()
    return o.produit if o else None


def suggestion_orthographe(requete):
    """RCH-06 : « Vouliez-vous dire … ? » à partir du vocabulaire du catalogue."""
    from .models import Categorie, Marque

    vocab = set()
    for nom in list(Marque.objects.values_list("nom", flat=True)) + list(Categorie.objects.values_list("nom", flat=True)):
        vocab.update(re.findall(r"[a-z0-9]+", sans_accents(nom).lower()))
    corrige, change = [], False
    for mot in re.findall(r"[a-z0-9]+", sans_accents(requete).lower()):
        proche = difflib.get_close_matches(mot, vocab, n=1, cutoff=0.75)
        if proche and proche[0] != mot:
            corrige.append(proche[0])
            change = True
        else:
            corrige.append(mot)
    return " ".join(corrige) if change else None
