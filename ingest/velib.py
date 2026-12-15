"""Connecteur Vélib' Métropole -> staging.velib_raw (API non paginée).

Assemble http (appel), regles (contrôle), store (insertion) et db (connexion).
Les stations refusées vont dans staging.velib_rejets, avec la raison.
"""
import argparse
import json

from ingest import config, http
from ingest.db import connect
from ingest.regles import trier
from ingest.store import new_run_id, store, store_rejets

SOURCE = "velib"
TABLE = "velib_raw"
TABLE_REJETS = "velib_rejets"


def fetch(url: str) -> list[dict]:
    """La liste des stations est sous data.stations."""
    return http.get_json(url)["data"]["stations"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ajouter", metavar="FICHIER",
                        help="JSON de fausses stations ajoutées à la réponse de l'API, pour la démonstration")
    args = parser.parse_args()

    url = config.get("VELIB_URL")
    run_id = new_run_id()
    items = fetch(url)
    if args.ajouter:
        with open(args.ajouter, encoding="utf-8") as f:
            items += json.load(f)

    valides, rejets = trier(items)
    with connect() as conn:
        inserees, doublons = store(conn, TABLE, SOURCE, url, valides, run_id, "station_id")
        nouveaux, connus = store_rejets(conn, TABLE_REJETS, SOURCE, rejets, run_id, "station_id")
    print(f"run {run_id} : {len(items)} lues, {inserees} insérées, {doublons} doublons, "
          f"{len(rejets)} rejetées ({nouveaux} nouvelles, {connus} déjà connues)")


if __name__ == "__main__":
    main()
