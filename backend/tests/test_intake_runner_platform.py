from datetime import UTC, datetime

import psycopg
from conftest import ROOT
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, demo_deps, drain_grading, post, prepare_database
from intake_demo_support import demo_db as demo_db

from slotagent.api.eng_app import create_app
from slotagent.api.intake_runner import Runner
from slotagent.api.intake_runner_app import create_runner_app
from slotagent.common import queue
from slotagent.runner_execute import execute
from slotagent.runner_signing import sign_submission

AUTH = {"Authorization": "Bearer runner-pilot-test"}


def test_runner_platform_lease_reassignment_submit_and_report(demo_db, monkeypatch):
    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack_id = prepare_database(conn, monkeypatch)
        conn.execute((ROOT / "runner/submit_pilot.sql").read_text(encoding="utf-8"))
    experiment_id = create_draft(TestClient(create_app(connect)), pack_id)
    key = Ed25519PrivateKey.generate()
    runners = {"runner-pilot-test": Runner(101, key.public_key())}
    client = TestClient(create_runner_app(connect, runners.get, experiment_id))
    assert client.post("/runner/v1/lease").status_code == 401

    def document(work):
        start = datetime.now(UTC).isoformat()
        trace = execute(work, demo_deps())
        return sign_submission(work, trace, key, started_at=start, finished_at=datetime.now(UTC).isoformat())

    work = post(client, "/runner/v1/lease", None, headers=AUTH)
    assert work["task"]["rep"] == 0
    with connect() as conn:
        assert queue.lease(conn, "ordinary-worker") is None
        conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE job_id=%s",
                     (work["lease"]["job_id"],))
    old = document(work)
    assert client.post("/runner/v1/submit", json=old, headers=AUTH).status_code == 410
    new = post(client, "/runner/v1/lease", None, headers=AUTH)
    assert new["job"] == work["job"]
    assert new["trial"]["attempt"] == work["trial"]["attempt"] + 1
    assert new["lease"]["lease_attempt"] == work["lease"]["lease_attempt"] + 1
    assert client.post("/runner/v1/submit", json=old, headers=AUTH).status_code == 410

    work = new
    while work is not None:
        submission = document(work)
        receipt = post(client, "/runner/v1/submit", submission, headers=AUTH)
        assert post(client, "/runner/v1/submit", submission, headers=AUTH) == receipt
        response = client.post("/runner/v1/lease", headers=AUTH)
        assert response.status_code in {200, 204}, response.text
        work = response.json() if response.status_code == 200 else None

    drain_grading(connect)
    status = client.get(f"/api/experiments/{experiment_id}/status").json()
    assert status["status"] == "done", status
    result = client.get(f"/api/experiments/{experiment_id}/results?final=true")
    assert result.status_code == 200, result.text
    report_id = result.json()["reports"][0]["report_id"]
    report = client.get(f"/api/reports/{report_id}")
    assert report.status_code == 200, report.text
    assert report.json()["experiment_id"] == experiment_id
