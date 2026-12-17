"""Connexions Oracle (une par schéma) et checkpoints des connecteurs."""
from datetime import datetime, timezone

import oracledb

from ingest import config


def connect(prefixe: str = "DB") -> oracledb.Connection:
    """DB = staging, INTEGRATION ou MART : préfixe des variables du .env."""
    return oracledb.connect(
        user=config.get(f"{prefixe}_USER"),
        password=config.get(f"{prefixe}_PASSWORD"),
        dsn=config.get("DB_DSN"),
    )


def bornes(start: datetime | None, end: datetime | None) -> dict:
    """Période à transformer, en UTC sans fuseau comme dans integration. None : pas de limite."""
    def utc(instant, defaut):
        return instant.astimezone(timezone.utc).replace(tzinfo=None) if instant else defaut

    return {"debut": utc(start, datetime(1970, 1, 1)), "fin": utc(end, datetime(9999, 1, 1))}


def get_checkpoint(conn, connector: str) -> str | None:
    """Où reprendre. None : pas de checkpoint, on part du début."""
    with conn.cursor() as cur:
        cur.execute("SELECT cursor_value FROM checkpoints WHERE connector = :1", [connector])
        row = cur.fetchone()
    return row[0] if row else None


def set_checkpoint(conn, connector: str, value: str | None) -> None:
    """À appeler APRÈS le commit des données que ce checkpoint représente."""
    with conn.cursor() as cur:
        cur.execute(
            """
            MERGE INTO checkpoints c
            USING (SELECT :1 AS connector, :2 AS cursor_value FROM dual) s
            ON (c.connector = s.connector)
            WHEN MATCHED THEN
                UPDATE SET c.cursor_value = s.cursor_value, c.updated_at = SYSTIMESTAMP
            WHEN NOT MATCHED THEN
                INSERT (connector, cursor_value) VALUES (s.connector, s.cursor_value)
            """,
            [connector, value],
        )
    conn.commit()
