"""Les étapes du pipeline, appelées par le DAG. Aucune ne connaît Airflow.

Chaque étape reçoit la période à traiter et passe à la suivante un chemin de fichier
ou des compteurs, jamais les données.
"""
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import oracledb

from ingest import (commandes, config, ranger, ranger_commandes, regles, repondre,
                    repondre_commandes, velib)
from ingest.db import connect
from ingest.store import store, store_rejets

log = logging.getLogger("pipeline")


@dataclass(frozen=True)
class Source:
    nom: str                # colonne source en staging
    table: str
    cle: str                # champ identifiant de l'objet
    regles: list
    extraire: Callable      # (start, end) -> objets de la période
    endpoint: Callable
    transformation: object  # module avec reste() et ranger()
    reponse: object         # module avec repondre()


def _extraire_commandes(start: datetime, end: datetime) -> list[dict]:
    with commandes.connect_source() as src:
        return commandes.fetch_between(src, start, end)


def _url_velib() -> str:
    return config.get("VELIB_URL")


SOURCES = {
    "commandes": Source(commandes.SOURCE, "commandes", "id", regles.REGLES_COMMANDES,
                        _extraire_commandes, commandes.endpoint,
                        ranger_commandes, repondre_commandes),
    "velib": Source(velib.SOURCE, "velib", "station_id", regles.REGLES,
                    lambda start, end: velib.fetch_between(_url_velib(), start, end), _url_velib,
                    ranger, repondre),
}


def oracle_repond() -> bool:
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM dual")
        return True
    except oracledb.Error as exc:
        log.warning("Oracle ne répond pas encore : %s", exc)
        return False


def extraire(source: str, start: datetime, end: datetime, dossier: Path) -> dict:
    items = SOURCES[source].extraire(start, end)
    fichier = Path(dossier) / start.date().isoformat() / f"{source}.brut.json"
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(items), encoding="utf-8")
    log.info("source=%s periode=[%s, %s[ lues=%d", source, start, end, len(items))
    return {"source": source, "brut": str(fichier), "lues": len(items)}


def valider(extrait: dict) -> dict:
    brut = Path(extrait["brut"])
    items = json.loads(brut.read_text(encoding="utf-8"))
    valides, rejets = regles.trier(items, SOURCES[extrait["source"]].regles)
    fichiers = {}
    for nom, contenu in (("valides", valides), ("rejets", rejets)):
        fichier = brut.with_name(brut.name.replace(".brut.", f".{nom}."))
        fichier.write_text(json.dumps(contenu), encoding="utf-8")
        fichiers[nom] = str(fichier)
    log.info("source=%s valides=%d rejets=%d", extrait["source"], len(valides), len(rejets))
    return {"source": extrait["source"], **fichiers}


def charger(valide: dict, run_id: str) -> dict:
    """Insère les objets valides et les rejets d'une source en staging."""
    s = SOURCES[valide["source"]]
    valides = json.loads(Path(valide["valides"]).read_text(encoding="utf-8"))
    rejets = json.loads(Path(valide["rejets"]).read_text(encoding="utf-8"))
    with connect() as conn:
        inserees, doublons = store(conn, f"{s.table}_raw", s.nom, s.endpoint(), valides, run_id, s.cle)
        store_rejets(conn, f"{s.table}_rejets", s.nom, rejets, run_id, s.cle)
    return {"lues": len(valides) + len(rejets), "inserees": inserees,
            "doublons": doublons, "rejetees": len(rejets)}


def reste_a_ranger(sources: list[str], start: datetime, end: datetime) -> int:
    return sum(SOURCES[s].transformation.reste(start, end) for s in sources)


def ranger_source(source: str, start: datetime, end: datetime) -> int:
    ecrites = SOURCES[source].transformation.ranger(start, end)
    log.info("integration source=%s ecrites=%d", source, ecrites)
    return ecrites


def repondre_source(source: str) -> int:
    ecrites = SOURCES[source].reponse.repondre()
    log.info("mart source=%s ecrites=%d", source, ecrites)
    return ecrites
