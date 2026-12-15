"""Connexion Oracle (schéma staging) et checkpoints des connecteurs."""
import oracledb

from ingest import config


def connect() -> oracledb.Connection:
    return oracledb.connect(
        user=config.get("DB_USER"),
        password=config.get("DB_PASSWORD"),
        dsn=config.get("DB_DSN"),
    )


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
