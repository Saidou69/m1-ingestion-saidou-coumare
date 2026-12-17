"""Les étapes du pipeline, sans Airflow, sans réseau et sans base."""
import json
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from ingest import pipeline, regles
from tests.fakes import FakeConnection

START = datetime(2026, 11, 5, tzinfo=timezone.utc)
END = datetime(2026, 11, 6, tzinfo=timezone.utc)
VALIDE = {"id": 1, "client": "client_001", "montant": "12.50", "statut": "payee",
          "created_at": "2026-11-05T08:00:00+00:00", "updated_at": "2026-11-05T09:00:00+00:00"}


@pytest.mark.parametrize("champ, valeur, raison", [
    ("id", None, "id absent"),
    ("montant", "-1.00", "montant"),
    ("montant", "douze", "montant"),
    ("statut", "perdue", "statut"),
    ("updated_at", "2026-11-05T07:00:00+00:00", "dates"),
    ("updated_at", None, "dates"),
])
def test_une_commande_invalide_donne_une_raison(champ, valeur, raison):
    assert regles.verifier(VALIDE, regles.REGLES_COMMANDES) == []
    raisons = regles.verifier({**VALIDE, champ: valeur}, regles.REGLES_COMMANDES)
    assert len(raisons) == 1 and raison in raisons[0]


def test_extraire_valider_charger(monkeypatch, tmp_path):
    recu = []

    def fausse_extraction(start, end):
        recu.append((start, end))
        return [VALIDE, {**VALIDE, "id": 2, "montant": "-5"}]

    source = replace(pipeline.SOURCES["commandes"], extraire=fausse_extraction, endpoint=lambda: "pg")
    monkeypatch.setitem(pipeline.SOURCES, "commandes", source)
    conn = FakeConnection()
    monkeypatch.setattr(pipeline, "connect", lambda: nullcontext(conn))

    extrait = pipeline.extraire("commandes", START, END, tmp_path)
    assert recu == [(START, END)]               # la période reçue, pas l'heure courante
    assert "2026-11-05" in extrait["brut"]      # un dossier par jour traité
    assert len(json.dumps(extrait)) < 500       # un chemin et un compteur, pas les données

    valide = pipeline.valider(extrait)
    assert pipeline.charger(valide, "run-1") == {"lues": 2, "inserees": 1, "doublons": 0, "rejetees": 1}
    assert pipeline.charger(valide, "run-2")["inserees"] == 0  # relancer n'ajoute rien
