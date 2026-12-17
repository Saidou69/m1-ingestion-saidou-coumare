"""Transformation staging.commandes_raw -> integration.commandes.

Clé métier : commande_id. Le staging garde toutes les versions d'une commande,
integration ne garde que la plus récente selon updated_at.
"""
from datetime import datetime

from ingest.db import bornes, connect

SELECTION = """
    SELECT commande_id, client, montant, statut, creee_le, modifiee_le, staging_id
    FROM (
        SELECT v.*,
               ROW_NUMBER() OVER (PARTITION BY commande_id
                                  ORDER BY modifiee_le DESC, staging_id DESC) AS rang
        FROM (
            SELECT r.id AS staging_id, j.commande_id, j.client, j.statut,
                   TO_NUMBER(j.montant, '9999999990.99', 'NLS_NUMERIC_CHARACTERS=''.,''') AS montant,
                   SYS_EXTRACT_UTC(j.created_at) AS creee_le,
                   SYS_EXTRACT_UTC(j.updated_at) AS modifiee_le
            FROM staging.commandes_raw r,
                 JSON_TABLE(r.payload, '$' COLUMNS (
                     commande_id  NUMBER                    PATH '$.id',
                     client       VARCHAR2(100)             PATH '$.client',
                     montant      VARCHAR2(20)              PATH '$.montant',
                     statut       VARCHAR2(20)              PATH '$.statut',
                     created_at   TIMESTAMP WITH TIME ZONE  PATH '$.created_at',
                     updated_at   TIMESTAMP WITH TIME ZONE  PATH '$.updated_at'
                 )) j
        ) v
        WHERE modifiee_le >= :debut AND modifiee_le < :fin
    )
    WHERE rang = 1
"""

# Une version plus ancienne n'écrase jamais une plus récente : on peut rejouer les
# jours dans n'importe quel ordre, le résultat est le même.
TRANSFORMATION = f"""
MERGE INTO commandes c
USING ({SELECTION}) s
ON (c.commande_id = s.commande_id)
WHEN MATCHED THEN UPDATE SET
    c.client = s.client,
    c.montant = s.montant,
    c.statut = s.statut,
    c.creee_le = s.creee_le,
    c.modifiee_le = s.modifiee_le,
    c.staging_id = s.staging_id
    WHERE s.modifiee_le > c.modifiee_le
WHEN NOT MATCHED THEN INSERT (
    commande_id, client, montant, statut, creee_le, modifiee_le, staging_id
) VALUES (
    s.commande_id, s.client, s.montant, s.statut, s.creee_le, s.modifiee_le, s.staging_id
)
"""

RESTE = f"""
SELECT count(*) FROM ({SELECTION}) s
LEFT JOIN commandes c ON c.commande_id = s.commande_id
WHERE c.commande_id IS NULL OR s.modifiee_le > c.modifiee_le
"""


def reste(start: datetime | None = None, end: datetime | None = None) -> int:
    """Nombre de commandes de la période présentes en staging et pas encore rangées."""
    with connect("INTEGRATION") as conn, conn.cursor() as cur:
        cur.execute(RESTE, bornes(start, end))
        return cur.fetchone()[0]


def ranger(start: datetime | None = None, end: datetime | None = None) -> int:
    """Range les commandes modifiées dans la période. Renvoie le nombre de lignes écrites."""
    with connect("INTEGRATION") as conn, conn.cursor() as cur:
        cur.execute(TRANSFORMATION, bornes(start, end))
        ecrites = cur.rowcount
        conn.commit()
    return ecrites


if __name__ == "__main__":
    print(f"ranger : {ranger()} lignes écrites")
