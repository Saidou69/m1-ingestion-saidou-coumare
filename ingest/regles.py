"""Règles de qualité contrôlées avant l'entrée en staging.

Chaque règle est un couple (raison du rejet, fonction qui dit si l'objet la respecte).
"""
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation

TOLERANCE = 300  # secondes : l'horloge de l'API peut avancer un peu sur la nôtre


def _entier(valeur) -> bool:
    return type(valeur) is int  # et non isinstance : True serait accepté comme un entier


def _positif(valeur) -> bool:
    return _entier(valeur) and valeur >= 0


def _drapeaux(station: dict) -> bool:
    champs = ("is_installed", "is_renting", "is_returning")
    return all(_entier(station.get(c)) and station[c] in (0, 1) for c in champs)


def _date_passee(valeur) -> bool:
    return _entier(valeur) and 0 < valeur <= time.time() + TOLERANCE


REGLES = [
    ("station_id absent ou non entier", lambda s: _entier(s.get("station_id"))),
    ("num_bikes_available absent, non entier ou négatif", lambda s: _positif(s.get("num_bikes_available"))),
    ("is_installed, is_renting ou is_returning différent de 0 et 1", _drapeaux),
    ("last_reported absent, illisible ou dans le futur", lambda s: _date_passee(s.get("last_reported"))),
]


STATUTS = {"creee", "payee", "expediee", "livree", "retournee"}


def _montant(valeur) -> bool:
    """PostgreSQL envoie les montants en texte exact : "12.50"."""
    try:
        montant = Decimal(valeur) if isinstance(valeur, str) else None
    except InvalidOperation:
        return False
    return montant is not None and montant.is_finite() and montant >= 0


def _dates(commande: dict) -> bool:
    try:
        creee = datetime.fromisoformat(commande["created_at"])
        modifiee = datetime.fromisoformat(commande["updated_at"])
        return creee <= modifiee  # lève TypeError si une seule des deux a un fuseau
    except (KeyError, TypeError, ValueError):
        return False


REGLES_COMMANDES = [
    ("id absent ou non entier", lambda c: _entier(c.get("id"))),
    ("montant absent, illisible ou négatif", lambda c: _montant(c.get("montant"))),
    ("statut inconnu", lambda c: c.get("statut") in STATUTS),
    ("dates absentes, illisibles ou incohérentes", _dates),
]


def verifier(objet: dict, regles=REGLES) -> list[str]:
    """Raisons du rejet. Liste vide : l'objet respecte toutes les règles."""
    return [raison for raison, respectee in regles if not respectee(objet)]


def trier(objets: list[dict], regles=REGLES) -> tuple[list[dict], list[tuple[dict, str]]]:
    """Sépare les objets valides des rejets (objet, raison)."""
    valides, rejets = [], []
    for objet in objets:
        raisons = verifier(objet, regles)
        if raisons:
            rejets.append((objet, " ; ".join(raisons)))
        else:
            valides.append(objet)
    return valides, rejets
