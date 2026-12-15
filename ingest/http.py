"""Appels HTTP. Ne connaît ni la base, ni la forme des objets renvoyés."""
import requests


def get_json(url: str, timeout: int = 10):
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()  # 4xx / 5xx -> exception : on ne stocke pas une erreur
    return resp.json()
