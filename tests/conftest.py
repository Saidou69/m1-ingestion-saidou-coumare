import pytest

from ingest import http


@pytest.fixture(autouse=True)
def pauses(monkeypatch):
    """Remplace time.sleep : les tests du backoff ne doivent pas attendre."""
    attentes = []
    monkeypatch.setattr(http.time, "sleep", attentes.append)
    return attentes
