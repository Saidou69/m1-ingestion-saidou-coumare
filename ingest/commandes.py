"""Extraction incrémentale shop.commandes (PostgreSQL) -> staging.commandes_raw.

Watermark sur updated_at : on ne lit que ce qui a changé depuis le dernier run,
par lots de 500, et le watermark est écrit après le commit de chaque lot.
Chaque version d'une commande devient une ligne de staging.
"""
import logging
from datetime import datetime
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

from ingest import config
from ingest.db import connect, get_checkpoint, set_checkpoint
from ingest.logs import setup_logging
from ingest.store import new_run_id, store

SOURCE = "shop.commandes"
CONNECTOR = "pg_commandes"
TABLE = "commandes_raw"
BATCH = 500
DEBUT = "1970-01-01T00:00:00+00:00"

QUERY = """
    SELECT id, client, montant, statut, created_at, updated_at
    FROM commandes
    WHERE updated_at > %(watermark)s::timestamptz
    ORDER BY updated_at, id
    LIMIT %(limit)s
"""

# Même lecture, mais pour une période donnée : c'est ce qu'appelle l'orchestrateur.
QUERY_INTERVALLE = """
    SELECT id, client, montant, statut, created_at, updated_at
    FROM commandes
    WHERE updated_at >= %(start)s
      AND updated_at < %(end)s
    ORDER BY updated_at, id
"""

log = logging.getLogger("commandes")


def connect_source() -> psycopg.Connection:
    return psycopg.connect(
        host=config.get("PG_HOST"),
        port=config.get("PG_PORT"),
        dbname=config.get("PG_DB"),
        user=config.get("PG_USER"),
        password=config.get("PG_PASSWORD"),
        autocommit=True,  # lecture seule : pas de transaction laissée ouverte sur la source
    )


def to_item(row: dict) -> dict:
    """Types PostgreSQL -> types JSON (dates en ISO 8601, montants en texte exact)."""
    item = {}
    for name, value in row.items():
        if isinstance(value, datetime):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = str(value)
        item[name] = value
    return item


def fetch_batch(src, watermark: str, limit: int) -> list[dict]:
    with src.cursor(row_factory=dict_row) as cur:
        cur.execute(QUERY, {"watermark": watermark, "limit": limit})
        return [to_item(row) for row in cur.fetchall()]


def fetch_between(src, start: datetime, end: datetime) -> list[dict]:
    """Commandes modifiées dans [start, end[ : la période est donnée, jamais calculée ici."""
    with src.cursor(row_factory=dict_row) as cur:
        cur.execute(QUERY_INTERVALLE, {"start": start, "end": end})
        return [to_item(row) for row in cur.fetchall()]


def endpoint() -> str:
    """Base et table lues, sans mot de passe."""
    return f"postgresql://{config.get('PG_HOST')}:{config.get('PG_PORT')}/{config.get('PG_DB')}/commandes"


def run(conn, src, run_id: str, endpoint: str) -> dict:
    watermark = get_checkpoint(conn, CONNECTOR) or DEBUT
    log.info("watermark de départ : %s", watermark)
    totaux = {"lots": 0, "lues": 0, "inserees": 0, "doublons": 0}
    while True:
        items = fetch_batch(src, watermark, BATCH)
        if not items:
            break
        inserees, doublons = store(conn, TABLE, SOURCE, endpoint, items, run_id, "id")
        watermark = items[-1]["updated_at"]
        set_checkpoint(conn, CONNECTOR, watermark)  # après le commit du lot
        totaux["lots"] += 1
        totaux["lues"] += len(items)
        totaux["inserees"] += inserees
        totaux["doublons"] += doublons
        log.info("lot=%d lues=%d inserees=%d doublons=%d watermark=%s",
                 totaux["lots"], len(items), inserees, doublons, watermark)
    return totaux


def main() -> None:
    setup_logging()
    run_id = new_run_id()
    with connect() as conn, connect_source() as src:
        t = run(conn, src, run_id, endpoint())
    print(f"run {run_id} : {t['lues']} lues, {t['inserees']} insérées, {t['doublons']} doublons")


if __name__ == "__main__":
    main()
