"""Connecteur Vélib' Métropole -> staging.velib_raw.

Une ligne par station. Ne crée aucune table : si velib_raw manque, le script
plante (la structure vit dans le dépôt m1-db, migration 002).
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone

import oracledb
import requests

from ingest.db import connect

SOURCE = "velib"
URL = (
    "https://velib-metropole-opendata.smovengo.cloud"
    "/opendata/Velib_Metropole/station_status.json"
)

INSERT = (
    "INSERT INTO velib_raw (source, endpoint, external_id, run_id, payload, payload_hash) "
    "VALUES (:1, :2, :3, :4, :5, :6)"
)


def fetch() -> list[dict]:
    """Appelle l'API et renvoie la liste des stations. Ne connaît pas la base."""
    resp = requests.get(URL, timeout=10)
    resp.raise_for_status()  # 4xx / 5xx -> exception : on ne stocke pas une erreur
    return resp.json()["data"]["stations"]


def store(items: list[dict], run_id: str) -> tuple[int, int]:
    """Insère chaque station telle quelle. Ne connaît pas l'API."""
    inserees = doublons = 0
    with connect() as conn, conn.cursor() as cur:  # une connexion, un curseur
        for item in items:
            external_id = str(item["station_id"])
            raw = json.dumps(item, sort_keys=True)  # hash de l'objet, pas de la réponse
            payload_hash = hashlib.sha256(raw.encode()).hexdigest()
            try:
                cur.execute(INSERT, [SOURCE, URL, external_id, run_id, raw, payload_hash])
                inserees += 1
            except oracledb.IntegrityError as e:
                (err,) = e.args
                if err.code != 1:  # autre chose que ORA-00001 : on ne masque pas
                    raise
                doublons += 1  # déjà en base avec ce contenu : on compte et on continue
        conn.commit()  # un seul commit : tout est écrit, ou rien
    return inserees, doublons


def new_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"


if __name__ == "__main__":
    run_id = new_run_id()
    inserees, doublons = store(fetch(), run_id)
    print(f"run {run_id} : {inserees} insérées, {doublons} doublons")
