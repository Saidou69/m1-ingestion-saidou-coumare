"""Transformation integration.commandes -> mart.ventes_jour.

Question : combien a-t-on vendu chaque jour ?
"""
from ingest.db import connect

TRANSFORMATION = """
MERGE INTO ventes_jour c
USING (
    SELECT TRUNC(creee_le) AS jour,
           COUNT(*) AS nb_commandes,
           COUNT(CASE WHEN statut IN ('payee', 'expediee', 'livree') THEN 1 END) AS nb_vendues,
           SUM(CASE WHEN statut IN ('payee', 'expediee', 'livree') THEN montant ELSE 0 END) AS chiffre_affaires
    FROM integration.commandes
    GROUP BY TRUNC(creee_le)
) s
ON (c.jour = s.jour)
WHEN MATCHED THEN UPDATE SET
    c.nb_commandes = s.nb_commandes,
    c.nb_vendues = s.nb_vendues,
    c.chiffre_affaires = s.chiffre_affaires
    WHERE c.nb_commandes <> s.nb_commandes
       OR c.nb_vendues <> s.nb_vendues
       OR c.chiffre_affaires <> s.chiffre_affaires
WHEN NOT MATCHED THEN INSERT (jour, nb_commandes, nb_vendues, chiffre_affaires)
VALUES (s.jour, s.nb_commandes, s.nb_vendues, s.chiffre_affaires)
"""


def repondre() -> int:
    """Recalcule la réponse. Renvoie le nombre de lignes écrites."""
    with connect("MART") as conn, conn.cursor() as cur:
        cur.execute(TRANSFORMATION)
        ecrites = cur.rowcount
        conn.commit()
    return ecrites


if __name__ == "__main__":
    print(f"répondre : {repondre()} lignes écrites")
