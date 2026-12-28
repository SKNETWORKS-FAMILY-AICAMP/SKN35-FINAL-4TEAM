"""Reference-only A/B comparison: loopback HTTP, no experiment DB or grading."""

import pytest
from external_api_v1_fixture import TEST_KEY
from test_external_diagnostics import client as client
from test_external_diagnostics import configure
from test_external_probe import endpoint as endpoint

from slotagent.api import external_diagnostics as diagnostics

ROUTE = "/api/diagnostics/external/compare"


def configure_b(monkeypatch, endpoint, key=TEST_KEY, mode="local_demo"):
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_ENDPOINT", endpoint)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_KEY", key)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_MODE", mode)


@pytest.fixture(autouse=True)
def clear_b(monkeypatch):
    for suffix in ("ENDPOINT", "KEY", "MODE"):
        monkeypatch.delenv(f"SLOTAGENT_BASIC_DIAGNOSTIC_B_{suffix}", raising=False)


def test_same_questions_and_reference_only_report(client, endpoint, monkeypatch):
    configure(monkeypatch, endpoint)
    configure_b(monkeypatch, endpoint + "/variant")
    response = client.post(ROUTE, json={"questions": ["first", "second"], "read_only_confirmed": True})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["kind"] == "external_api_reference_comparison"
    assert report["scope"] == {"A": "local_demo", "B": "local_demo"}
    assert "not a formal evaluation" in report["notice"]
    assert "answer_correctness" in report["unavailable_metrics"]
    assert TEST_KEY not in response.text
    for row, question in zip(report["results"], ("first", "second"), strict=True):
        assert row["input"] == question
        assert row["A"]["output"] == question
        assert row["B"]["output"] == f"B: {question}"
        for label in ("A", "B"):
            assert row[label]["status"] == "ok" and row[label]["elapsed_ms"] >= 0
    assert not ({"score", "winner", "ranking", "verdict"} & report.keys())


def test_auth_failure_does_not_prevent_other_candidate(client, endpoint, monkeypatch):
    configure(monkeypatch, endpoint, "wrong-key")
    configure_b(monkeypatch, endpoint + "/variant")
    response = client.post(ROUTE, json={"questions": ["one", "two"], "read_only_confirmed": True})
    assert response.status_code == 200
    first, second = response.json()["results"]
    assert first["A"]["error_code"] == "authentication_failed"
    assert second["A"]["status"] == "not_run" and second["A"]["elapsed_ms"] is None
    assert first["B"]["status"] == second["B"]["status"] == "ok"
    assert "wrong-key" not in response.text


def test_b_invalid_configuration_prevents_all_calls(client, monkeypatch):
    configure(monkeypatch, "http://127.0.0.1:12345/v1/agent")
    monkeypatch.setattr(diagnostics, "diagnose_agent_v1", lambda *a, **kw: pytest.fail("unexpected call"))
    body = {"questions": ["one"], "read_only_confirmed": True}
    assert client.post(ROUTE, json=body).status_code == 503
    configure_b(monkeypatch, "https://example.test")
    assert client.post(ROUTE, json=body).status_code == 503
    configure_b(monkeypatch, "http://127.0.0.1:12345/v1/agent")
    assert client.post(ROUTE, json=body).status_code == 503


@pytest.mark.parametrize("extra", [{}, {"read_only_confirmed": False},
                                  {"read_only_confirmed": True, "endpoint": "http://localhost"}])
def test_explicit_safety_confirmation_and_no_client_target(client, extra):
    assert client.post(ROUTE, json={"questions": ["one"], **extra}).status_code == 422


def test_both_external_targets_share_rate_budget(client, monkeypatch):
    configure(monkeypatch, "https://a.example.test/agent")
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_MODE", "external_https")
    configure_b(monkeypatch, "https://b.example.test/agent", mode="external_https")
    monkeypatch.setattr(diagnostics, "validate_https_endpoint", lambda endpoint: None)
    monkeypatch.setattr(diagnostics, "_external_attempts", diagnostics.deque())
    calls = []

    def fake(endpoint, key, request, **kwargs):
        calls.append((endpoint, request.input))
        return {"trial_id": request.trial_id, "status": "ok", "error_code": None,
                "elapsed_ms": 12, "http_status": 200, "output": request.input, "agent_version": "test"}

    monkeypatch.setattr(diagnostics, "diagnose_agent_v1", fake)
    body = {"questions": ["one", "two", "three", "four", "five"], "read_only_confirmed": True}
    assert client.post(ROUTE, json=body).status_code == 200
    assert len(calls) == 10
    assert client.post(ROUTE, json=body).status_code == 429
    assert len(calls) == 10
