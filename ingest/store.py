"""Insertion en staging : une ligne par objet, doublons comptés, un commit par lot.

Ne sait pas d'où viennent les objets.
"""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

import oracledb

_TABLE = re.compile(r"^[a-z_]+_raw$")
_TABLE_REJETS = re.compile(r"^[a-z_]+_rejets$")


def new_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"


def store(conn, table: str, source: str, endpoint: str,
          items: list[dict], run_id: str, key: str) -> tuple[int, int]:
    """Insère chaque objet tel quel. Renvoie (insérées, doublons)."""
    if not _TABLE.match(table):
        raise ValueError(f"nom de table inattendu : {table}")
    sql = (
        f"INSERT INTO {table} (source, endpoint, external_id, run_id, payload, payload_hash) "
        "VALUES (:1, :2, :3, :4, :5, :6)"
    )
    inserees = doublons = 0
    with conn.cursor() as cur:
        for item in items:
            external_id = str(item[key])
            raw = json.dumps(item, sort_keys=True)  # hash de l'objet, pas de la réponse
            payload_hash = hashlib.sha256(raw.encode()).hexdigest()
            try:
                cur.execute(sql, [source, endpoint, external_id, run_id, raw, payload_hash])
                inserees += 1
            except oracledb.IntegrityError as e:
                if "ORA-00001" not in str(e):  # autre violation : on ne masque pas
                    raise
                doublons += 1
    conn.commit()  # un seul commit par lot : tout est écrit, ou rien
    return inserees, doublons


def store_rejets(conn, table: str, source: str, rejets: list[tuple[dict, str]],
                 run_id: str, key: str) -> tuple[int, int]:
    """Enregistre les objets refusés avec la raison. Renvoie (enregistrés, déjà connus)."""
    if not _TABLE_REJETS.match(table):
        raise ValueError(f"nom de table inattendu : {table}")
    sql = (
        f"INSERT INTO {table} (source, raison, external_id, run_id, payload, payload_hash) "
        "VALUES (:1, :2, :3, :4, :5, :6)"
    )
    enregistres = connus = 0
    with conn.cursor() as cur:
        for item, raison in rejets:
            external_id = None if item.get(key) is None else str(item[key])
            raw = json.dumps(item, sort_keys=True)
            payload_hash = hashlib.sha256(raw.encode()).hexdigest()
            try:
                cur.execute(sql, [source, raison, external_id, run_id, raw, payload_hash])
                enregistres += 1
            except oracledb.IntegrityError as e:
                if "ORA-00001" not in str(e):
                    raise
                connus += 1
    conn.commit()
    return enregistres, connus
