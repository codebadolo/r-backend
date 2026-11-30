import re


def normaliser_telephone(valeur: str, indicatif="226") -> str:
    """Normalise un numéro burkinabè au format +226XXXXXXXX (8 chiffres locaux)."""
    if not valeur:
        return valeur
    chiffres = re.sub(r"\D", "", str(valeur))
    if chiffres.startswith("00"):
        chiffres = chiffres[2:]
    if len(chiffres) == 8:
        chiffres = indicatif + chiffres
    return "+" + chiffres


def masquer_telephone(valeur: str) -> str:
    if not valeur or len(valeur) < 6:
        return valeur
    return valeur[:6] + "•" * (len(valeur) - 8) + valeur[-2:]
