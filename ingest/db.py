"""Connexion Oracle, identifiants lus depuis le fichier .env."""
import os

import oracledb
from dotenv import load_dotenv


def connect() -> oracledb.Connection:
    load_dotenv()
    return oracledb.connect(
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dsn=os.environ["DB_DSN"],
    )
