"""Remplaçants de la base Oracle et de la base source, pour tester sans rien lancer."""
import oracledb


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        if sql.startswith("INSERT"):
            cle = (params[0], params[2], params[5])  # (source, external_id, payload_hash)
            if cle in self.conn.vus:
                raise oracledb.IntegrityError("ORA-00001: violation de contrainte unique")
            self.conn.vus.add(cle)
            self.conn.inserts.append(params)


class FakeConnection:
    """Enregistre les INSERT, lève ORA-00001 sur une empreinte déjà vue, compte les commits."""

    def __init__(self, journal=None):
        self.vus = set()
        self.inserts = []
        self.commits = 0
        self.journal = journal if journal is not None else []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1
        self.journal.append("commit")


class FakeCheckpoints:
    """Remplace get_checkpoint / set_checkpoint, et note l'ordre des écritures."""

    def __init__(self, journal, valeur=None):
        self.journal = journal
        self.valeur = valeur

    def get(self, conn, connector):
        return self.valeur

    def set(self, conn, connector, value):
        self.valeur = value
        self.journal.append(f"checkpoint={value}")


class FakeSource:
    """Base shop en mémoire : applique le WHERE updated_at > watermark ORDER BY LIMIT."""

    def __init__(self, lignes):
        self.lignes = lignes

    def cursor(self, row_factory=None):
        return _FakeSourceCursor(self.lignes)


class _FakeSourceCursor:
    def __init__(self, lignes):
        self.lignes = lignes
        self.resultat = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params):
        candidates = [l for l in self.lignes if l["updated_at"].isoformat() > params["watermark"]]
        candidates.sort(key=lambda l: (l["updated_at"], l["id"]))
        self.resultat = candidates[: params["limit"]]

    def fetchall(self):
        return [dict(l) for l in self.resultat]
