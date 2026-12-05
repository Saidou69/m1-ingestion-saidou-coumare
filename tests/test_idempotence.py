"""store() appelé deux fois avec le même objet n'insère qu'une ligne.

Nécessite Oracle démarré et un .env valide (schéma staging).
"""
import uuid

import pytest

from ingest import velib
from ingest.db import connect


@pytest.fixture
def station():
    item = {"station_id": f"test-{uuid.uuid4().hex}", "num_bikes_available": 3}
    yield item
    with connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM velib_raw WHERE external_id = :1", [item["station_id"]])
        conn.commit()


def test_meme_objet_une_seule_ligne(station):
    assert velib.store([station], "test-run-1") == (1, 0)
    assert velib.store([station], "test-run-2") == (0, 1)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM velib_raw WHERE external_id = :1", [station["station_id"]])
        assert cur.fetchone()[0] == 1
