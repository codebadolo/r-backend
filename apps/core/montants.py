"""Prix, TVA et arrondis (section 6.1) : montants en FCFA entiers, sans centimes."""
from decimal import ROUND_HALF_UP, Decimal


def arrondir(montant) -> int:
    return int(Decimal(montant).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def ttc(prix_ht: int, taux_tva) -> int:
    """TTC = HT × (1 + taux), arrondi à l'unité."""
    return arrondir(Decimal(prix_ht) * (Decimal(1) + Decimal(taux_tva) / Decimal(100)))


def tva(prix_ht: int, taux_tva) -> int:
    return ttc(prix_ht, taux_tva) - int(prix_ht)


def pourcentage(montant: int, taux) -> int:
    return arrondir(Decimal(montant) * Decimal(taux) / Decimal(100))


def format_fcfa(montant: int) -> str:
    """1250000 -> '1 250 000 FCFA' (espace comme séparateur de milliers)."""
    return f"{int(montant):,}".replace(",", " ") + " FCFA"
