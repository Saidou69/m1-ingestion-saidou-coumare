"""Configuration lue depuis le fichier .env : aucune valeur en dur dans le code."""
import os

from dotenv import load_dotenv

load_dotenv()

_ABSENT = object()


def get(name: str, default=_ABSENT) -> str:
    value = os.environ.get(name)
    if value is None:
        if default is _ABSENT:
            raise RuntimeError(f"variable {name} absente du fichier .env")
        return default
    return value
