"""Appels HTTP : retry sur les erreurs transitoires, pagination par en-tête Link.

Ne connaît ni la base, ni la forme des objets renvoyés.
"""
import logging
import random
import time
from datetime import datetime

import requests

log = logging.getLogger("http")

RETRYABLE = {429, 500, 502, 503, 504}


class PermanentError(Exception):
    """Erreur définitive (4xx hors 429) : réessayer ne servirait à rien."""


def backoff(attempt: int, base: float = 1.0, cap: float = 60.0) -> float:
    """1, 2, 4, 8... secondes, plafonné, plus un jitter aléatoire."""
    return min(cap, base * 2 ** (attempt - 1)) + random.uniform(0, 0.5)


def get_with_retry(session: requests.Session, url: str, max_attempts: int = 5,
                   base: float = 1.0, cap: float = 60.0, timeout: int = 10) -> requests.Response:
    for attempt in range(1, max_attempts + 1):
        try:
            resp = session.get(url, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt == max_attempts:
                log.error("abandon après %d tentatives : %s", attempt, type(exc).__name__)
                raise
            delay = backoff(attempt, base, cap)
            log.warning("tentative=%d/%d erreur=%s nouvel_essai_dans=%.1fs",
                        attempt, max_attempts, type(exc).__name__, delay)
            time.sleep(delay)
            continue

        if resp.status_code < 400:
            return resp

        if resp.status_code in RETRYABLE:  # transitoire
            if attempt == max_attempts:
                log.error("abandon après %d tentatives : HTTP %d", attempt, resp.status_code)
                resp.raise_for_status()
            retry_after = resp.headers.get("Retry-After")
            delay = float(retry_after) if retry_after else backoff(attempt, base, cap)
            log.warning("tentative=%d/%d http=%d nouvel_essai_dans=%.1fs",
                        attempt, max_attempts, resp.status_code, delay)
            time.sleep(delay)
            continue

        # Définitif : inutile d'insister. GitHub signale un quota épuisé par un 403.
        if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
            reset = datetime.fromtimestamp(int(resp.headers.get("X-RateLimit-Reset", "0")))
            raise PermanentError(f"quota épuisé sur {url}, réinitialisé à {reset:%H:%M}")
        raise PermanentError(f"HTTP {resp.status_code} sur {url} : {resp.text[:300]}")


def fetch_pages(session: requests.Session, url: str):
    """Suit l'en-tête Link jusqu'à ce que l'API n'indique plus de page suivante.

    Produit (url de la page, objets, url suivante ou None, quota restant).
    """
    while url:
        resp = get_with_retry(session, url)
        next_url = resp.links.get("next", {}).get("url")
        yield url, resp.json(), next_url, resp.headers.get("X-RateLimit-Remaining")
        url = next_url


def get_json(url: str, timeout: int = 10):
    return get_with_retry(requests.Session(), url, timeout=timeout).json()
