"""Le catalogue exporté pour la boutique est mis en cache : toute modification qui le change l'invalide."""
from django.core.cache import cache
from django.db.models.signals import post_delete, post_save

from .views import CLE_CACHE


def invalider(sender, **kwargs):
    cache.delete(CLE_CACHE)


def connecter():
    from apps.catalogue.models import Categorie, Marque, Produit, ValeurCaracteristique
    from apps.offres.models import MouvementStock, Offre, PrixDegressif, Stock
    from apps.promotions.models import Promotion
    from apps.vendeurs.models import Vendeur

    # MouvementStock : les quantités de Stock sont modifiées par .update() (sans post_save), chaque mouvement est tracé
    for modele in (Produit, Categorie, Marque, ValeurCaracteristique, Offre, PrixDegressif, Stock, MouvementStock,
                   Promotion, Vendeur):
        post_save.connect(invalider, sender=modele, dispatch_uid=f"boutique-cache-{modele.__name__}-save")
        post_delete.connect(invalider, sender=modele, dispatch_uid=f"boutique-cache-{modele.__name__}-delete")
