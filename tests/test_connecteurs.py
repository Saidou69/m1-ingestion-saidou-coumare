"""Checkpoint et reprise, avec base, API et source simulées."""
from datetime import datetime, timedelta, timezone

import pytest
import requests
import responses

from ingest import commandes, github_issues
from tests.fakes import FakeCheckpoints, FakeConnection, FakeSource

PAGE1 = "https://api.test/issues?per_page=2"
PAGE2 = "https://api.test/issues?per_page=2&page=2"


def totaux():
    return {"pages": 0, "lus": 0, "inserees": 0, "doublons": 0}


@pytest.fixture
def journal():
    return []


def brancher_checkpoints(monkeypatch, module, journal, valeur=None):
    cp = FakeCheckpoints(journal, valeur)
    monkeypatch.setattr(module, "get_checkpoint", cp.get)
    monkeypatch.setattr(module, "set_checkpoint", cp.set)
    return cp


@responses.activate
def test_checkpoint_ecrit_apres_le_commit_de_chaque_page(monkeypatch, journal):
    responses.get(PAGE1, json=[{"id": 1}, {"id": 2}], headers={"Link": f'<{PAGE2}>; rel="next"'})
    responses.get(PAGE2, json=[{"id": 3}])
    cp = brancher_checkpoints(monkeypatch, github_issues, journal)
    t = github_issues.run(FakeConnection(journal), requests.Session(), PAGE1, "run-1", totaux())
    assert journal == ["commit", f"checkpoint={PAGE2}", "commit", "checkpoint=None"]
    assert t["lus"] == 3 and cp.valeur is None  # fini : le prochain run repart du début


@responses.activate
def test_reprise_depuis_le_checkpoint(monkeypatch, journal):
    responses.get(PAGE2, json=[{"id": 3}])
    brancher_checkpoints(monkeypatch, github_issues, journal, valeur=PAGE2)
    t = github_issues.run(FakeConnection(journal), requests.Session(), PAGE1, "run-2", totaux())
    assert [c.request.url for c in responses.calls] == [PAGE2]  # la page 1 n'est pas relue
    assert t["lus"] == 1


def commande(id_, minutes, statut="payee"):
    base = datetime(2026, 11, 1, tzinfo=timezone.utc)
    return {"id": id_, "client": "client_001", "montant": 10, "statut": statut,
            "created_at": base, "updated_at": base + timedelta(minutes=minutes)}


def test_extraction_incrementale_ne_relit_que_ce_qui_a_change(monkeypatch, journal):
    monkeypatch.setattr(commandes, "BATCH", 2)
    cp = brancher_checkpoints(monkeypatch, commandes, journal)
    conn = FakeConnection(journal)
    lignes = [commande(i, i) for i in range(1, 6)]
    src = FakeSource(lignes)

    assert commandes.run(conn, src, "run-1", "pg")["inserees"] == 5
    assert journal[:2] == ["commit", f"checkpoint={lignes[1]['updated_at'].isoformat()}"]
    assert commandes.run(conn, src, "run-2", "pg")["lues"] == 0  # le watermark filtre tout

    lignes[0] = commande(1, 100, statut="expediee")  # la commande 1 change
    lignes.append(commande(6, 101))  # une commande est créée
    t = commandes.run(conn, src, "run-3", "pg")
    assert (t["lues"], t["inserees"]) == (2, 2)
    assert cp.valeur == lignes[-1]["updated_at"].isoformat()
