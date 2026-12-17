"""Check API connection registration without claiming external execution is integrated."""

from contextlib import nullcontext

import pytest
from conftest import load
from fastapi.testclient import TestClient
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app
from slotagent.common import checks


@pytest.mark.parametrize("level", ["C0", "C1"])
def test_api_registers_baselines_without_slot_comparison(agent_db_context, agent_request, monkeypatch, level):
    conn, user_id = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    version = agent_request["version"]
    version.update(connection_type="api", control_level=level)
    for tool in version["spec"]["tools"]:
        if tool["access"] == "write":
            tool["write_mode"] = "dry_run"

    client = TestClient(create_app(lambda: nullcontext(conn)))
    response = client.post("/api/agents", json=agent_request)
    assert response.status_code == 200, response.text
    agent = response.json()
    assert agent["slots"] and all(
        not slot["comparable"] and slot["not_comparable_reason"] == checks.NOT_COMPARABLE_API
        for slot in agent["slots"]
    )
    assert conn.execute(
        "SELECT connection_type,control_level FROM sa_agent_versions WHERE agent_version_id=%s",
        (agent["agent_version_id"],),
    ).fetchone() == ("api", level)
    for slot in agent["slots"]:
        assert conn.execute(
            "SELECT label,is_baseline FROM sa_candidates WHERE slot_id=%s",
            (slot["slot_id"],),
        ).fetchall() == [("A", True)]
    read = next(slot for slot in agent["slots"] if slot["access"] == "read")
    rejected = client.post(f"/api/slots/{read['slot_id']}/candidates",
                           json=load("api_and_jobs.json")["api.register_candidate_request"])
    assert rejected.status_code == 422 and rejected.json()["code"] == "wrong_slot", rejected.text
