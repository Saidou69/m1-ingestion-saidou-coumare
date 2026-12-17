"""Connecteur GitHub issues -> staging.github_issues_raw.

Pagination par en-tête Link, retry sur les erreurs transitoires, checkpoint
écrit après chaque page commitée pour reprendre après une panne.
"""
import logging
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from ingest import config
from ingest.db import connect, get_checkpoint, set_checkpoint
from ingest.http import fetch_pages
from ingest.logs import setup_logging
from ingest.store import new_run_id, store

SOURCE = "github-issues"
CONNECTOR = "github_issues"
TABLE = "github_issues_raw"

log = logging.getLogger("github_issues")


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers["Accept"] = "application/vnd.github+json"
    session.headers["X-GitHub-Api-Version"] = "2022-11-28"
    token = config.get("GITHUB_TOKEN", "")
    if token:  # dans l'en-tête, jamais dans l'URL stockée en staging
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def fetch_between(session, url: str, start: datetime, end: datetime) -> list[dict]:
    """Issues modifiées dans [start, end[. L'API filtre le début (since), nous la fin."""
    since = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fin = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    separateur = "&" if "?" in url else "?"
    issues = []
    for _, items, _, _ in fetch_pages(session, f"{url}{separateur}since={quote(since)}"):
        issues += [i for i in items if i["updated_at"] < fin]  # même format : comparables en texte
    return issues


def run(conn, session, start_url: str, run_id: str, totaux: dict) -> dict:
    checkpoint = get_checkpoint(conn, CONNECTOR)
    if checkpoint:
        log.info("reprise depuis le checkpoint : %s", checkpoint)
    for url, items, next_url, quota in fetch_pages(session, checkpoint or start_url):
        inserees, doublons = store(conn, TABLE, SOURCE, url, items, run_id, "id")
        # Après le commit de la page. None = tout est passé : le prochain run repart du début.
        set_checkpoint(conn, CONNECTOR, next_url)
        totaux["pages"] += 1
        totaux["lus"] += len(items)
        totaux["inserees"] += inserees
        totaux["doublons"] += doublons
        log.info("page=%d objets=%d inserees=%d doublons=%d quota_restant=%s url=%s",
                 totaux["pages"], len(items), inserees, doublons, quota, url)
    return totaux


def main() -> None:
    setup_logging()
    run_id = new_run_id()
    totaux = {"pages": 0, "lus": 0, "inserees": 0, "doublons": 0}
    with connect() as conn:
        try:
            run(conn, make_session(), config.get("GITHUB_ISSUES_URL"), run_id, totaux)
        except Exception as exc:
            log.error("run %s interrompu après %d pages (%s). Checkpoint : %s",
                      run_id, totaux["pages"], type(exc).__name__,
                      get_checkpoint(conn, CONNECTOR))
            raise SystemExit(1)
    print(f"run {run_id} : {totaux['pages']} pages, {totaux['lus']} lus, "
          f"{totaux['inserees']} insérées, {totaux['doublons']} doublons")


if __name__ == "__main__":
    main()
