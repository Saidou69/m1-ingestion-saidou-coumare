"""Alerte écrite quand une tâche échoue pour de bon, après tous ses essais."""
from datetime import datetime, timezone
from pathlib import Path


def ecrire(fichier: Path, dag: str, tache: str, run: str, essai: int, erreur) -> str:
    """Ajoute une ligne au journal des alertes et la renvoie."""
    # L'heure de l'alerte est bien l'heure réelle : elle ne sert à choisir aucune donnée.
    ligne = (f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} ECHEC dag={dag} tache={tache} "
             f"run={run} essai={essai} erreur={erreur!r}")
    with open(fichier, "a", encoding="utf-8") as f:
        f.write(ligne + "\n")
    return ligne
