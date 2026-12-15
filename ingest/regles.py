"""Règles de qualité d'une station Vélib', contrôlées avant l'entrée en staging.

Chaque règle est un couple (raison du rejet, fonction qui dit si la station la respecte).
"""
import time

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


def verifier(station: dict) -> list[str]:
    """Raisons du rejet. Liste vide : la station respecte toutes les règles."""
    return [raison for raison, respectee in REGLES if not respectee(station)]


def trier(stations: list[dict]) -> tuple[list[dict], list[tuple[dict, str]]]:
    """Sépare les stations valides des rejets (station, raison)."""
    valides, rejets = [], []
    for station in stations:
        raisons = verifier(station)
        if raisons:
            rejets.append((station, " ; ".join(raisons)))
        else:
            valides.append(station)
    return valides, rejets
