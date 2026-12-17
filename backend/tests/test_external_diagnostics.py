"""Basic diagnostic report: actual loopback HTTP and no platform DB access."""

import pytest
from external_api_v1_fixture import TEST_KEY
from fastapi.testclient import TestClient
from test_external_probe import endpoint as endpoint

from slotagent.api import external_diagnostics
from slotagent.api.eng_app import create_app

ROUTE = "/api/diagnostics/external/basic"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_MODE", raising=False)
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", raising=False)
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", raising=False)

    def no_database():
        raise AssertionError("Basic diagnosis must not use the experiment DB")

    with TestClient(create_app(no_database)) as http:
        yield http


def configure(monkeypatch, endpoint, key=TEST_KEY):
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", endpoint)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", key)


def test_basic_report_actual_http(client, endpoint, monkeypatch):
    configure(monkeypatch, endpoint)
    response = client.post(ROUTE, json={"questions": ["first", "second"]})
    assert response.status_code == 200, response.text
    report = response.json()
    summary = report["summary"]
    assert report["kind"] == "external_api_basic_diagnostic" and report["scope"] == "local_demo"
    assert report["control_level"] == "C1" and report["version_source"] == "agent_reported_unverified"
    assert report["version_consistency"] == "consistent"
    assert report["agent_versions"] == ["local-test-v1"]
    assert summary["requested"] == summary["attempted"] == summary["succeeded"] == 2
    assert summary["failed"] == summary["skipped"] == 0
    assert summary["diagnostic_error_rate"] == 0 and summary["mean_success_elapsed_ms"] >= 0
    assert [(row["trial_id"], row["input"], row["output"]) for row in report["results"]] == [
        (1, "first", "first"), (2, "second", "second"),
    ]
    assert "task_success_rate" in report["unavailable_metrics"] and "token_cost" in report["unavailable_metrics"]
    assert TEST_KEY not in response.text


@pytest.mark.parametrize("location", ["text", "nested-value", "nested-key", "version"])
def test_local_report_does_not_expose_echoed_credential(client, endpoint, monkeypatch, location):
    configure(monkeypatch, endpoint + "/echo-key/" + location)
    response = client.post(ROUTE, json={"questions": ["check"]})
    assert response.status_code == 200
    assert TEST_KEY not in response.text
    report = response.json()
    row = report["results"][0]
    assert (row["status"], row["error_code"], row["http_status"]) == ("failed", "invalid_response", 200)
    assert row["response_format_valid"] is False
    assert row["output"] is None and row["agent_version"] is None
    assert report["agent_versions"] == [] and report["control_level"] == "C0"
    assert report["summary"]["failed"] == 1 and report["summary"]["succeeded"] == 0


def test_auth_failure_stops_and_excludes_from_error_rate(client, endpoint, monkeypatch):
    configure(monkeypatch, endpoint, "wrong-key")
    response = client.post(ROUTE, json={"questions": ["one", "two", "three"]})
    assert response.status_code == 200
    report = response.json()
    summary = report["summary"]
    assert (summary["attempted"], summary["authentication_failed"], summary["skipped"]) == (1, 1, 2)
    assert summary["stopped_reason"] == "authentication_failed"
    assert summary["diagnostic_error_rate_denominator"] == 0 and summary["diagnostic_error_rate"] is None
    assert summary["mean_success_elapsed_ms"] is None
    assert report["control_level"] == "C0" and report["results"][0]["http_status"] == 401
    assert "wrong-key" not in response.text


@pytest.mark.parametrize(("suffix", "timeout", "error"), [
    ("/slow", 0.1, "timeout"),
    ("/invalid-response", 5, "invalid_response"),
])
def test_failure_report_actual_http(client, endpoint, monkeypatch, suffix, timeout, error):
    configure(monkeypatch, endpoint + suffix)
    response = client.post(ROUTE, json={"questions": ["check"], "timeout_sec": timeout})
    assert response.status_code == 200
    report = response.json()
    assert report["results"][0]["error_code"] == error
    assert report["summary"]["diagnostic_error_rate"] == 1
    assert report["summary"]["mean_success_elapsed_ms"] is None
    assert report["control_level"] == "C0"


def test_disabled_and_configured_non_loopback_are_not_called(client, monkeypatch):
    def must_not_call(*args, **kwargs):
        raise AssertionError("Disabled or invalid configuration must not make a request")

    monkeypatch.setattr(external_diagnostics, "diagnose_agent_v1", must_not_call)
    body = {"questions": ["check"]}
    assert client.post(ROUTE, json=body).status_code == 503
    configure(monkeypatch, "https://example.test/v1/agent")
    assert client.post(ROUTE, json=body).status_code == 503


@pytest.mark.parametrize("body", [
    {"questions": []},
    {"questions": [" "]},
    {"questions": ["check"] * 6},
    {"questions": ["a" * 2001]},
    {"questions": ["check"], "timeout_sec": 6},
    {"questions": ["check"], "endpoint": "http://127.0.0.1:1234"},
    {"questions": ["check"], "api_key": "not-accepted"},
])
def test_basic_diagnostic_rejects_invalid_requests(client, body):
    response = client.post(ROUTE, json=body)
    assert response.status_code == 422
    assert "not-accepted" not in response.text


def test_mixed_outcomes_and_reported_version_change(client, monkeypatch):
    configure(monkeypatch, "http://127.0.0.1:12345/v1/agent")

    def report_row(endpoint, key, request, *, timeout_sec):
        if request.trial_id == 2:
            return {"trial_id": 2, "status": "failed", "error_code": "timeout", "http_status": None,
                    "agent_version": None, "elapsed_ms": 100, "response_format_valid": None, "output": None}
        return {"trial_id": request.trial_id, "status": "ok", "error_code": None, "http_status": 200,
                "agent_version": f"v{request.trial_id}", "elapsed_ms": 20,
                "response_format_valid": True, "output": request.input}

    monkeypatch.setattr(external_diagnostics, "diagnose_agent_v1", report_row)
    report = client.post(ROUTE, json={"questions": ["a", "b", "c"]}).json()
    assert report["summary"]["succeeded"] == 2 and report["summary"]["diagnostic_error_rate"] == 0.3333
    assert report["summary"]["mean_success_elapsed_ms"] == 20
    assert report["version_consistency"] == "changed" and report["control_level"] == "C0"
