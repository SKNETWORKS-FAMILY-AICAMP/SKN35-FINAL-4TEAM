import json
from contextlib import nullcontext

import psycopg
import pytest
from conftest import ROOT, load
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, drain_platform_trials, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_api_intake import locked_pack

from slotagent.api.eng_app import create_app
from slotagent.common import queue
from slotagent.common.llm import FakeModel, Reply
from slotagent.engine.loop import Dependencies
from slotagent.engine.worker import run_trial


def test_example_yaml_matches_json_contract():
    yaml = pytest.importorskip("yaml")
    examples = ROOT / "frontend/public/examples"
    assert yaml.safe_load((examples / "agent-spec.yaml").read_text(encoding="utf-8")) == json.loads(
        (examples / "agent-spec.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def intake_db(demo_db):
    with psycopg.connect(demo_db, autocommit=True) as conn:
        user_id = conn.execute(
            "INSERT INTO sa_users(email, name) VALUES ('file-integration@example.test', 'File test') RETURNING user_id"
        ).fetchone()[0]
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT 운영','active') "
                     "ON CONFLICT DO NOTHING")
        yield conn, user_id


def test_example_file_register_candidate_and_draft(intake_db, monkeypatch):
    conn, user_id = intake_db
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    spec = json.loads((ROOT / "frontend/public/examples/agent-spec.json").read_text(encoding="utf-8"))
    response = client.post("/api/agents", json=spec)
    assert response.status_code == 200, response.text
    agent = response.json()
    slot = next(s for s in agent["slots"] if s["comparable"])
    candidate = load("api_and_jobs.json")["api.register_candidate_request"]
    response = client.post(f"/api/slots/{slot['slot_id']}/candidates", json=candidate)
    assert response.status_code == 200, response.text
    candidate_id = response.json()["candidate_id"]
    pack_id = locked_pack(conn)
    proposal = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
                "pack_version_id": pack_id, "candidate_ids": [slot["baseline_candidate_id"], candidate_id]}
    response = client.post("/api/experiments/plan-proposal", json=proposal)
    assert response.status_code == 200, response.text
    plan = response.json()
    response = client.post("/api/experiments", json={
        "agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"], "pack_version_id": pack_id,
        "candidates": proposal["candidate_ids"], "reps": plan["reps"], "prereg": plan["prereg"],
        "plan": plan["plan"], "proposal": {"request": proposal, "as_of": plan["as_of"]},
    })
    assert response.status_code == 200, response.text
    experiment_id = response.json()["experiment_id"]
    response = client.post(f"/api/experiments/{experiment_id}/run")
    assert response.status_code == 200, response.text
    assert conn.execute(
        "SELECT count(*) FROM sa_jobs WHERE kind='run_trial' AND payload->>'trial_id' IN "
        "(SELECT trial_id::text FROM sa_trials WHERE experiment_id=%s)", (experiment_id,)
    ).fetchone()[0] > 0
    job = queue.lease(conn, "file-integration")
    assert job is not None
    trial_id = job["payload"]["trial_id"]
    assert conn.execute("SELECT experiment_id FROM sa_trials WHERE trial_id=%s", (trial_id,)).fetchone() == (experiment_id,)
    model = FakeModel([Reply(text='{"answer":"ok"}')] * 30)
    result = run_trial(conn, trial_id, job=job, deps=Dependencies(model, lambda *args: "[]"))
    assert result is not None
    assert conn.execute("SELECT status FROM sa_jobs WHERE job_id=%s", (job["job_id"],)).fetchone() == ("done",)
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (trial_id,)).fetchone() == ("finished",)


def test_file_spec_to_final_report(demo_db, monkeypatch):
    """Exercise the API, worker, grading and report with an isolated DB and fake model."""
    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack_id = prepare_database(conn, monkeypatch)
    client = TestClient(create_app(connect))
    experiment_id = create_draft(client, pack_id)
    response = client.post(f"/api/experiments/{experiment_id}/run")
    assert response.status_code == 200, response.text
    drain_platform_trials(connect)

    status_response = client.get(f"/api/experiments/{experiment_id}/status")
    assert status_response.status_code == 200, status_response.text
    status = status_response.json()
    assert status["status"] == "done"
    assert status["trials"]["finished"] == status["trials_total"] > 0

    response = client.get(f"/api/experiments/{experiment_id}/results?final=true")
    assert response.status_code == 200, response.text
    reports = response.json()["reports"]
    assert len(reports) == 1 and reports[0]["kind"] == "unified"
    with connect() as conn:
        assert conn.execute(
            "SELECT experiment_id, kind FROM sa_reports WHERE report_id=%s",
            (reports[0]["report_id"],),
        ).fetchone() == (experiment_id, "unified")
