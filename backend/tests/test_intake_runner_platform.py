from datetime import UTC, datetime

import psycopg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, demo_deps, drain_grading, post, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_runner_queue import runner_experiment

from slotagent import runner_signing
from slotagent.api.eng_app import create_app
from slotagent.common import queue
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine.loop import ToolEnvironmentError
from slotagent.intake.runner_credentials import issue, revoke, token_hash
from slotagent.runner_execute import execute
from slotagent.runner_signing import sign_submission


def test_runner_platform_lease_reassignment_submit_and_report(demo_db, monkeypatch):
    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack_id = prepare_database(conn, monkeypatch)
    client = TestClient(create_app(connect))
    source = create_draft(client, pack_id)
    key = Ed25519PrivateKey.generate()
    with connect() as conn:
        agent_id, experiment_id = runner_experiment(conn, source)
        other_agent, _ = runner_experiment(conn, source)
        token = issue(conn, agent_id, key.public_key().public_bytes_raw())
        other_token = issue(conn, other_agent, key.public_key().public_bytes_raw())
        assert conn.execute("SELECT runner_token_hash FROM sa_agents WHERE agent_id=%s",
                            (agent_id,)).fetchone() == (token_hash(token),)
    auth = {"Authorization": f"Bearer {token}"}
    other_auth = {"Authorization": f"Bearer {other_token}"}
    current = {"harness_version": HARNESS_VERSION}
    incompatible = "0.0.0-incompatible"
    assert client.post("/runner/v1/lease").status_code == 401
    assert client.post("/runner/v1/lease", headers=auth, json=current).status_code == 204
    post(client, f"/api/experiments/{experiment_id}/run", None)
    assert client.post("/runner/v1/lease", headers=other_auth, json=current).status_code == 204
    before_lease = client.post("/runner/v1/lease", headers=auth, json={"harness_version": incompatible})
    assert (before_lease.status_code, before_lease.json()) == (409, {"code": "runner_version_mismatch"})
    with connect() as conn:
        jobs = conn.execute("SELECT DISTINCT status,attempts FROM sa_jobs WHERE kind='runner_trial'").fetchall()
        assert jobs == [("queued", 0)]

    def document(work, *, fail_environment=False):
        start = datetime.now(UTC).isoformat()
        if fail_environment:
            class BrokenMcp:
                def open(self, snap, *, execution):
                    raise ToolEnvironmentError()

            trace = execute(work, demo_deps(), stdio=BrokenMcp())
            assert trace["run_outcome"] == "env_error" and not trace["spans"]
        else:
            trace = execute(work, demo_deps())
        return sign_submission(work, trace, key, started_at=start, finished_at=datetime.now(UTC).isoformat())

    work = post(client, "/runner/v1/lease", current, headers=auth)
    assert work["task"]["rep"] == 0
    lease = {k: work["lease"][k] for k in ("job_id", "lease_id")}
    assert client.post("/runner/v1/renew", json=lease, headers=other_auth).status_code == 404
    assert client.post("/runner/v1/renew", json=lease, headers=auth).status_code == 204
    with monkeypatch.context() as patch:
        patch.setattr(runner_signing, "HARNESS_VERSION", incompatible)
        bad_submission = document(work)
    rejected = client.post("/runner/v1/submit", json=bad_submission, headers=auth)
    assert (rejected.status_code, rejected.json()) == (409, {"code": "runner_version_mismatch"})
    with connect() as conn:
        trial = work["job"]["trial_id"]
        assert conn.execute("SELECT status,harness_version FROM sa_trials WHERE trial_id=%s",
                            (trial,)).fetchone() == ("running", HARNESS_VERSION)
        assert conn.execute("SELECT count(*) FROM sa_runner_receipts").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s", (trial,)).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s",
                            (trial,)).fetchone() == (0,)
        assert queue.lease(conn, "ordinary-worker") is None
        conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE job_id=%s",
                     (work["lease"]["job_id"],))
    old = document(work)
    assert client.post("/runner/v1/renew", json=lease, headers=auth).status_code == 410
    assert client.post("/runner/v1/submit", json=old, headers=auth).status_code == 410
    new = post(client, "/runner/v1/lease", current, headers=auth)
    assert new["job"] == work["job"]
    assert new["trial"]["attempt"] == work["trial"]["attempt"] + 1
    assert new["lease"]["lease_attempt"] == work["lease"]["lease_attempt"] + 1
    assert client.post("/runner/v1/submit", json=old, headers=auth).status_code == 410
    assert client.post("/runner/v1/submit", json=document(new), headers=other_auth).status_code == 404

    work = new
    remaining = client.get(f"/api/experiments/{experiment_id}/status").json()["trials_total"]
    while work is not None:
        fail_environment = remaining == 1
        submission = document(work, fail_environment=fail_environment)
        receipt = post(client, "/runner/v1/submit", submission, headers=auth)
        assert post(client, "/runner/v1/submit", submission, headers=auth) == receipt
        remaining -= 1
        if fail_environment:
            with connect() as conn:
                failed_trial = work["job"]["trial_id"]
                assert conn.execute("SELECT status,run_outcome,outcome_reason FROM sa_trials WHERE trial_id=%s",
                                    (failed_trial,)).fetchone() == ("error", "env_error", "env_mcp_server_down")
                assert conn.execute("SELECT status FROM sa_jobs WHERE job_id=%s",
                                    (work["lease"]["job_id"],)).fetchone() == ("done",)
                assert conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s",
                                    (failed_trial,)).fetchone() == (0,)
                assert conn.execute(
                    """SELECT run_no, record_source FROM sa_trials
                       WHERE experiment_id=%s AND run_no=2""", (experiment_id,),
                ).fetchall() == [(2, "runner")]
                assert conn.execute("SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s",
                                    (experiment_id,)).fetchone() == (0,)
        response = client.post("/runner/v1/lease", headers=auth, json=current)
        assert response.status_code in {200, 204}, response.text
        work = response.json() if response.status_code == 200 else None

    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s",
                            (experiment_id,)).fetchone() == (1,)
    drain_grading(connect)
    status = client.get(f"/api/experiments/{experiment_id}/status").json()
    assert status["status"] == "done", status
    result = client.get(f"/api/experiments/{experiment_id}/results?final=true")
    assert result.status_code == 200, result.text
    report_id = result.json()["reports"][0]["report_id"]
    report = client.get(f"/api/reports/{report_id}")
    assert report.status_code == 200, report.text
    assert report.json()["experiment_id"] == experiment_id
    content = report.json()["content"]
    counts = {}
    for row in content["detail"]["by_template"]:
        counts[row["label"]] = counts.get(row["label"], 0) + row["n"]
    assert counts
    for label, count in counts.items():
        assert f"실행 기록 출처 (채점 완료 시행): {label} · 러너 기록 {count}건" in content["premises"]
    assert not any("플랫폼 기록" in note for note in content["premises"])
    assert any("측정 정확성을 보증하지 않습니다" in note for note in content["premises"])
    with connect() as conn:
        assert revoke(conn, agent_id)
    assert client.post("/runner/v1/lease", headers=auth).status_code == 401
