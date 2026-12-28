"""Opt-in smoke test for one public dev task; never runs paid calls by default."""

import json
import os
import socket
from threading import Thread
from time import monotonic, sleep

import psycopg
import pytest
import uvicorn
from conftest import ROOT
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from intake_demo_support import demo_db as demo_db
from intake_demo_support import drain_grading, post

from slotagent.api.eng_app import create_app
from slotagent.common.llm import ProviderModel
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine.eng_docker import DockerServer, DockerStdioConfig
from slotagent.engine.loop import Dependencies
from slotagent.intake.runner_credentials import issue
from slotagent.packs.loader import load_pack
from slotagent.runner_execute import execute, run_once

TASK_CODE = "DEPLOY_LATEST_SUCCESS-001"
BUDGET_KRW = 1000


@pytest.mark.skipif(os.environ.get("SLOTAGENT_RUNNER_LIVE") not in {"preflight", "run"},
                    reason="Explicit opt-in required for Runner live smoke")
def test_runner_live_dev_ab(demo_db, monkeypatch, tmp_path):
    mode = os.environ["SLOTAGENT_RUNNER_LIVE"]
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import run_pilot_1205 as pilot

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        for seed in sorted((ROOT / "backend/db/seeds").glob("*.sql")):
            conn.execute(seed.read_text(encoding="utf-8"))
        user_id = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES ('runner-live@example.test','Runner live smoke') RETURNING user_id"
        ).fetchone()[0]
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
        pack_id = load_pack(conn, pilot.PACK)
        # Only this ephemeral test database is locked, as in the existing pack integration tests.
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack_id,))
        task_id, split = conn.execute(
            """SELECT k.task_id,t.split FROM sa_tasks k JOIN sa_templates t USING(template_id)
               WHERE t.pack_version_id=%s AND k.code=%s""", (pack_id, TASK_CODE),
        ).fetchone()
        assert split == "dev"

    spec = pilot.agent_spec()
    request_file = tmp_path / "runner-spec.json"
    request_file.write_text(json.dumps({
        "name": "Runner live smoke", "domain_code": "it_ops",
        "version": {"connection_type": "runner", "control_level": "C2", **pilot.MODEL,
                    "instructions": (pilot.PACK / "practice/instructions.txt").read_text(encoding="utf-8"),
                    "spec": spec},
    }, ensure_ascii=False), encoding="utf-8")
    client = TestClient(create_app(connect))
    agent = post(client, "/api/agents", json.loads(request_file.read_text(encoding="utf-8")))
    slot = next(s for s in agent["slots"] if (s["service"], s["access"]) == pilot.SLOT)
    assert slot["comparable"]
    candidate = post(client, f"/api/slots/{slot['slot_id']}/candidates", {
        "label": "B", "name": "B (filtered tools)", "component_spec": pilot.components(spec)["B"],
    })
    req = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
           "pack_version_id": pack_id, "candidate_ids": [slot["baseline_candidate_id"], candidate["candidate_id"]],
           "split": "dev", "reps": 1, "budget_krw": BUDGET_KRW}
    proposal = post(client, "/api/experiments/plan-proposal", req)
    draft = post(client, "/api/experiments", {
        **{k: req[k] for k in ("agent_version_id", "slot_id", "pack_version_id", "reps", "budget_krw")},
        "candidates": req["candidate_ids"], "prereg": {**proposal["prereg"], "max_env_retries": 0},
        "plan": {**proposal["plan"], "tasks": [{"task_id": task_id, "batch_no": 1}]},
        "proposal": {"request": req, "as_of": proposal["as_of"]},
    })
    exp_id = draft["experiment_id"]
    signing_key = Ed25519PrivateKey.generate()
    with connect() as conn:
        token = issue(conn, agent["agent_id"], signing_key.public_key().public_bytes_raw())
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", token)
    auth = {"Authorization": f"Bearer {token}"}
    current = {"harness_version": HARNESS_VERSION}

    started = client.post(f"/api/experiments/{exp_id}/run")
    assert started.status_code == 200, started.text
    with connect() as conn:
        trials = conn.execute(
            """SELECT k.code,t.split,e.label FROM sa_trials r JOIN sa_tasks k USING(task_id)
               JOIN sa_templates t USING(template_id) JOIN sa_experiment_candidates e
               ON e.experiment_candidate_id=r.experiment_candidate_id WHERE r.experiment_id=%s ORDER BY e.label""",
            (exp_id,),
        ).fetchall()
        assert trials == [(TASK_CODE, "dev", "A"), (TASK_CODE, "dev", "B")]
    print(f"Preflight: pack={pilot.PACK.name}; experiment={exp_id}; task={TASK_CODE}; trials=2; budget={BUDGET_KRW} KRW")
    with connect() as conn:
        jobs = conn.execute(
            """SELECT DISTINCT r.record_source,j.kind FROM sa_trials r JOIN sa_jobs j
               ON j.payload->>'trial_id'=r.trial_id::text WHERE r.experiment_id=%s""", (exp_id,),
        ).fetchall()
        assert jobs == [("runner", "runner_trial")]
    assert client.post("/runner/v1/lease", headers=auth, json={"harness_version": "incompatible"}).status_code == 409

    def check_work(work):
        assert work["task"]["code"] == TASK_CODE and work["task"]["rep"] == 0
        assert work["lease"]["lease_attempt"] == 1 and work["trial"]["attempt"] == 1
        assert set(work["task"]["price"]) == {"in_per_1k_krw", "out_per_1k_krw"}

    if mode == "preflight":
        work = post(client, "/runner/v1/lease", current, headers=auth)
        check_work(work)
        lease = {k: work["lease"][k] for k in ("job_id", "lease_id")}
        assert client.post("/runner/v1/renew", headers=auth, json=lease).status_code == 204
        print(f"Runner lease: task={work['task']['code']}; rep=0; attempt=1; renew=204")
        return  # No external model or Docker calls.

    # Only take the OpenAI key from an explicitly selected local env file; never import its DB URL.
    if not os.environ.get("OPENAI_API_KEY") and os.environ.get("SLOTAGENT_RUNNER_ENV"):
        key = dotenv_values(os.environ["SLOTAGENT_RUNNER_ENV"]).get("OPENAI_API_KEY")
        if key:
            monkeypatch.setenv("OPENAI_API_KEY", key)
    assert os.environ.get("OPENAI_API_KEY"), "Set OPENAI_API_KEY or SLOTAGENT_RUNNER_ENV"
    image = os.environ.get("SLOTAGENT_RUNNER_IMAGE", "")
    assert image.startswith("sha256:") or "@sha256:" in image, "Use a pinned Docker image ID or digest"
    srv = pilot.server()
    expect = {k: srv[k] for k in ("server_id", "version", "fixture_hash", "legacy_fixture_hash", "exercise_fixture_hash")}
    stdio = DockerStdioConfig({srv["server_id"]: DockerServer(
        image, arguments=("--task-code", "{task_code}"), expect_manifest=expect,
    )}, scope="role4-runner-live", timeout_sec=30, startup_timeout_sec=60)
    print(f"MCP image={stdio.control.image_id(image)}; manifest version={srv['version']}")

    def no_unmanaged_tool(*_):
        raise AssertionError("A read tool must use the pinned MCP server")

    deps = Dependencies(ProviderModel(), no_unmanaged_tool)
    executions = []

    def run_work(work):
        check_work(work)
        executions.append(work["job"]["trial_id"])
        return execute(work, deps, stdio=stdio)

    def persisted_counts():
        with connect() as conn:
            return conn.execute(
                """SELECT (SELECT count(*) FROM sa_runner_receipts),
                          (SELECT count(*) FROM sa_spans),
                          (SELECT count(*) FROM sa_cost_ledger),
                          (SELECT coalesce(sum(cost_krw),0) FROM sa_cost_ledger)"""
            ).fetchone()

    # Exercise actual Runner HTTP, lease renewal thread, signed outbox and replay.
    server = uvicorn.Server(uvicorn.Config(create_app(connect), log_config=None, access_log=False, lifespan="off"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            receipts = []
            for label in ("A", "B"):
                outbox = tmp_path / f"runner-{label}.json"
                receipt = run_once(url, outbox, signing_key, run_work)
                assert receipt and outbox.exists()
                before = persisted_counts()
                assert run_once(url, outbox, signing_key, run_work) == receipt
                assert persisted_counts() == before
                receipts.append(receipt)
                print(f"Runner receipt={receipt}; replay=same; no duplicate spans/cost")
            assert len(executions) == 2 and len(set(executions)) == 2
            assert len({r["receipt_id"] for r in receipts}) == 2
            assert run_once(url, tmp_path / "no-work.json", signing_key, run_work) is None
        finally:
            server.should_exit = True
            thread.join(10)
        assert not thread.is_alive()
    with connect() as conn:
        read_names = [t["name"] for t in srv["tools"] if t["access"] == "read"]
        rows = conn.execute(
            """SELECT r.trial_id,r.status,r.run_outcome,r.cost_krw,
                      (SELECT count(*) FROM sa_spans s WHERE s.trial_id=r.trial_id AND s.kind='llm'),
                      (SELECT count(*) FROM sa_spans s WHERE s.trial_id=r.trial_id AND s.kind='tool'
                       AND s.name=ANY(%s) AND s.error IS NULL AND s.tool_result IS NOT NULL)
               FROM sa_trials r WHERE r.experiment_id=%s ORDER BY r.trial_id""", (read_names, exp_id),
        ).fetchall()
        print(f"Trial ID/status/outcome/cost/model spans/tool spans: {rows}")
        assert len(rows) == 2 and all(r[1] == "finished" and r[2] == "completed" and r[4] > 0 and r[5] > 0 for r in rows)
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM sa_runner_receipts").fetchone() == (2,)
        assert conn.execute("SELECT count(*) FROM sa_runner_assignments").fetchone() == (2,)
        assert conn.execute("SELECT DISTINCT record_source FROM sa_trials WHERE experiment_id=%s",
                            (exp_id,)).fetchall() == [("runner",)]
    drain_grading(connect)
    status = client.get(f"/api/experiments/{exp_id}/status").json()
    assert status["status"] == "done", status
    result = client.get(f"/api/experiments/{exp_id}/results?final=true")
    assert result.status_code == 200, result.text
    reports = result.json()["reports"]
    assert len(reports) == 1 and set(reports[0]) == {"report_id"}
    assert result.json()["primary_report_id"] == reports[0]["report_id"]
    print(f"Final report={reports[0]['report_id']}; total trials={status['trials_total']}")
