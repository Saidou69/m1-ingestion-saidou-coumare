"""Les quatre règles, et l'enregistrement des rejets."""
import json
import time
from pathlib import Path

import pytest

from ingest.regles import trier, verifier
from ingest.store import store_rejets
from tests.fakes import FakeConnection

VALIDE = {"station_id": 36255, "num_bikes_available": 0, "is_installed": 1,
          "is_renting": 0, "is_returning": 1, "last_reported": 1796483143}
FAUSSES = Path(__file__).parent.parent / "exemples" / "fausses_stations.json"


def test_station_valide():
    assert verifier(VALIDE) == []


@pytest.mark.parametrize("champ, valeur", [
    ("station_id", None),
    ("num_bikes_available", -1),
    ("num_bikes_available", "12"),
    ("num_bikes_available", None),
    ("is_renting", 2),
    ("is_installed", None),
    ("last_reported", 0),
    ("last_reported", "2026-12-15"),
    ("last_reported", int(time.time()) + 86400),
])
def test_une_regle_non_respectee_donne_une_raison(champ, valeur):
    raisons = verifier({**VALIDE, champ: valeur})
    assert len(raisons) == 1
    assert champ in raisons[0]


def test_toutes_les_fausses_stations_sont_rejetees():
    valides, rejets = trier([VALIDE] + json.loads(FAUSSES.read_text(encoding="utf-8")))
    assert valides == [VALIDE]
    assert len(rejets) == 5


def test_rejet_sans_identifiant_enregistre_une_seule_fois():
    conn = FakeConnection()
    rejets = [({"num_bikes_available": 5}, "station_id absent")]
    assert store_rejets(conn, "velib_rejets", "velib", rejets, "run-1", "station_id") == (1, 0)
    assert store_rejets(conn, "velib_rejets", "velib", rejets, "run-2", "station_id") == (0, 1)
    assert conn.inserts[0][1:3] == ["station_id absent", None]
