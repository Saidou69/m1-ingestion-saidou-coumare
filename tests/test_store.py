"""store() avec un faux curseur : doublons comptés, un seul commit par lot."""
from ingest.store import store
from tests.fakes import FakeConnection

ITEMS = [{"id": 1, "etat": "ouvert"}, {"id": 2, "etat": "ouvert"}]


def test_doublons_comptes_et_non_inseres():
    conn = FakeConnection()
    assert store(conn, "github_issues_raw", "src", "url", ITEMS, "run-1", "id") == (2, 0)
    assert store(conn, "github_issues_raw", "src", "url", ITEMS, "run-2", "id") == (0, 2)
    assert len(conn.inserts) == 2


def test_meme_objet_contenu_different_entre_a_nouveau():
    conn = FakeConnection()
    store(conn, "github_issues_raw", "src", "url", [{"id": 1, "etat": "ouvert"}], "run-1", "id")
    assert store(conn, "github_issues_raw", "src", "url", [{"id": 1, "etat": "ferme"}], "run-2", "id") == (1, 0)


def test_un_seul_commit_par_lot():
    conn = FakeConnection()
    store(conn, "github_issues_raw", "src", "url", ITEMS * 3, "run-1", "id")
    assert conn.commits == 1


def test_external_id_est_l_identifiant_de_l_objet():
    conn = FakeConnection()
    store(conn, "velib_raw", "velib", "url", [{"station_id": 213688169}], "run-1", "station_id")
    assert conn.inserts[0][2] == "213688169"
