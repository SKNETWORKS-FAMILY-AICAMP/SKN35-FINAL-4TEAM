"""Reject unimplemented sequential requests at the shared intake boundary.

No PostgreSQL, LLM, external API call or real experiment execution is used.
"""
from contextlib import nullcontext
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from conftest import load
from slotagent.api import eng_app, eng_intake
from slotagent.common import checks, contracts, proposal
from slotagent.intake import service
from slotagent.mcp_server import server


def request_for(method):
    request = load("api_and_jobs.json")["api.create_experiment_request"]
    request["proposal"]["as_of"] = datetime.now(UTC).isoformat()
    if method == "group_sequential":
        request["prereg"]["sequential"] = {"method": method, "looks": 2}
        request["plan"]["tasks"].append({"task_id": 2, "batch_no": 2})
    elif method is not None:
        request["prereg"]["sequential"] = {"method": method}
    return request


class DraftStore:
    """Only the exact intake queries are accepted; never connect to a database."""
    def __init__(self):
        self.queries = []
        self.inserted = []

    def transaction(self):
        return nullcontext()

    def execute(self, sql, params):
        self.queries.append(sql)
        response = Mock()
        if "FROM sa_slots WHERE" in sql:
            response.fetchone.return_value = (1, True)
        elif "FROM sa_candidates WHERE" in sql:
            response.fetchall.return_value = [(1, 1, "A", True), (2, 1, "B", False)]
        elif "FROM sa_tasks AS task" in sql:
            response.fetchall.return_value = [(1, "T1")]
        elif "INSERT INTO sa_experiments" in sql:
            self.inserted.append(params)
            response.fetchone.return_value = (45,)
        else:
            pytest.fail(f"Unexpected SQL: {sql}")
        return response


@pytest.fixture
def entrypoints(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setattr(eng_intake, "check_slot_owner", Mock())
    monkeypatch.setattr(eng_intake.eng_limits, "check_candidate_selection", Mock())

    def invoke(entrypoint, conn, request):
        if entrypoint == "service":
            return service.create_experiment_draft(conn, request, 1)
        if entrypoint == "http":
            return TestClient(eng_app.create_app(connect=lambda: nullcontext(conn))).post(
                "/api/experiments", json=request,
            )
        preview = server.call(conn, "create_experiment", request)
        assert preview["needs_confirmation"]
        assert not conn.queries
        return server.call(conn, "create_experiment", {**request, "confirm_token": preview["confirm_token"]})

    return invoke


@pytest.mark.parametrize("entrypoint", ["service", "http", "mcp"])
def test_sequential_request_rejected_before_any_insert(entrypoint, entrypoints, monkeypatch):
    request = request_for("group_sequential")
    contracts.validate("api", request, part="create_experiment_request")
    conn = DraftStore()
    propose = Mock(side_effect=AssertionError("must not calculate a proposal"))
    monkeypatch.setattr(proposal, "verify", propose)
    if entrypoint == "http":
        response = entrypoints(entrypoint, conn, request)
        assert response.status_code == 422
        body = response.json()
    else:
        with pytest.raises(checks.CheckError) as error:
            entrypoints(entrypoint, conn, request)
        body = server.error_body(error.value)
    assert body["code"] == "invalid_plan"
    assert "순차검정은 아직 지원하지 않습니다" in body["message"]
    assert not conn.queries and not conn.inserted
    propose.assert_not_called()


@pytest.mark.parametrize("entrypoint", ["service", "http", "mcp"])
@pytest.mark.parametrize("method", [None, "none"])
def test_fixed_sample_draft_retains_existing_plan(entrypoint, method, entrypoints, monkeypatch):
    request = request_for(method)
    conn = DraftStore()
    monkeypatch.setattr(proposal, "propose", Mock(return_value={
        "prereg": request["prereg"], "plan": request["plan"], "reps": request["reps"],
    }))
    monkeypatch.setattr(service, "_pack_templates", Mock(return_value=[]))
    save_candidate = Mock()
    monkeypatch.setattr(service, "_save_experiment_candidate", save_candidate)
    result = entrypoints(entrypoint, conn, request)
    if entrypoint == "http":
        assert result.status_code == 200
        assert result.json() == {"experiment_id": 45, "status": "draft"}
    elif entrypoint == "mcp":
        assert result == {"confirmed": True, "result": {"experiment_id": 45}}
    else:
        assert result == 45
    assert len(conn.inserted) == 1
    saved = conn.inserted[0]
    assert saved[5].obj == request["prereg"]
    assert saved[7].obj["tasks"] == request["plan"]["tasks"]
    assert not saved[7].obj["proposal"]["edited"]
    assert "proposal" not in request["plan"]
    assert save_candidate.call_count == 2


@pytest.mark.parametrize("invalid", [None, {}, {"method": "unsupported"}])
def test_invalid_sequential_shape_is_rejected_by_existing_contract(invalid):
    request = request_for(None)
    request["prereg"]["sequential"] = invalid
    conn = DraftStore()
    with pytest.raises(contracts.ContractError):
        service.create_experiment_draft(conn, request, 1)
    assert not conn.queries
