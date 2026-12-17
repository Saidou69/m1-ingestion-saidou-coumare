from ingest.alertes import ecrire


def test_une_ligne_par_alerte_avec_de_quoi_enqueter(tmp_path):
    fichier = tmp_path / "alertes.log"
    ecrire(fichier, "pipeline", "extraire", "run-1", 4, RuntimeError("base arrêtée"))
    ecrire(fichier, "pipeline", "extraire", "run-2", 4, RuntimeError("base arrêtée"))
    lignes = fichier.read_text(encoding="utf-8").splitlines()
    assert len(lignes) == 2
    for attendu in ("dag=pipeline", "tache=extraire", "run=run-1", "essai=4", "base arrêtée"):
        assert attendu in lignes[0]
