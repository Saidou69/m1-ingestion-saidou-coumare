# m1-ingestion-saidou-coumare

Dépôt **ingestion** du module M1 Collecte & ingestion : connecteurs Python qui
lisent une source (API, base PostgreSQL) et insèrent les objets, tels quels,
dans le schéma `staging` d'Oracle.

> **Nécessite les migrations du dépôt `m1-db-saidou-coumare` jusqu'à 005**
> (`velib_raw`, `checkpoints`, `commandes_raw`, `github_issues_raw`) et les
> conteneurs `oracle-free`, `m1-postgres` et `m1-minio` (voir le README de m1-db).
> Ce dépôt ne contient aucun `CREATE TABLE`.

## Organisation du code

| Module | Rôle | Ne sait pas |
|--------|------|-------------|
| `ingest/http.py` | appels HTTP : retry avec backoff, pagination par en-tête `Link` | où les objets sont stockés |
| `ingest/store.py` | insertion en staging, empreinte SHA-256, doublons comptés, un commit par lot | d'où viennent les objets |
| `ingest/db.py` | connexion Oracle, lecture et écriture des checkpoints | le contenu des objets |
| `ingest/config.py` | lecture du `.env` | |
| `ingest/velib.py` | connecteur Vélib' (TP 1, non paginé) | |
| `ingest/github_issues.py` | connecteur GitHub issues : pagination, retry, checkpoint | |
| `ingest/commandes.py` | extraction incrémentale de `shop.commandes` (watermark) | |
| `ingest/export_parquet.py` | export d'un jour de `commandes_raw` en Parquet sur MinIO | |

## Installation

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # puis remplir : Oracle, token GitHub, PostgreSQL, MinIO
```

Le token GitHub est un token personnel **sans aucune permission** : il ne sert
qu'à passer de 60 à 5 000 appels par heure.

## Lancer

```bash
python -m ingest.github_issues                     # API GitHub paginée
python -m ingest.commandes                         # extraction incrémentale PostgreSQL
python -m ingest.export_parquet --date 2026-12-14  # export Parquet sur MinIO
python -m ingest.velib                             # connecteur du TP 1
```

## Tests

```bash
python -m pytest -q
```

Sans réseau ni base : les réponses HTTP sont simulées avec `responses`, Oracle
et PostgreSQL sont remplacés par de faux curseurs (`tests/fakes.py`), et
`time.sleep` est neutralisé.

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

---

# Compte rendu TP 2

## 1. Connecteur robuste : API GitHub issues

- **Pourquoi changer d'API :** Vélib' n'est pas paginée (une seule réponse avec
  toutes les stations). L'API GitHub issues pagine par en-tête `Link` et
  expose son quota dans les en-têtes `X-RateLimit-*`.
- **URL de départ :** issues de `psf/requests`, `state=all`, triées par date de
  création croissante, 100 par page. Le tri croissant rend les pages stables :
  une nouvelle issue s'ajoute à la fin, elle ne décale pas les pages déjà lues.
- **Pagination :** GitHub renvoie `Link: <...&after=...>; rel="next"` (un cursor).
  Le connecteur suit `resp.links["next"]["url"]` et s'arrête quand l'en-tête
  ne contient plus de `next` : aucun nombre de pages n'est fixé dans le code.
- **Checkpoint :** après le commit de chaque page, `checkpoints.cursor_value`
  reçoit l'URL de la page suivante. À la fin, il est remis à NULL : le run
  suivant repart du début et récupère les nouveautés.
- **Retry :** erreurs réseau, 429 et 5xx réessayés (5 tentatives, 1 s, 2 s,
  4 s, 8 s + jitter, plafond 60 s, `Retry-After` respecté). Les autres 4xx
  lèvent `PermanentError` avec le message de l'API, sans nouvel essai.

Dans les logs, `page=N` est le compteur de pages traitées **par ce run** ; le
numéro de page de l'API est à la fin de l'URL (`&page=...`).

### Run sans panne (référence)

```
$ python -m ingest.github_issues
16:08:56 INFO    github_issues page=1 objets=100 inserees=100 doublons=0 quota_restant=4999 url=https://api.github.com/repos/psf/requests/issues?state=all&sort=created&direction=asc&per_page=100
16:08:57 INFO    github_issues page=2 objets=100 inserees=100 doublons=0 quota_restant=4998 url=...&page=2
...
16:09:46 INFO    github_issues page=38 objets=100 inserees=100 doublons=0 quota_restant=4962 url=...&page=38
16:09:58 WARNING http tentative=1/5 erreur=ConnectionError nouvel_essai_dans=1.2s
16:10:20 WARNING http tentative=2/5 erreur=ConnectionError nouvel_essai_dans=2.2s
16:10:42 WARNING http tentative=3/5 erreur=ConnectionError nouvel_essai_dans=4.3s
16:11:06 WARNING http tentative=4/5 erreur=ConnectionError nouvel_essai_dans=8.0s
16:11:27 INFO    github_issues page=39 objets=100 inserees=100 doublons=0 quota_restant=4960 url=...&page=39
...
16:12:08 INFO    github_issues page=73 objets=46 inserees=46 doublons=0 quota_restant=4926 url=...&page=73
run 20261214T150855-bc9892b3 : 73 pages, 7246 lus, 7246 insérées, 0 doublons
```

La pagination s'arrête à la page 73 parce que sa réponse ne contient plus de
`rel="next"`. Pendant ce run, une micro-coupure réseau a eu lieu à la page 39 :
le retry a réessayé avec un délai qui double (1,2 s, 2,2 s, 4,3 s, 8,0 s) et
la 5e tentative a réussi. Le run a continué sans intervention.

### Reprise après panne (1.4)

Run suivant (le précédent était allé au bout, le checkpoint était donc revenu à
NULL : départ page 1). Wifi coupé après la page 34, puis laissé coupé :

```
$ python -m ingest.github_issues
16:16:03 INFO    github_issues page=1 objets=100 inserees=0 doublons=100 quota_restant=4925 url=https://api.github.com/repos/psf/requests/issues?state=all&sort=created&direction=asc&per_page=100
...
16:16:45 INFO    github_issues page=34 objets=100 inserees=0 doublons=100 quota_restant=4892 url=...&page=34
16:16:55 WARNING http tentative=1/5 erreur=ReadTimeout nouvel_essai_dans=1.5s
16:16:57 WARNING http tentative=2/5 erreur=ConnectionError nouvel_essai_dans=2.3s
16:16:59 WARNING http tentative=3/5 erreur=ConnectionError nouvel_essai_dans=4.4s
16:17:03 WARNING http tentative=4/5 erreur=ConnectionError nouvel_essai_dans=8.4s
16:17:12 ERROR   http abandon après 5 tentatives : ConnectionError
16:17:12 ERROR   github_issues run 20261214T151601-68741e5d interrompu après 34 pages (ConnectionError). Checkpoint : https://api.github.com/repositories/1362490/issues?state=all&sort=created&direction=asc&per_page=100&after=Y3Vyc29yOnYyOpLPAAABWAPcSLDOCw9XmA%3D%3D&page=35
```

Contenu de `checkpoints` après l'échec : la ligne `github_issues` contient
l'URL de la page 35, la première page **non** commitée (affichée par la ligne
`ERROR` ci-dessus). Les pages 1 à 34 sont commitées et ne seront pas relues.

Wifi rétabli, relance :

```
$ python -m ingest.github_issues
16:22:22 INFO    github_issues reprise depuis le checkpoint : https://api.github.com/repositories/1362490/issues?state=all&sort=created&direction=asc&per_page=100&after=Y3Vyc29yOnYyOpLPAAABWAPcSLDOCw9XmA%3D%3D&page=35
16:22:23 INFO    github_issues page=1 objets=100 inserees=0 doublons=100 quota_restant=4890 url=...&page=35
16:22:25 INFO    github_issues page=2 objets=100 inserees=0 doublons=100 quota_restant=4889 url=...&page=36
...
16:23:24 INFO    github_issues page=39 objets=46 inserees=0 doublons=46 quota_restant=4852 url=...&page=73
run 20261214T152222-0f5575bf : 39 pages, 3846 lus, 0 insérées, 3846 doublons
```

Après cette reprise, `checkpoints` (connexion staging) :

```
CONNECTOR      CURSOR_VALUE                          UPDATED_AT
pg_commandes   2026-12-14T14:56:41.953413+00:00      14/12/26 14:56:42,384622000 GMT
github_issues  (null)                                14/12/26 15:23:24,605218000 GMT
```

Le run est allé au bout : le checkpoint est remis à NULL pour que le prochain
reparte du début.

### Comparaison

| | Pages | Issues lues |
|---|---|---|
| Run avec panne (pages 1 à 34) | 34 | 3 400 |
| Reprise depuis le checkpoint (pages 35 à 73) | 39 | 3 846 |
| **Total panne + reprise** | **73** | **7 246** |
| Run sans panne | 73 | 7 246 |

Même total, sans trou ni doublon :

```sql
SELECT count(*), count(DISTINCT external_id) FROM github_issues_raw;
-- 7246   7246
```

Les deux derniers runs n'insèrent rien (`0 insérées`) : aucune issue n'avait
changé depuis le run de référence, toutes ont été refusées par la contrainte
UNIQUE et comptées en doublons.

## 2. Extraction incrémentale PostgreSQL

Source : `shop.commandes` (conteneur `m1-postgres`). Requête :
`WHERE updated_at > :watermark ORDER BY updated_at, id LIMIT 500`. Après chaque
lot inséré et commité, le checkpoint `pg_commandes` prend le `updated_at` de
la dernière ligne du lot.

```
$ python -m ingest.commandes
run 20261214T145640-5094b691 : 2000 lues, 2000 insérées, 0 doublons

$ python -m ingest.commandes
run 20261214T145641-e8bbd1cf : 0 lues, 0 insérées, 0 doublons

$ docker exec -it m1-postgres psql -U shop -d shop -c "SELECT simulate_activity();"
 20 commandes mises à jour, 5 créées

$ python -m ingest.commandes
run 20261214T145642-98a36de4 : 25 lues, 25 insérées, 0 doublons
```

- Run 1 : 4 lots de 500, le watermark avance jusqu'à la dernière commande.
- Run 2 : 0 lue. Le watermark a tout filtré, la base source n'est pas relue.
- Run 3 : exactement les 25 lignes modifiées depuis (20 mises à jour + 5 créées).
  Chaque commande mise à jour devient une nouvelle ligne de staging : l'ancienne
  version reste, on accumule.

### Une commande supprimée apparaît-elle dans staging ?

```
$ docker exec -it m1-postgres psql -U shop -d shop -c "DELETE FROM commandes WHERE id = 1;"
DELETE 1

$ python -m ingest.commandes
run 20261214T145827-3ae2feae : 0 lues, 0 insérées, 0 doublons
```

**Non.** Le watermark ne lit que les lignes qui existent et dont `updated_at`
a avancé. Une ligne supprimée n'existe plus : aucune requête `SELECT` ne peut
la renvoyer, et le trigger ne se déclenche que sur `UPDATE`. Dans staging, la
commande 1 garde sa dernière version connue, comme si elle existait encore.

Ce qui le permettrait :

- **le CDC** (Debezium sur la réplication logique de PostgreSQL) : chaque
  `DELETE` du journal de transactions devient un événement `"op": "d"` ;
- **la suppression logique** : une colonne `deleted_at` mise à jour au lieu
  d'un vrai `DELETE`, qui fait avancer `updated_at` et passe donc par le watermark ;
- **une comparaison périodique** de la liste complète des `id` source avec
  ceux du staging, coûteuse mais simple.

## 3. Export Parquet sur MinIO

```
$ python -m ingest.export_parquet
fichier   : s3://landing/staging/commandes_raw/dt=2026-12-14/part-20261214T145714-88035557.parquet
lignes    : 2025 relues (2025 exportées)
parquet   : 244 978 octets
csv       : 741 786 octets
rapport   : le CSV est 3.0 fois plus gros

$ python -m ingest.export_parquet
... part-20261214T145716-d39c4178.parquet
```

- Le fichier est visible dans la console MinIO (http://localhost:9001), sous
  `landing/staging/commandes_raw/dt=2026-12-14/`, et relu avec
  `pyarrow.parquet.read_table` : 2025 lignes.
- Relancer l'export ajoute un second fichier (`part-<nouveau run_id>`), il
  n'écrase jamais le premier. Le script refuse d'écrire si la clé existe déjà.
- Le même lot pèse 3 fois moins en Parquet qu'en CSV : stockage en colonnes,
  compression snappy, valeurs répétées (`source`, `endpoint`, `run_id`)
  presque gratuites. Les types sont conservés (`id` entier, `ingested_at`
  timestamp UTC), alors qu'en CSV tout redevient du texte.

## 4. Tests

```
$ python -m pytest -q
.................                                                        [100%]
17 passed in 0.25s
```

Cas couverts : pagination sur deux pages, 429 puis succès (avec `Retry-After`),
erreur réseau puis succès, 400/401/403/404/422 jamais réessayés, abandon après
5 tentatives, backoff qui double et plafonne, doublons comptés dans `store`,
un seul commit par lot, checkpoint écrit après le commit, reprise depuis le
checkpoint, extraction incrémentale par watermark.

Les tests ont trouvé un bug : la taille de lot de `fetch_batch` était figée à
la définition de la fonction (valeur par défaut), corrigé dans
`fix: passer la taille de lot explicitement à fetch_batch`.
