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
