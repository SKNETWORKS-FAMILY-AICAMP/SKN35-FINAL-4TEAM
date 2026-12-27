import copy
import json
import sys
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from conftest import load
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from eng_write_examples import snapshot
from test_eng_worker import dependencies

from slotagent import runner_signing
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import FakeModel, Reply
from slotagent.common.snapshot import HARNESS_VERSION, trial_seed
from slotagent.engine.eng_stdio import TASK_CODE, LocalStdioConfig
from slotagent.engine.loop import Dependencies, ToolEnvironmentError
from slotagent.runner_execute import execute, run_once
from slotagent.runner_signing import RunnerVersionMismatch, verify_submission


def work_item():
    snap = snapshot()
    return {
        "job": {"schema_version": 1, "kind": "runner_trial", "trial_id": 1201},
        "lease": {"job_id": 401, "lease_id": "runner:101#example", "lease_attempt": 3},
        "trial": {"attempt": 1, "config_snapshot": snap, "config_hash": canonical_hash(snap)},
        "prereg": load("experiment.json")["prereg"],
        "task": {"code": "DEPLOY_LATEST_SUCCESS-001", "prompt": "연습 문항", "seed": 1, "rep": 0,
                 "price": {"in_per_1k_krw": 0, "out_per_1k_krw": 0}},
    }


def test_execute_rejects_changed_snapshot_before_model_call():
    work = copy.deepcopy(work_item())
    work["trial"]["config_hash"] = "sha256:" + "0" * 64
    model = FakeModel([Reply(text='{"answer":"ok"}')])
    with pytest.raises(ValueError, match="hash"):
        execute(work, Dependencies(model, lambda *args: ""))
    assert model.requests == []


@pytest.mark.parametrize("missing_price", [False, True])
def test_execute_uses_leased_prices_for_each_role_model(missing_price):
    """Runner unit regression without a database or external model calls."""
    from test_eng_roles import snapshot as role_snapshot
    from test_eng_roles import with_roles

    work = work_item()
    snap = role_snapshot(with_roles(r1={"model": "other-model"}))
    work["trial"].update(config_snapshot=snap, config_hash=canonical_hash(snap))
    main_model = snap["model"]["name"]
    work["task"].pop("price")
    work["task"]["prices"] = {main_model: {"in_per_1k_krw": 1, "out_per_1k_krw": 0}}
    if not missing_price:
        work["task"]["prices"]["other-model"] = {"in_per_1k_krw": 10, "out_per_1k_krw": 0}
    model = FakeModel([Reply(text="앞", in_tokens=1000, out_tokens=0),
                       Reply(text="끝", in_tokens=1000, out_tokens=0)])
    deps = Dependencies(model, lambda *_: "[]")
    if missing_price:
        with pytest.raises(ValueError, match="Missing price for a role model"):
            execute(work, deps)
        assert model.requests == []
    else:
        trace = execute(work, deps)
        assert trace["run_outcome"] == "completed"
        assert [r["model"] for r in model.requests] == [main_model, "other-model"]
        assert trace["usage"]["cost_krw"] == 11


def test_startup_failure_submits_signed_environment_trace_without_model_call(tmp_path, monkeypatch, capsys):
    work, key = work_item(), Ed25519PrivateKey.generate()
    model = FakeModel([Reply(text='{"answer":"ok"}')])
    requests, submissions = [], []

    class BrokenContext:
        def __enter__(self):
            raise ToolEnvironmentError(detail="private credential must not appear")

        def __exit__(self, *args):
            return False

    class Stdio:
        def open(self, snap, *, execution):
            return BrokenContext()

    def request(_base_url, route, body):
        requests.append(route)
        if route == "/runner/v1/lease":
            return work
        assert route == "/runner/v1/submit"
        verify_submission(body, key.public_key())
        submissions.append(body)
        return {"receipt_id": 1, "trial_id": work["job"]["trial_id"]}

    monkeypatch.setattr(runner_signing, "request_local", request)
    outbox = tmp_path / "submission.json"
    def run(item):
        return execute(item, Dependencies(model, lambda *args: ""), stdio=Stdio())

    assert run_once("http://127.0.0.1:8000", outbox, key, run)["receipt_id"] == 1
    assert requests == ["/runner/v1/lease", "/runner/v1/submit"]
    trace = submissions[0]["payload"]["trace"]
    assert trace["run_outcome"] == "env_error"
    assert trace["outcome_reason"] == "env_mcp_server_down"
    assert trace["final_answer"] is None
    assert trace["spans"] == trace["write_intents"] == model.requests == []
    assert all(value == 0 for value in trace["usage"].values())
    assert "private credential" not in outbox.read_text(encoding="utf-8")
    message = capsys.readouterr().err
    assert "MCP startup failed" in message and "private credential" not in message


@pytest.mark.parametrize("code", ["DEPLOY_LATEST_SUCCESS-001", "DEPLOY_LATEST_SUCCESS-002"])
def test_execute_binds_leased_task_code_in_stdio_argv(code):
    work = work_item()
    work["task"]["code"] = code
    tools = [
        {"name": tool["name"], "inputSchema": tool["parameters"]}
        for tool in work["trial"]["config_snapshot"]["tools"]
        if tool["access"] == "read" and tool["origin"] == "mcp:github"
    ]
    server = Path(__file__).with_name("eng_stdio_server.py")
    stdio = LocalStdioConfig({"github": [
        sys.executable, "-u", str(server), json.dumps({"tools": tools, "mode": "echo_argv"}),
        "--task-code", TASK_CODE,
    ]})
    deps = dependencies()
    trace = execute(work, deps, stdio=stdio)
    assert trace["run_outcome"] == "completed"
    assert json.loads(deps.model.requests[1]["messages"][-1]["content"]) == ["--task-code", code]


def test_execute_sign_submit_and_resume_without_rerun(tmp_path, monkeypatch):
    work, key = work_item(), Ed25519PrivateKey.generate()
    received, leases, submissions, executions = [], [], [], []
    reject_version = False

    class Gateway(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer local-test-token":
                self.send_error(401)
                return
            if self.path == "/runner/v1/lease":
                requested = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert requested == {"harness_version": HARNESS_VERSION}
                leases.append(True)
                body, status = work, 200
            elif self.path == "/runner/v1/submit":
                submission = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                verify_submission(submission, key.public_key())
                submissions.append(submission)
                if reject_version:
                    body, status = {"code": "runner_version_mismatch"}, 409
                elif len(submissions) == 1:
                    body, status = {}, 503
                else:
                    received.append(submission)
                    body, status = {"receipt_id": 1, "trial_id": 1201}, 200
            else:
                self.send_error(404)
                return
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "local-test-token")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    outbox = tmp_path / "submission.json"

    def run(work):
        executions.append(True)
        model = FakeModel([Reply(text='{"answer":"ok"}')] * 20)

        class Stdio:
            def open(self, snap, *, execution):
                assert execution == {
                    "trial_id": 1201, "attempt": 1, "job_id": 401, "lease_attempt": 3,
                    "task_code": work["task"]["code"],
                }
                return nullcontext(lambda *args: "[]")

        trace = execute(work, Dependencies(model, lambda *args: ""), stdio=Stdio())
        assert model.requests[0]["seed"] == trial_seed(work["task"]["seed"], 0)
        return trace

    try:
        with pytest.raises(httpx.HTTPStatusError):
            run_once(url, outbox, key, run)
        assert outbox.exists()
        assert run_once(url, outbox, key, run) == {"receipt_id": 1, "trial_id": 1201}
        assert len(leases) == len(executions) == len(received) == 1
        assert submissions[0] == submissions[1]
        assert submissions[0]["payload"]["harness_version"] == HARNESS_VERSION
        reject_version = True
        with pytest.raises(RunnerVersionMismatch):
            run_once(url, outbox, key, run)
        assert not outbox.exists()
        rejected, = tmp_path.glob("submission.*.version-mismatch.json")
        assert json.loads(rejected.read_text(encoding="utf-8")) == submissions[0]
        assert len(leases) == len(executions) == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("retry_before_expiry", [False, True])
def test_expired_submission_is_preserved_and_next_run_leases_work(tmp_path, monkeypatch, retry_before_expiry):
    key = Ed25519PrivateKey.generate()
    first = work_item()
    second = copy.deepcopy(first)
    second["job"]["trial_id"] = 1202
    second["lease"].update(job_id=402, lease_id="runner:101#next")
    work = iter([first, second])
    responses = iter(([503] if retry_before_expiry else []) + [410, 200])
    leases, executions, submissions = [], [], []
    outbox = tmp_path / "submission.json"
    url = "http://127.0.0.1:8000"

    def request(_base_url, route, body):
        if route == "/runner/v1/lease":
            item = next(work)
            leases.append(item["job"]["trial_id"])
            return item
        assert route == "/runner/v1/submit"
        verify_submission(body, key.public_key())
        submissions.append(body)
        status = next(responses)
        response = httpx.Response(status, request=httpx.Request("POST", url + route),
                                  json={"code": "lease_expired"} if status == 410 else {})
        response.raise_for_status()
        return {"receipt_id": 2, "trial_id": 1202}

    def run(item):
        trial_id = item["job"]["trial_id"]
        executions.append(trial_id)
        return {**load("trace.json"), "trial_id": trial_id, "attempt": item["trial"]["attempt"]}

    monkeypatch.setattr(runner_signing, "request_local", request)
    if retry_before_expiry:
        with pytest.raises(httpx.HTTPStatusError) as error:
            run_once(url, outbox, key, run)
        assert error.value.response.status_code == 503
        assert outbox.exists()
        saved_bytes = outbox.read_bytes()

    with pytest.raises(httpx.HTTPStatusError) as error:
        run_once(url, outbox, key, run)
    assert error.value.response.status_code == 410
    assert not outbox.exists()
    expired, = tmp_path.glob("submission.*.expired.json")
    assert json.loads(expired.read_text(encoding="utf-8")) == submissions[0]
    if retry_before_expiry:
        assert expired.read_bytes() == saved_bytes
        assert submissions[0] == submissions[1]
    assert leases == executions == [1201]

    assert run_once(url, outbox, key, run) == {"receipt_id": 2, "trial_id": 1202}
    assert leases == executions == [1201, 1202]
    assert expired.exists()
    assert json.loads(outbox.read_text(encoding="utf-8")) == submissions[-1]
