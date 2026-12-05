# m1-ingestion-saidou-coumare

Dépôt **ingestion** du module M1 Collecte & ingestion : scripts Python qui
appellent une API et insèrent ses réponses, telles quelles, dans `staging`.

> **Nécessite les migrations du dépôt `m1-db-saidou-coumare` jusqu'à 002**
> (table `staging.velib_raw`). Ce dépôt ne contient aucun `CREATE TABLE`.

## Installation

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # puis remplir les identifiants du schéma staging
```

## Lancer

```bash
python -m ingest.velib
```

Tests (Oracle doit tourner) : `python -m pytest`

---

# Compte rendu TP 1

**Nom :** Saïdou Coumaré

## API choisie : Vélib' Métropole (état des stations)

- **URL :** https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/station_status.json
- **Où est la liste :** sous la clé `data.stations` (la racine contient aussi `lastUpdatedOther` et `ttl`).
- **Champ identifiant :** `station_id` (numérique, converti en texte pour `external_id`).

## Commandes

- Squelette : dépôt `m1-db-saidou-coumare`, `migrations/002_staging_velib_raw.sql`
  exécuté depuis la connexion `oracle-free-staging` (F5 dans SQL Developer).
- Ingestion : `python -m ingest.velib`

## Frontières du schéma (partie 2.3)

| Connexion | Requête | Résultat obtenu |
|-----------|---------|-----------------|
| oracle-free-staging | `SELECT count(*) FROM velib_raw;` | _à coller_ |
| oracle-free-admin | `SELECT count(*) FROM staging.velib_raw;` | _à coller_ |
| oracle-free-integration | `SELECT count(*) FROM staging.velib_raw;` | _à coller (ORA-00942 attendu)_ |

## Trois lancements successifs

```
_à coller : sortie des 3 lancements_
```

```sql
SELECT run_id, count(*) AS lignes, min(ingested_at) AS debut
FROM velib_raw GROUP BY run_id ORDER BY debut;
```

```
_à coller : résultat_
```

Remarque : l'API Vélib' est rafraîchie en continu (`last_reported`, nombre de
vélos). Entre deux lancements, quelques stations peuvent avoir changé : elles
entrent à nouveau (même `external_id`, hash différent). C'est voulu, le staging
accumule ; les stations inchangées sont comptées en doublons.

Extraction d'un champ du JSON :

```sql
SELECT external_id,
       json_value(payload, '$.num_bikes_available') AS velos,
       ingested_at
FROM velib_raw
WHERE run_id = '<premier run_id>'
FETCH FIRST 10 ROWS ONLY;
```

## Panne (partie 3.2)

- **Le script a-t-il planté ?** _à remplir_ (attendu : oui, `requests` lève une
  exception de connexion dans `fetch()`, avant toute connexion à la base).
- **Qu'y a-t-il dans la base pour ce run_id ?** _à remplir_ (attendu : rien,
  `store()` n'est jamais appelé ; et si la panne survenait pendant `store()`,
  le commit unique en fin de boucle garantit qu'aucune ligne partielle n'est écrite).
- **Que faire demain matin ?** _à remplir_ (lire la trace, vérifier réseau /
  disponibilité de l'API, relancer : grâce à la contrainte UNIQUE la relance est
  sans risque).
