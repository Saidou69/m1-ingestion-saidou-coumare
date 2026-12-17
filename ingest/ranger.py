"""Transformation staging.velib_raw -> integration.velib_mesures.

Clé métier : (station_id, mesure_a). Si le staging contient plusieurs versions
d'une même clé, seule la dernière arrivée est gardée.
"""
from datetime import datetime

from ingest.db import bornes, connect

SELECTION = """
    SELECT station_id, mesure_a, code_station, velos_disponibles, velos_mecaniques,
           velos_electriques, bornes_libres, est_installee, location_ouverte,
           retour_ouvert, staging_id
    FROM (
        SELECT v.*,
               ROW_NUMBER() OVER (PARTITION BY station_id, mesure_a
                                  ORDER BY ingested_at DESC, staging_id DESC) AS rang
        FROM (
            SELECT r.id AS staging_id,
                   r.ingested_at,
                   j.station_id,
                   CAST(TIMESTAMP '1970-01-01 00:00:00'
                        + NUMTODSINTERVAL(j.last_reported, 'SECOND') AS TIMESTAMP(0)) AS mesure_a,
                   j.code_station, j.velos_disponibles, j.velos_mecaniques, j.velos_electriques,
                   j.bornes_libres, j.est_installee, j.location_ouverte, j.retour_ouvert
            FROM staging.velib_raw r,
                 JSON_TABLE(r.payload, '$' COLUMNS (
                     station_id         NUMBER        PATH '$.station_id',
                     last_reported      NUMBER        PATH '$.last_reported',
                     code_station       VARCHAR2(20)  PATH '$.stationCode',
                     velos_disponibles  NUMBER        PATH '$.num_bikes_available',
                     velos_mecaniques   NUMBER        PATH '$.num_bikes_available_types[*].mechanical',
                     velos_electriques  NUMBER        PATH '$.num_bikes_available_types[*].ebike',
                     bornes_libres      NUMBER        PATH '$.num_docks_available',
                     est_installee      NUMBER        PATH '$.is_installed',
                     location_ouverte   NUMBER        PATH '$.is_renting',
                     retour_ouvert      NUMBER        PATH '$.is_returning'
                 )) j
        ) v
    )
    WHERE rang = 1
      AND mesure_a >= :debut AND mesure_a < :fin
"""

TRANSFORMATION = f"""
MERGE INTO velib_mesures c
USING ({SELECTION}) s
ON (c.station_id = s.station_id AND c.mesure_a = s.mesure_a)
WHEN MATCHED THEN UPDATE SET
    c.code_station = s.code_station,
    c.velos_disponibles = s.velos_disponibles,
    c.velos_mecaniques = s.velos_mecaniques,
    c.velos_electriques = s.velos_electriques,
    c.bornes_libres = s.bornes_libres,
    c.est_installee = s.est_installee,
    c.location_ouverte = s.location_ouverte,
    c.retour_ouvert = s.retour_ouvert,
    c.staging_id = s.staging_id
    -- on n'écrit que si la version retenue a changé : un second lancement touche 0 ligne
    WHERE c.staging_id <> s.staging_id
WHEN NOT MATCHED THEN INSERT (
    station_id, mesure_a, code_station, velos_disponibles, velos_mecaniques,
    velos_electriques, bornes_libres, est_installee, location_ouverte, retour_ouvert, staging_id
) VALUES (
    s.station_id, s.mesure_a, s.code_station, s.velos_disponibles, s.velos_mecaniques,
    s.velos_electriques, s.bornes_libres, s.est_installee, s.location_ouverte, s.retour_ouvert, s.staging_id
)
"""


RESTE = f"""
SELECT count(*) FROM ({SELECTION}) s
LEFT JOIN velib_mesures c ON c.station_id = s.station_id AND c.mesure_a = s.mesure_a
WHERE c.staging_id IS NULL OR c.staging_id <> s.staging_id
"""


def reste(start: datetime | None = None, end: datetime | None = None) -> int:
    """Nombre de mesures de la période présentes en staging et pas encore rangées."""
    with connect("INTEGRATION") as conn, conn.cursor() as cur:
        cur.execute(RESTE, bornes(start, end))
        return cur.fetchone()[0]


def ranger(start: datetime | None = None, end: datetime | None = None) -> int:
    """Range les mesures de la période. Renvoie le nombre de lignes écrites."""
    with connect("INTEGRATION") as conn, conn.cursor() as cur:
        cur.execute(TRANSFORMATION, bornes(start, end))
        ecrites = cur.rowcount
        conn.commit()
    return ecrites


def main() -> None:
    ecrites = ranger()
    with connect("INTEGRATION") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM velib_mesures")
        total = cur.fetchone()[0]
    print(f"ranger : {ecrites} lignes écrites, {total} mesures au total")


if __name__ == "__main__":
    main()
