"""Transformation integration.velib_mesures -> mart.velib_stations_vides.

Question : quelles stations Vélib' sont le plus souvent vides ?
"""
from ingest.db import connect

TRANSFORMATION = """
MERGE INTO velib_stations_vides c
USING (
    SELECT station_id, code_station, nb_mesures, nb_mesures_vides,
           ROUND(100 * nb_mesures_vides / NULLIF(nb_mesures, 0), 2) AS taux_vide_pct,
           velos_moyens, derniere_mesure
    FROM (
        SELECT station_id,
               MAX(code_station) KEEP (DENSE_RANK LAST ORDER BY mesure_a) AS code_station,
               COUNT(CASE WHEN en_service = 1 THEN 1 END) AS nb_mesures,
               COUNT(CASE WHEN en_service = 1 AND velos_disponibles = 0 THEN 1 END) AS nb_mesures_vides,
               ROUND(AVG(CASE WHEN en_service = 1 THEN velos_disponibles END), 2) AS velos_moyens,
               MAX(mesure_a) AS derniere_mesure
        FROM (
            -- une station fermée n'est pas « vide » : ses mesures ne comptent pas
            SELECT m.*, est_installee * location_ouverte AS en_service
            FROM integration.velib_mesures m
        )
        GROUP BY station_id
    )
) s
ON (c.station_id = s.station_id)
WHEN MATCHED THEN UPDATE SET
    c.code_station = s.code_station,
    c.nb_mesures = s.nb_mesures,
    c.nb_mesures_vides = s.nb_mesures_vides,
    c.taux_vide_pct = s.taux_vide_pct,
    c.velos_moyens = s.velos_moyens,
    c.derniere_mesure = s.derniere_mesure
    -- DECODE considère deux NULL comme égaux : on n'écrit que ce qui a changé
    WHERE DECODE(c.code_station, s.code_station, 0, 1) = 1
       OR c.nb_mesures <> s.nb_mesures
       OR c.nb_mesures_vides <> s.nb_mesures_vides
       OR DECODE(c.velos_moyens, s.velos_moyens, 0, 1) = 1
       OR c.derniere_mesure <> s.derniere_mesure
WHEN NOT MATCHED THEN INSERT (
    station_id, code_station, nb_mesures, nb_mesures_vides, taux_vide_pct, velos_moyens, derniere_mesure
) VALUES (
    s.station_id, s.code_station, s.nb_mesures, s.nb_mesures_vides, s.taux_vide_pct, s.velos_moyens, s.derniere_mesure
)
"""


def repondre() -> int:
    """Recalcule la réponse. Renvoie le nombre de lignes écrites."""
    with connect("MART") as conn, conn.cursor() as cur:
        cur.execute(TRANSFORMATION)
        ecrites = cur.rowcount
        conn.commit()
    return ecrites


def main() -> None:
    ecrites = repondre()
    with connect("MART") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM velib_stations_vides")
        total = cur.fetchone()[0]
    print(f"répondre : {ecrites} lignes écrites, {total} stations au total")


if __name__ == "__main__":
    main()
