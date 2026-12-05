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

| Connexion | Requête | Résultat obtenu | Pourquoi |
|-----------|---------|-----------------|----------|
| oracle-free-staging | `SELECT count(*) FROM velib_raw;` | `COUNT(*) = 0` | La table appartient à staging |
| oracle-free-admin | `SELECT count(*) FROM staging.velib_raw;` | `COUNT(*) = 0` | L'administrateur voit tous les schémas |
| oracle-free-integration | `SELECT count(*) FROM staging.velib_raw;` | `ORA-00942: Table ou vue "STAGING"."VELIB_RAW" inexistante` | La table existe, mais integration n'a aucun droit dessus |

## Trois lancements successifs

```
$ python -m ingest.velib
run 20261205T153755-b83c3bf7 : 1525 insérées, 0 doublons
$ python -m ingest.velib
run 20261205T153756-c186fba0 : 0 insérées, 1525 doublons
$ python -m ingest.velib
run 20261205T153800-d707c8d9 : 119 insérées, 1406 doublons
```

```sql
SELECT run_id, count(*) AS lignes, min(ingested_at) AS debut
FROM velib_raw GROUP BY run_id ORDER BY debut;
```

```
RUN_ID                     LIGNES  DEBUT
-------------------------  ------  --------------------------
20261205T153755-b83c3bf7     1525  2026-12-05 15:37:55 +00:00
20261205T153800-d707c8d9      119  2026-12-05 15:38:01 +00:00
```

Le 2e lancement n'apparaît pas : ses 1525 stations étaient toutes déjà en base
avec le même contenu, il n'a inséré aucune ligne. Au total : 1644 lignes,
1525 `external_id` distincts, aucun `external_id` vide.

Pourquoi 119 lignes au 3e lancement : l'API Vélib' est rafraîchie en continu (`last_reported`, nombre de
vélos). Entre deux lancements, quelques stations peuvent avoir changé : elles
entrent à nouveau (même `external_id`, hash différent). C'est voulu, le staging
accumule ; les stations inchangées sont comptées en doublons.

Extraction d'un champ du JSON :

```sql
SELECT external_id,
       json_value(payload, '$.num_bikes_available') AS velos,
       ingested_at
FROM velib_raw
WHERE run_id = '20261205T153755-b83c3bf7'
FETCH FIRST 10 ROWS ONLY;
```

```
EXTERNAL_ID   VELOS  INGESTED_AT
-----------   -----  -------------------
213688169         0  2026-12-05 15:37:55
19179944124      18  2026-12-05 15:37:55
18795078746      12  2026-12-05 15:37:55
36255             1  2026-12-05 15:37:55
251039991         0  2026-12-05 15:37:55
85002689         12  2026-12-05 15:37:55
2515829865       13  2026-12-05 15:37:55
516709288         2  2026-12-05 15:37:55
37874517         14  2026-12-05 15:37:55
210565680        12  2026-12-05 15:37:55
```

## Panne (partie 3.2)

Test : wifi coupé, puis `python -m ingest.velib`. Fin de la trace obtenue :

```
  File ".../ingest/velib.py", line 61, in <module>
    inserees, doublons = store(fetch(), run_id)
  File ".../ingest/velib.py", line 30, in fetch
    resp = requests.get(URL, timeout=10)
  ...
requests.exceptions.ConnectionError: HTTPSConnectionPool(host='velib-metropole-opendata.smovengo.cloud', port=443): Max retries exceeded with url: /opendata/Velib_Metropole/station_status.json (Caused by NameResolutionError("HTTPSConnection(host='velib-metropole-opendata.smovengo.cloud', port=443): Failed to resolve 'velib-metropole-opendata.smovengo.cloud' ([Errno -3] Temporary failure in name resolution)"))
```

- **Le script a-t-il planté ?** Oui. Sans réseau, le nom de domaine de l'API
  ne peut pas être résolu (DNS) : `requests.get()` lève une `ConnectionError`
  dans `fetch()`. L'exception n'est pas attrapée, le script s'arrête avec une
  trace et n'affiche pas la ligne `run … : N insérées, M doublons`.
- **Qu'y a-t-il dans la base pour ce run_id ?** Rien. `store()` n'a jamais été
  appelé, le script ne s'est même pas connecté à Oracle. Après la panne, la
  table contient toujours 1644 lignes et 2 `run_id` : aucun run partiel.
  Si la panne était survenue pendant `store()`, le commit unique en fin de
  boucle aurait aussi évité une écriture partielle.
- **Que faire demain matin ?** Lire la dernière ligne de la trace : c'est une
  erreur réseau / DNS (`Failed to resolve`), pas un bug du code ni de la base.
  Vérifier la connexion de la machine et que l'API répond (ouvrir l'URL dans
  un navigateur), puis relancer le script. La relance est sans risque grâce à
  la contrainte UNIQUE : les stations inchangées seront comptées en doublons.

Relance après avoir rétabli le réseau (environ 10 minutes plus tard) :

```
$ python -m ingest.velib
run 20261205T154743-507f779d : 842 insérées, 683 doublons
```

842 + 683 = 1525 : toutes les stations ont bien été traitées. Le nombre de
lignes nouvelles est plus élevé qu'au 3e lancement car environ 10 minutes se
sont écoulées : plus de stations ont changé d'état (vélos empruntés ou rendus).
Les 683 stations inchangées n'ont pas été réinsérées.
