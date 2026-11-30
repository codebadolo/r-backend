"""
Rapports et statistiques (CDC §5.13, ADM-RAP).

Chaque rapport renvoie le même format, affiché tel quel par le back-office :
{
  code, titre, periode: {debut, fin}, precedente: {debut, fin},
  synthese: [{code, libelle, unite, valeur, precedent, variation}],
  graphique: {type: "ligne" | "barres", x, series: [{cle, libelle, unite}], donnees: [...]},
  tableau: {colonnes: [{cle, libelle, unite}], lignes: [...]},
  dimensions: [...]   # regroupements proposés (rapport Ventes)
}
Période : `debut` et `fin` inclus (dates locales), par défaut les 30 derniers jours ; la période précédente
a la même durée et se termine la veille de `debut`.
"""
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from apps.catalogue.models import Produit, RechercheSansResultat
from apps.commandes.models import Commande, SousCommande, StatutSC
from apps.comptes.models import Entreprise, Utilisateur
from apps.devis.models import DemandeDevis, Devis
from apps.litiges.models import Reclamation, Ticket
from apps.offres.models import Offre
from apps.paiements.models import Paiement
from apps.vendeurs.models import Vendeur

from .services import lignes_vendues, variation, ventes

FCFA, NOMBRE, POURCENT, HEURES = "fcfa", "nombre", "pourcentage", "heures"


class Periode:
    def __init__(self, debut: date, fin: date):
        self.debut, self.fin = debut, fin
        tz = timezone.get_current_timezone()
        self.du = timezone.make_aware(datetime.combine(debut, time.min), tz)
        self.au = timezone.make_aware(datetime.combine(fin + timedelta(days=1), time.min), tz)

    def precedente(self):
        duree = (self.fin - self.debut).days + 1
        return Periode(self.debut - timedelta(days=duree), self.debut - timedelta(days=1))

    def json(self):
        return {"debut": self.debut, "fin": self.fin}


def periode_depuis(params):
    aujourd_hui = timezone.localdate()
    try:
        fin = date.fromisoformat(params.get("fin")) if params.get("fin") else aujourd_hui
        debut = date.fromisoformat(params.get("debut")) if params.get("debut") else fin - timedelta(days=29)
    except ValueError:
        fin, debut = aujourd_hui, aujourd_hui - timedelta(days=29)
    if debut > fin:
        debut, fin = fin, debut
    return Periode(debut, min(fin, debut + timedelta(days=731)))


def _indic(code, libelle, unite, calcul, p, prec):
    v, avant = calcul(p), calcul(prec)
    return {"code": code, "libelle": libelle, "unite": unite, "valeur": v, "precedent": avant, "variation": variation(v, avant)}


def _pct(n, d):
    return round(n * 100 / d, 1) if d else None


# --------------------------------------------------------------------------- Ventes
DIMENSIONS_VENTES = {
    "jour": "Jour", "semaine": "Semaine", "mois": "Mois", "categorie": "Catégorie", "marque": "Marque",
    "vendeur": "Vendeur", "ville": "Ville", "type_client": "Type de client", "moyen": "Moyen de paiement",
}


def _ventes_p(p):
    return ventes().filter(date_vente__gte=p.du, date_vente__lt=p.au)


def rapport_ventes(p, prec, params):
    dimension = params.get("dimension") if params.get("dimension") in DIMENSIONS_VENTES else "jour"

    def volume(x):
        return _ventes_p(x).aggregate(s=Sum("total_ttc"))["s"] or 0

    def nb(x):
        return _ventes_p(x).values("commande_id").distinct().count()

    def panier(x):
        n = nb(x)
        return round(volume(x) / n) if n else 0

    synthese = [
        _indic("volume", "Volume d'affaires", FCFA, volume, p, prec),
        _indic("commandes", "Commandes", NOMBRE, nb, p, prec),
        _indic("panier", "Panier moyen", FCFA, panier, p, prec),
    ]
    scs = _ventes_p(p)
    lignes_p = lignes_vendues().filter(date_vente__gte=p.du, date_vente__lt=p.au)
    if dimension in ("jour", "semaine", "mois"):
        trunc = {"jour": TruncDate, "semaine": TruncWeek, "mois": TruncMonth}[dimension]
        rows = (scs.annotate(cle=trunc("date_vente")).values("cle")
                .annotate(montant=Sum("total_ttc"), commandes=Count("commande_id", distinct=True),
                          commissions=Sum("commission_montant")).order_by("cle"))
        rows = [{**r, "cle": r["cle"].date() if isinstance(r["cle"], datetime) else r["cle"]} for r in rows]
        if dimension == "jour":
            par = {r["cle"]: r for r in rows}
            rows = [par.get(p.debut + timedelta(days=i), {"cle": p.debut + timedelta(days=i), "montant": 0, "commandes": 0,
                                                          "commissions": 0}) for i in range((p.fin - p.debut).days + 1)]
        type_graph = "ligne"
    elif dimension in ("categorie", "marque"):
        champ = {"categorie": "produit__categorie__nom", "marque": "produit__marque__nom"}[dimension]
        rows = list(lignes_p.values(cle=F(champ)).annotate(montant=Sum("total_ttc"), quantite=Sum("quantite"),
                                                            commandes=Count("sous_commande__commande_id", distinct=True))
                    .order_by("-montant"))
        type_graph = "barres"
    else:
        if dimension == "vendeur":
            qs = scs.values(cle=F("vendeur__nom_commercial"))
        elif dimension == "ville":
            qs = scs.values(cle=KeyTextTransform("ville", "commande__adresse_livraison"))
        elif dimension == "moyen":
            qs = scs.values(cle=F("commande__moyen_paiement"))
        if dimension == "type_client":
            pro = scs.filter(commande__entreprise__isnull=False).aggregate(m=Sum("total_ttc"), c=Count("commande_id", distinct=True))
            part = scs.filter(commande__entreprise__isnull=True).aggregate(m=Sum("total_ttc"), c=Count("commande_id", distinct=True))
            rows = [{"cle": "Entreprises / organisations", "montant": pro["m"] or 0, "commandes": pro["c"]},
                    {"cle": "Particuliers", "montant": part["m"] or 0, "commandes": part["c"]}]
        else:
            rows = list(qs.annotate(montant=Sum("total_ttc"), commandes=Count("commande_id", distinct=True),
                                    commissions=Sum("commission_montant")).order_by("-montant"))
            if dimension == "moyen":
                rows = [{**r, "cle": Commande.MoyenPaiement(r["cle"]).label if r["cle"] in Commande.MoyenPaiement.values
                         else r["cle"]} for r in rows]
        type_graph = "barres"
    colonnes = [{"cle": "cle", "libelle": DIMENSIONS_VENTES[dimension]},
                {"cle": "montant", "libelle": "Volume TTC", "unite": FCFA},
                {"cle": "commandes", "libelle": "Commandes", "unite": NOMBRE}]
    if rows and "quantite" in rows[0]:
        colonnes.append({"cle": "quantite", "libelle": "Quantité", "unite": NOMBRE})
    if rows and "commissions" in rows[0]:
        colonnes.append({"cle": "commissions", "libelle": "Commissions", "unite": FCFA})
    for r in rows:
        r["montant"] = r.get("montant") or 0
        r["cle"] = r["cle"] if r["cle"] not in (None, "") else "Non renseigné"
    return {
        "titre": "Ventes", "synthese": synthese, "dimensions": [{"value": k, "label": v} for k, v in DIMENSIONS_VENTES.items()],
        "dimension": dimension,
        "graphique": {"type": type_graph, "x": "cle", "series": [{"cle": "montant", "libelle": "Volume TTC", "unite": FCFA}],
                      "donnees": rows[:31] if type_graph == "barres" else rows},
        "tableau": {"colonnes": colonnes, "lignes": rows},
    }


# --------------------------------------------------------------------------- Commissions
def rapport_commissions(p, prec, params):
    def total(x):
        return _ventes_p(x).aggregate(s=Sum("commission_montant"))["s"] or 0

    def taux(x):
        agg = _ventes_p(x).aggregate(c=Sum("commission_montant"), v=Sum("total_articles_ttc"))
        return _pct(agg["c"] or 0, agg["v"] or 0)

    scs = _ventes_p(p)
    par_vendeur = list(scs.values(cle=F("vendeur__nom_commercial"))
                       .annotate(ventes=Sum("total_articles_ttc"), commissions=Sum("commission_montant")).order_by("-commissions"))
    par_categorie = list(lignes_vendues().filter(date_vente__gte=p.du, date_vente__lt=p.au)
                         .values(cle=F("produit__categorie__nom"))
                         .annotate(ventes=Sum("total_ttc"), commissions=Sum("commission_montant")).order_by("-commissions"))
    vue = params.get("dimension") if params.get("dimension") in ("vendeur", "categorie") else "vendeur"
    rows = par_vendeur if vue == "vendeur" else par_categorie
    for r in rows:
        r["taux_effectif"] = _pct(r["commissions"] or 0, r["ventes"] or 0)
    return {
        "titre": "Commissions et revenus",
        "synthese": [_indic("commissions", "Commissions", FCFA, total, p, prec),
                     _indic("taux", "Taux effectif moyen", POURCENT, taux, p, prec)],
        "dimensions": [{"value": "vendeur", "label": "Par vendeur"}, {"value": "categorie", "label": "Par catégorie"}],
        "dimension": vue,
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "commissions", "libelle": "Commissions", "unite": FCFA}],
                      "donnees": rows[:20]},
        "tableau": {"colonnes": [{"cle": "cle", "libelle": "Vendeur" if vue == "vendeur" else "Catégorie"},
                                 {"cle": "ventes", "libelle": "Ventes TTC", "unite": FCFA},
                                 {"cle": "commissions", "libelle": "Commissions", "unite": FCFA},
                                 {"cle": "taux_effectif", "libelle": "Taux effectif", "unite": POURCENT}],
                    "lignes": rows},
    }


# --------------------------------------------------------------------------- Vendeurs
def _heures(td):
    return round(td.total_seconds() / 3600, 1) if td else None


def rapport_vendeurs(p, prec, params):
    def actifs(x):
        return Vendeur.objects.filter(statut__in=Vendeur.STATUTS_VENTE, cree_le__lt=x.au).count()

    def nouveaux(x):
        return Vendeur.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).count()

    synthese = [_indic("actifs", "Vendeurs actifs", NOMBRE, actifs, p, prec),
                _indic("nouveaux", "Nouveaux vendeurs", NOMBRE, nouveaux, p, prec),
                {"code": "suspendus", "libelle": "Suspendus / restreints", "unite": NOMBRE, "precedent": None, "variation": None,
                 "valeur": Vendeur.objects.filter(statut__in=[Vendeur.Statut.SUSPENDU, Vendeur.Statut.RESTREINT]).count()}]
    scs = SousCommande.objects.filter(commande__paye_le__gte=p.du, commande__paye_le__lt=p.au)
    rows = []
    for v in Vendeur.objects.filter(sous_commandes__in=scs).distinct():
        mes = scs.filter(vendeur=v)
        agg = mes.exclude(statut__in=[StatutSC.ANNULEE, StatutSC.REFUSEE, StatutSC.EXPIREE]).aggregate(m=Sum("total_ttc"))
        delai_acc = mes.filter(acceptee_le__isnull=False).aggregate(
            d=Avg(ExpressionWrapper(F("acceptee_le") - F("commande__paye_le"), output_field=DurationField())))["d"]
        delai_exp = mes.filter(expediee_le__isnull=False, acceptee_le__isnull=False).aggregate(
            d=Avg(ExpressionWrapper(F("expediee_le") - F("acceptee_le"), output_field=DurationField())))["d"]
        total = mes.count()
        refus = mes.filter(statut__in=[StatutSC.REFUSEE, StatutSC.EXPIREE, StatutSC.ANNULEE]).count()
        rows.append({"cle": v.nom_commercial, "statut": v.get_statut_display(), "montant": agg["m"] or 0,
                     "sous_commandes": total, "taux_annulation": _pct(refus, total),
                     "delai_acceptation_h": _heures(delai_acc), "delai_expedition_h": _heures(delai_exp),
                     "note": float(v.note_moyenne) if v.note_moyenne else None,
                     "incidents": v.incidents.filter(date__gte=p.du, date__lt=p.au, annule=False).count()})
    tri = "note" if params.get("dimension") == "qualite" else "montant"
    rows.sort(key=lambda r: (r[tri] is None, -(r[tri] or 0)))
    return {
        "titre": "Vendeurs", "synthese": synthese,
        "dimensions": [{"value": "ventes", "label": "Classement par ventes"}, {"value": "qualite", "label": "Classement par qualité"}],
        "dimension": "qualite" if tri == "note" else "ventes",
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "montant", "libelle": "Ventes TTC", "unite": FCFA}],
                      "donnees": rows[:15]},
        "tableau": {"colonnes": [
            {"cle": "cle", "libelle": "Vendeur"}, {"cle": "statut", "libelle": "Statut"},
            {"cle": "montant", "libelle": "Ventes TTC", "unite": FCFA}, {"cle": "sous_commandes", "libelle": "Sous-commandes", "unite": NOMBRE},
            {"cle": "taux_annulation", "libelle": "Refus / annulations", "unite": POURCENT},
            {"cle": "delai_acceptation_h", "libelle": "Délai d'acceptation", "unite": HEURES},
            {"cle": "delai_expedition_h", "libelle": "Délai d'expédition", "unite": HEURES},
            {"cle": "note", "libelle": "Note"}, {"cle": "incidents", "libelle": "Incidents qualité", "unite": NOMBRE}],
            "lignes": rows},
    }


# --------------------------------------------------------------------------- Paiements
def rapport_paiements(p, prec, params):
    def qs(x):
        return Paiement.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).exclude(moyen=Paiement.Moyen.LIVRAISON)

    def reussite(x):
        q = qs(x).exclude(statut__in=[Paiement.Statut.INITIE, Paiement.Statut.EN_ATTENTE])
        return _pct(q.filter(statut__in=[Paiement.Statut.REUSSI, Paiement.Statut.REMBOURSE, Paiement.Statut.REMBOURSE_PARTIEL]).count(),
                    q.count())

    def encaisse(x):
        return qs(x).filter(statut=Paiement.Statut.REUSSI).aggregate(s=Sum("montant"))["s"] or 0

    rows = []
    for r in qs(p).values("moyen", "operateur").annotate(
            total=Count("id"), reussis=Count("id", filter=Q(statut=Paiement.Statut.REUSSI)),
            echecs=Count("id", filter=Q(statut=Paiement.Statut.ECHOUE)),
            montant=Sum("montant", filter=Q(statut=Paiement.Statut.REUSSI)),
            delai=Avg(ExpressionWrapper(F("confirme_le") - F("cree_le"), output_field=DurationField()),
                      filter=Q(confirme_le__isnull=False))).order_by("-total"):
        libelle = Paiement.Moyen(r["moyen"]).label
        if r["operateur"]:
            libelle += f" · {Paiement.Operateur(r['operateur']).label}"
        rows.append({"cle": libelle, "total": r["total"], "reussis": r["reussis"], "echecs": r["echecs"],
                     "taux": _pct(r["reussis"], r["reussis"] + r["echecs"]), "montant": r["montant"] or 0,
                     "delai_min": round(r["delai"].total_seconds() / 60, 1) if r["delai"] else None})
    motifs = list(qs(p).filter(statut=Paiement.Statut.ECHOUE).values(cle=F("motif_echec")).annotate(nombre=Count("id"))
                  .order_by("-nombre")[:10])
    return {
        "titre": "Paiements",
        "synthese": [_indic("reussite", "Taux de réussite", POURCENT, reussite, p, prec),
                     _indic("encaisse", "Montant encaissé", FCFA, encaisse, p, prec)],
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "taux", "libelle": "Taux de réussite", "unite": POURCENT}],
                      "donnees": rows},
        "tableau": {"colonnes": [
            {"cle": "cle", "libelle": "Moyen / opérateur"}, {"cle": "total", "libelle": "Tentatives", "unite": NOMBRE},
            {"cle": "reussis", "libelle": "Réussis", "unite": NOMBRE}, {"cle": "echecs", "libelle": "Échecs", "unite": NOMBRE},
            {"cle": "taux", "libelle": "Taux de réussite", "unite": POURCENT}, {"cle": "montant", "libelle": "Encaissé", "unite": FCFA},
            {"cle": "delai_min", "libelle": "Délai de confirmation (min)"}],
            "lignes": rows},
        "tableau_secondaire": {"titre": "Motifs d'échec", "colonnes": [{"cle": "cle", "libelle": "Motif"},
                                                                         {"cle": "nombre", "libelle": "Nombre", "unite": NOMBRE}],
                               "lignes": motifs},
    }


# --------------------------------------------------------------------------- Service client et litiges
def rapport_service_client(p, prec, params):
    def tickets(x):
        return Ticket.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).count()

    def reclamations(x):
        return Reclamation.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).count()

    def satisfaction(x):
        s = Ticket.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au, satisfaction__isnull=False).aggregate(m=Avg("satisfaction"))["m"]
        return round(s, 2) if s else None

    recl = Reclamation.objects.filter(cree_le__gte=p.du, cree_le__lt=p.au)
    vue = params.get("dimension") if params.get("dimension") in ("motif", "vendeur", "issue", "tickets") else "motif"
    if vue == "tickets":
        rows = list(Ticket.objects.filter(cree_le__gte=p.du, cree_le__lt=p.au).values(cle=F("motif"))
                    .annotate(nombre=Count("id"), ouverts=Count("id", filter=~Q(statut__in=["resolu", "ferme"]))).order_by("-nombre"))
        colonnes = [{"cle": "cle", "libelle": "Motif"}, {"cle": "nombre", "libelle": "Tickets", "unite": NOMBRE},
                    {"cle": "ouverts", "libelle": "Encore ouverts", "unite": NOMBRE}]
    else:
        champ = {"motif": "motif", "vendeur": "sous_commande__vendeur__nom_commercial", "issue": "statut"}[vue]
        rows = list(recl.values(cle=F(champ)).annotate(nombre=Count("id"), montant=Sum("montant_rembourse"),
                                                       mediations=Count("id", filter=Q(statut="mediation"))).order_by("-nombre"))
        libelles = dict(Reclamation.Motif.choices) if vue == "motif" else dict(Reclamation.Statut.choices) if vue == "issue" else {}
        rows = [{**r, "cle": libelles.get(r["cle"], r["cle"]), "montant": r["montant"] or 0} for r in rows]
        colonnes = [{"cle": "cle", "libelle": {"motif": "Motif", "vendeur": "Vendeur", "issue": "Issue"}[vue]},
                    {"cle": "nombre", "libelle": "Réclamations", "unite": NOMBRE},
                    {"cle": "mediations", "libelle": "En médiation", "unite": NOMBRE},
                    {"cle": "montant", "libelle": "Remboursé", "unite": FCFA}]
    return {
        "titre": "Service client et litiges",
        "synthese": [_indic("tickets", "Tickets", NOMBRE, tickets, p, prec),
                     _indic("reclamations", "Réclamations", NOMBRE, reclamations, p, prec),
                     _indic("satisfaction", "Satisfaction moyenne (/5)", NOMBRE, satisfaction, p, prec)],
        "dimensions": [{"value": "motif", "label": "Réclamations par motif"}, {"value": "vendeur", "label": "Réclamations par vendeur"},
                       {"value": "issue", "label": "Réclamations par issue"}, {"value": "tickets", "label": "Tickets par motif"}],
        "dimension": vue,
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "nombre", "libelle": "Nombre", "unite": NOMBRE}],
                      "donnees": rows[:15]},
        "tableau": {"colonnes": colonnes, "lignes": rows},
    }


# --------------------------------------------------------------------------- Catalogue (P2)
def rapport_catalogue(p, prec, params):
    rows = []
    for c in (Produit.objects.values(cle=F("categorie__nom"))
              .annotate(fiches=Count("id", distinct=True),
                        publiees=Count("id", filter=Q(statut=Produit.Statut.PUBLIEE), distinct=True),
                        nb_offres=Count("offres", distinct=True),
                        actives=Count("offres", filter=Q(offres__statut=Offre.Statut.ACTIVE), distinct=True),
                        ruptures=Count("offres", filter=Q(offres__statut=Offre.Statut.RUPTURE), distinct=True))
              .order_by("-fiches")):
        c["taux_rupture"] = _pct(c["ruptures"], c["nb_offres"])
        rows.append(c)
    sans_offre = Produit.objects.filter(statut=Produit.Statut.PUBLIEE).exclude(offres__statut=Offre.Statut.ACTIVE).count()
    return {
        "titre": "Catalogue",
        "synthese": [
            {"code": "fiches", "libelle": "Fiches publiées", "unite": NOMBRE, "precedent": None, "variation": None,
             "valeur": Produit.objects.filter(statut=Produit.Statut.PUBLIEE).count()},
            {"code": "offres", "libelle": "Offres actives", "unite": NOMBRE, "precedent": None, "variation": None,
             "valeur": Offre.objects.filter(statut=Offre.Statut.ACTIVE).count()},
            {"code": "sans_offre", "libelle": "Fiches sans offre active", "unite": NOMBRE, "precedent": None, "variation": None,
             "valeur": sans_offre}],
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "fiches", "libelle": "Fiches", "unite": NOMBRE},
                                                              {"cle": "actives", "libelle": "Offres actives", "unite": NOMBRE}],
                      "donnees": rows},
        "tableau": {"colonnes": [
            {"cle": "cle", "libelle": "Catégorie"}, {"cle": "fiches", "libelle": "Fiches", "unite": NOMBRE},
            {"cle": "publiees", "libelle": "Publiées", "unite": NOMBRE}, {"cle": "nb_offres", "libelle": "Offres", "unite": NOMBRE},
            {"cle": "actives", "libelle": "Actives", "unite": NOMBRE}, {"cle": "taux_rupture", "libelle": "Taux de rupture", "unite": POURCENT}],
            "lignes": rows},
    }


# --------------------------------------------------------------------------- Recherche (P2)
def rapport_recherche(p, prec, params):
    rows = list(RechercheSansResultat.objects.order_by("-nombre").values(cle=F("terme"), recherches=F("nombre"), derniere_fois=F("derniere"))[:50])
    return {
        "titre": "Recherche",
        "synthese": [{"code": "termes", "libelle": "Termes sans résultat", "unite": NOMBRE, "precedent": None, "variation": None,
                      "valeur": RechercheSansResultat.objects.count()}],
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "recherches", "libelle": "Recherches", "unite": NOMBRE}],
                      "donnees": rows[:15]},
        "tableau": {"colonnes": [{"cle": "cle", "libelle": "Terme recherché sans résultat"},
                                 {"cle": "recherches", "libelle": "Recherches", "unite": NOMBRE},
                                 {"cle": "derniere_fois", "libelle": "Dernière fois", "unite": "date"}],
                    "lignes": rows},
        "note": "Mots-clés les plus recherchés et taux de clic : nécessitent la journalisation des recherches (à brancher).",
    }


# --------------------------------------------------------------------------- Devis (P2)
def rapport_devis(p, prec, params):
    def demandes(x):
        return DemandeDevis.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).count()

    def transformation(x):
        d = Devis.objects.filter(cree_le__gte=x.du, cree_le__lt=x.au).exclude(statut__in=["a_repondre", "remplace"])
        return _pct(d.filter(statut="accepte").count(), d.count())

    libelles = dict(Devis.Statut.choices)
    rows = [{**r, "cle": libelles.get(r["cle"], r["cle"])} for r in
            Devis.objects.filter(cree_le__gte=p.du, cree_le__lt=p.au).values(cle=F("statut")).annotate(nombre=Count("id"))
            .order_by("-nombre")]
    return {
        "titre": "Devis",
        "synthese": [_indic("demandes", "Demandes de devis", NOMBRE, demandes, p, prec),
                     _indic("transformation", "Taux de transformation", POURCENT, transformation, p, prec)],
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "nombre", "libelle": "Devis", "unite": NOMBRE}], "donnees": rows},
        "tableau": {"colonnes": [{"cle": "cle", "libelle": "Statut"}, {"cle": "nombre", "libelle": "Devis", "unite": NOMBRE}],
                    "lignes": rows},
    }


# --------------------------------------------------------------------------- Acheteurs (P2)
def rapport_acheteurs(p, prec, params):
    def nouveaux(x):
        return Utilisateur.objects.filter(is_staff=False, date_joined__gte=x.du, date_joined__lt=x.au).count()

    def recurrents(x):
        return (Commande.objects.filter(paye_le__gte=x.du, paye_le__lt=x.au).values("acheteur")
                .annotate(n=Count("id")).filter(n__gt=1).count())

    rows = list(_ventes_p(p).values(cle=KeyTextTransform("ville", "commande__adresse_livraison"))
                .annotate(acheteurs=Count("commande__acheteur", distinct=True), montant=Sum("total_ttc")).order_by("-acheteurs"))
    for r in rows:
        r["cle"] = r["cle"] or "Non renseigné"
    return {
        "titre": "Acheteurs",
        "synthese": [_indic("nouveaux", "Nouveaux acheteurs", NOMBRE, nouveaux, p, prec),
                     _indic("recurrents", "Acheteurs récurrents", NOMBRE, recurrents, p, prec),
                     {"code": "entreprises", "libelle": "Comptes entreprise", "unite": NOMBRE, "precedent": None,
                      "variation": None, "valeur": Entreprise.objects.count()}],
        "graphique": {"type": "barres", "x": "cle", "series": [{"cle": "acheteurs", "libelle": "Acheteurs", "unite": NOMBRE}],
                      "donnees": rows[:15]},
        "tableau": {"colonnes": [{"cle": "cle", "libelle": "Ville"}, {"cle": "acheteurs", "libelle": "Acheteurs", "unite": NOMBRE},
                                 {"cle": "montant", "libelle": "Volume TTC", "unite": FCFA}],
                    "lignes": rows},
    }


RAPPORTS = {
    "ventes": ("Ventes", "P1", rapport_ventes),
    "commissions": ("Commissions et revenus", "P1", rapport_commissions),
    "vendeurs": ("Vendeurs", "P1", rapport_vendeurs),
    "paiements": ("Paiements", "P1", rapport_paiements),
    "service_client": ("Service client et litiges", "P1", rapport_service_client),
    "catalogue": ("Catalogue", "P2", rapport_catalogue),
    "recherche": ("Recherche", "P2", rapport_recherche),
    "devis": ("Devis", "P2", rapport_devis),
    "acheteurs": ("Acheteurs", "P2", rapport_acheteurs),
}


def produire(code, params):
    p = periode_depuis(params)
    prec = p.precedente()
    r = RAPPORTS[code][2](p, prec, params)
    return {"code": code, "periode": p.json(), "precedente": prec.json(), **r}
