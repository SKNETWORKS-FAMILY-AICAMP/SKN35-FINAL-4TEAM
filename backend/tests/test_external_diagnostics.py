"""Shared comparison fixtures: actual loopback HTTP and no platform DB access."""

import pytest
from external_api_v1_fixture import TEST_KEY
from fastapi.testclient import TestClient
from test_external_probe import endpoint as endpoint

from slotagent.api.eng_app import create_app

ROUTE = "/api/diagnostics/external/compare"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_MODE", raising=False)
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", raising=False)
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", raising=False)
    for suffix in ("MODE", "ENDPOINT", "KEY"):
        monkeypatch.delenv(f"SLOTAGENT_BASIC_DIAGNOSTIC_B_{suffix}", raising=False)

    def no_database():
        raise AssertionError("Comparison must not use the experiment DB")

    with TestClient(create_app(no_database)) as http:
        yield http


def configure(monkeypatch, endpoint, key=TEST_KEY):
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", endpoint)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", key)


def configure_pair(monkeypatch, endpoint, key=TEST_KEY, *, candidate_a=None):
    configure(monkeypatch, candidate_a or endpoint, key)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_ENDPOINT", endpoint + "/variant")
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_KEY", TEST_KEY)


@pytest.mark.parametrize("location", ["text", "nested-value", "nested-key", "version"])
def test_comparison_does_not_expose_echoed_credential(client, endpoint, monkeypatch, location):
    configure_pair(monkeypatch, endpoint, candidate_a=endpoint + "/echo-key/" + location)
    response = client.post(ROUTE, json={"questions": ["check"], "read_only_confirmed": True})
    assert response.status_code == 200
    assert TEST_KEY not in response.text
    pair = response.json()["results"][0]
    assert (pair["A"]["status"], pair["A"]["error_code"], pair["A"]["http_status"]) == (
        "failed", "invalid_response", 200)
    assert pair["A"]["output"] is None and pair["B"]["status"] == "ok"


@pytest.mark.parametrize(("suffix", "timeout", "error"), [
    ("/slow", 0.1, "timeout"),
    ("/invalid-response", 5, "invalid_response"),
])
def test_comparison_failure_actual_http(client, endpoint, monkeypatch, suffix, timeout, error):
    configure_pair(monkeypatch, endpoint, candidate_a=endpoint + suffix)
    response = client.post(ROUTE, json={"questions": ["check"], "timeout_sec": timeout, "read_only_confirmed": True})
    assert response.status_code == 200
    pair = response.json()["results"][0]
    assert pair["A"]["error_code"] == error and pair["B"]["status"] == "ok"


@pytest.mark.parametrize("body", [
    {"questions": []}, {"questions": [" "]}, {"questions": ["check"] * 6},
    {"questions": ["a" * 2001]}, {"questions": ["check"], "timeout_sec": 6},
    {"questions": ["check"], "endpoint": "http://127.0.0.1:1234"},
    {"questions": ["check"], "api_key": "not-accepted"},
])
def test_comparison_rejects_invalid_requests(client, body):
    response = client.post(ROUTE, json={**body, "read_only_confirmed": True})
    assert response.status_code == 422
    assert "not-accepted" not in response.text


def test_removed_basic_route_is_unavailable(client):
    assert client.post("/api/diagnostics/external/basic", json={"questions": ["check"]}).status_code == 404
