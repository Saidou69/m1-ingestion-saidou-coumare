"""Pagination et retry, avec des réponses HTTP simulées (aucun réseau)."""
import pytest
import requests
import responses

from ingest.http import PermanentError, backoff, fetch_pages, get_with_retry

PAGE1 = "https://api.test/issues?per_page=2"
PAGE2 = "https://api.test/issues?per_page=2&page=2"


@responses.activate
def test_pagination_suit_l_en_tete_link():
    responses.get(PAGE1, json=[{"id": 1}, {"id": 2}], headers={"Link": f'<{PAGE2}>; rel="next"'})
    responses.get(PAGE2, json=[{"id": 3}])  # pas de Link : dernière page
    pages = list(fetch_pages(requests.Session(), PAGE1))
    assert [i["id"] for _, items, _, _ in pages for i in items] == [1, 2, 3]
    assert [next_url for _, _, next_url, _ in pages] == [PAGE2, None]


@responses.activate
def test_429_puis_succes_respecte_retry_after(pauses):
    responses.get(PAGE1, status=429, headers={"Retry-After": "7"})
    responses.get(PAGE1, json=[{"id": 1}])
    resp = get_with_retry(requests.Session(), PAGE1)
    assert resp.status_code == 200
    assert len(responses.calls) == 2
    assert pauses == [7.0]


@responses.activate
def test_erreur_reseau_puis_succes(pauses):
    responses.get(PAGE1, body=requests.ConnectionError("réseau coupé"))
    responses.get(PAGE1, json=[{"id": 1}])
    assert get_with_retry(requests.Session(), PAGE1).json() == [{"id": 1}]
    assert len(pauses) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
@responses.activate
def test_erreur_definitive_jamais_reessayee(status, pauses):
    responses.get(PAGE1, status=status, json={"message": "Bad credentials"})
    with pytest.raises(PermanentError, match=str(status)):
        get_with_retry(requests.Session(), PAGE1)
    assert len(responses.calls) == 1  # une seule tentative
    assert pauses == []


@responses.activate
def test_abandon_apres_le_maximum_de_tentatives(pauses):
    responses.get(PAGE1, status=503)
    with pytest.raises(requests.HTTPError):
        get_with_retry(requests.Session(), PAGE1, max_attempts=5)
    assert len(responses.calls) == 5
    assert len(pauses) == 4  # on attend entre les tentatives, pas après la dernière


def test_backoff_double_et_plafonne():
    delais = [backoff(n, base=1.0, cap=60.0) for n in range(1, 9)]
    for attendu, delai in zip([1, 2, 4, 8, 16, 32, 60, 60], delais):
        assert attendu <= delai <= attendu + 0.5  # + jitter
