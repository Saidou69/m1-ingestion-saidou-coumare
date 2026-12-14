"""Connecteur Vélib' Métropole -> staging.velib_raw (API non paginée).

Assemble http (appel), store (insertion) et db (connexion).
"""
from ingest import config, http
from ingest.db import connect
from ingest.store import new_run_id, store

SOURCE = "velib"
TABLE = "velib_raw"


def fetch(url: str) -> list[dict]:
    """La liste des stations est sous data.stations."""
    return http.get_json(url)["data"]["stations"]


def main() -> None:
    url = config.get("VELIB_URL")
    run_id = new_run_id()
    items = fetch(url)
    with connect() as conn:
        inserees, doublons = store(conn, TABLE, SOURCE, url, items, run_id, "station_id")
    print(f"run {run_id} : {inserees} insérées, {doublons} doublons")


if __name__ == "__main__":
    main()
