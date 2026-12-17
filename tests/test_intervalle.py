"""Chaque connecteur demande à sa source la période reçue, jamais « maintenant »."""
from datetime import datetime, timezone

import requests
import responses

from ingest import commandes, github_issues, velib

START = datetime(2026, 11, 5, tzinfo=timezone.utc)
END = datetime(2026, 11, 6, tzinfo=timezone.utc)


class SourceEspion:
    """Fausse base PostgreSQL : retient la requête et les dates qu'on lui envoie."""

    def cursor(self, row_factory=None):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params):
        self.query, self.params = query, params

    def fetchall(self):
        return []


def test_postgresql_recoit_la_periode():
    src = SourceEspion()
    commandes.fetch_between(src, START, END)
    assert src.params == {"start": START, "end": END}
    assert "updated_at >= %(start)s" in src.query  # minuit du premier jour est inclus
    assert "updated_at < %(end)s" in src.query     # minuit du lendemain est exclu


@responses.activate
def test_github_recoit_le_debut_et_la_fin_est_filtree():
    responses.get("https://api.test/issues", json=[
        {"id": 1, "updated_at": "2026-11-05T23:59:59Z"},
        {"id": 2, "updated_at": "2026-11-06T00:00:00Z"},
    ])
    issues = github_issues.fetch_between(
        requests.Session(), "https://api.test/issues?state=all", START, END)
    assert responses.calls[0].request.params["since"] == "2026-11-05T00:00:00Z"
    assert [i["id"] for i in issues] == [1]


def test_velib_ne_garde_que_les_mesures_de_la_periode(monkeypatch):
    stations = [
        {"station_id": 1, "last_reported": int(START.timestamp()) - 1},
        {"station_id": 2, "last_reported": int(START.timestamp())},
        {"station_id": 3, "last_reported": int(END.timestamp())},
        {"station_id": 4, "last_reported": None},  # laissée aux règles de qualité
    ]
    monkeypatch.setattr(velib, "fetch", lambda url: stations)
    assert [s["station_id"] for s in velib.fetch_between("url", START, END)] == [2, 4]
