import copy
from pathlib import Path

import httpx
import pytest
from conftest import load
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_intake_runner_execute import work_item

from slotagent import runner, runner_execute, runner_run, runner_signing
from slotagent.runner_diagnostics import RunnerDiagnosticError
from slotagent.runner_profiles import Profile

ORIGIN = "https://example.test"


class Gateway:
    def __init__(self, key, count=2):
        self.key = key
        self.jobs = []
        for index in range(count):
            item = copy.deepcopy(work_item())
            item["job"]["trial_id"] += index
            item["lease"]["job_id"] += index
            item["lease"]["lease_id"] += str(index)
            self.jobs.append(item)
        self.calls = []
        self.executions = []
        self.submissions = []
        self.error = None
        self.receipt = None

    def execute(self, item):
        self.executions.append(item["job"]["trial_id"])
        return {**load("trace.json"), "trial_id": item["job"]["trial_id"], "attempt": item["trial"]["attempt"]}

    def request(self, base_url, route, body):
        self.calls.append(route)
        if route == "/runner/v1/lease":
            return self.jobs.pop(0) if self.jobs else None
        assert route == "/runner/v1/submit"
        runner_signing.verify_submission(body, self.key.public_key())
        self.submissions.append(body)
        if self.error:
            raise self.error
        trial = body["payload"]["trace"]["trial_id"]
        return self.receipt if self.receipt is not None else {"receipt_id": trial, "trial_id": trial}


@pytest.fixture
def gateway():
    return Gateway(Ed25519PrivateKey.generate())


def drain(gateway, tmp_path, **kwargs):
    return runner_run.run_all(ORIGIN, gateway.key, gateway.execute, request=gateway.request, root=tmp_path, **kwargs)


def scope(gateway, tmp_path):
    return runner_run.outbox_scope(ORIGIN, gateway.key, tmp_path)


def test_drain_and_archive_then_empty(gateway, tmp_path, capsys):
    assert drain(gateway, tmp_path) == {"recovered": 0, "submitted": 2}
    assert gateway.executions == [1201, 1202]
    assert len(list(scope(gateway, tmp_path).glob("*.submitted.json"))) == 2
    assert not list(scope(gateway, tmp_path).glob("*.pending.json"))
    assert drain(gateway, tmp_path) == {"recovered": 0, "submitted": 0}
    assert len(gateway.submissions) == 2
    assert "No work available" in capsys.readouterr().out


def test_failed_upload_recovers_exact_submission_before_lease(gateway, tmp_path):
    gateway.error = httpx.ReadTimeout("lost acknowledgement")
    with pytest.raises(httpx.ReadTimeout):
        drain(gateway, tmp_path)
    pending, = scope(gateway, tmp_path).glob("*.pending.json")
    original = pending.read_bytes()
    assert gateway.executions == [1201]
    gateway.calls.clear()
    gateway.error = None
    assert drain(gateway, tmp_path, max_jobs=1) == {"recovered": 1, "submitted": 1}
    assert gateway.calls == ["/runner/v1/submit", "/runner/v1/lease", "/runner/v1/submit"]
    assert gateway.submissions[0] == gateway.submissions[1]
    assert pending.with_name(pending.name.replace(".pending.", ".submitted.")).read_bytes() == original
    assert gateway.executions == [1201, 1202]


def test_bad_receipt_preserves_and_stops(gateway, tmp_path):
    gateway.receipt = {"trial_id": 1201, "receipt_id": True}
    with pytest.raises(RunnerDiagnosticError, match="Saved submission"):
        drain(gateway, tmp_path)
    assert len(list(scope(gateway, tmp_path).glob("*.pending.json"))) == 1
    assert gateway.executions == [1201]


@pytest.mark.parametrize("status, code, suffix", [(410, "lease_expired", "expired"), (409, "runner_version_mismatch", "version-mismatch")])
def test_terminal_rejection_preserves_and_stops(gateway, tmp_path, status, code, suffix):
    req = httpx.Request("POST", ORIGIN)
    resp = httpx.Response(status, request=req, json={"code": code})
    error_type = runner_signing.RunnerVersionMismatch if status == 409 else httpx.HTTPStatusError
    gateway.error = error_type(code, request=req, response=resp)
    with pytest.raises(error_type):
        drain(gateway, tmp_path)
    archived, = scope(gateway, tmp_path).glob(f"*.{suffix}.json")
    assert len(archived.name.removesuffix(f".{suffix}.json")) == 32
    assert runner_signing.read_json(archived) == gateway.submissions[0]
    assert not list(scope(gateway, tmp_path).glob("*.pending.json"))
    gateway.error = None
    assert drain(gateway, tmp_path)["submitted"] == 1


def test_terminal_archive_collision_preserves_both(gateway, tmp_path):
    gateway.error = httpx.ReadTimeout("lost acknowledgement")
    with pytest.raises(httpx.ReadTimeout):
        drain(gateway, tmp_path)
    pending, = scope(gateway, tmp_path).glob("*.pending.json")
    original = pending.read_bytes()
    archive = pending.with_name(pending.name.removesuffix(".pending.json") + ".version-mismatch.json")
    archive.write_bytes(b"existing evidence")
    req = httpx.Request("POST", ORIGIN)
    response = httpx.Response(409, request=req, json={"code": "runner_version_mismatch"})
    gateway.error = runner_signing.RunnerVersionMismatch("runner_version_mismatch", request=req, response=response)
    with pytest.raises(RunnerDiagnosticError) as err:
        drain(gateway, tmp_path)
    assert err.value.code == "OUTBOX_UNSAFE"
    assert pending.read_bytes() == original
    assert archive.read_bytes() == b"existing evidence"
    assert gateway.executions == [1201]


def test_corrupt_pending_blocks_new_work(gateway, tmp_path):
    path = scope(gateway, tmp_path) / "corrupt.pending.json"
    path.write_text("not json", encoding="utf-8")
    path.chmod(0o600)
    with pytest.raises(RunnerDiagnosticError) as err:
        drain(gateway, tmp_path)
    assert err.value.code == "OUTBOX_INVALID"
    assert not gateway.calls
    assert path.read_text(encoding="utf-8") == "not json"


def test_limit_and_scope_isolation(gateway, tmp_path):
    assert drain(gateway, tmp_path, max_jobs=1)["submitted"] == 1
    assert gateway.calls == ["/runner/v1/lease", "/runner/v1/submit"]
    path = scope(gateway, tmp_path)
    assert path != runner_run.outbox_scope("https://other.test", gateway.key, tmp_path)
    assert path != runner_run.outbox_scope(ORIGIN, Ed25519PrivateKey.generate(), tmp_path)
    assert path == runner_run.outbox_scope(ORIGIN + "/", gateway.key, tmp_path)


def test_concurrent_run_refused_and_lock_reusable(gateway, tmp_path):
    with runner_run._exclusive_run(scope(gateway, tmp_path)):
        with pytest.raises(RunnerDiagnosticError) as err:
            drain(gateway, tmp_path)
        assert err.value.code == "OUTBOX_BUSY"
        assert not gateway.calls
    assert drain(gateway, tmp_path)["submitted"] == 2


def test_archive_failure_replays_without_execution(gateway, tmp_path, monkeypatch):
    rename = Path.rename
    with monkeypatch.context() as patch:
        def fail(src, dst):
            raise PermissionError("archive blocked")
        patch.setattr(Path, "rename", fail)
        with pytest.raises(PermissionError):
            drain(gateway, tmp_path)
    assert Path.rename == rename
    assert drain(gateway, tmp_path)["recovered"] == 1
    assert gateway.executions == [1201, 1202]


def test_atomic_write_does_not_overwrite(tmp_path):
    path = tmp_path / "result.json"
    runner_signing.write_json(path, {"first": 1})
    with pytest.raises(FileExistsError):
        runner_signing.write_json(path, {"second": 2})
    assert runner_signing.read_json(path) == {"first": 1}
    assert not list(tmp_path.glob(".runner-write-*"))


def test_unified_cli_dispatch_and_help(monkeypatch, capsys):
    monkeypatch.setattr(runner_run, "main", lambda argv: argv)
    assert runner.main(["run", "--max-jobs", "2"]) == ["--max-jobs", "2"]
    with pytest.raises(SystemExit) as err:
        runner.main(["--help"])
    assert err.value.code == 0
    assert "{login,doctor,run,cli}" in capsys.readouterr().out


def test_run_cli_uses_default_profile_and_saved_token(tmp_path, monkeypatch, capsys):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "wrong-env-token")

    def profile(name, origin):
        assert (name, origin) == ("default", ORIGIN)
        return Profile(ORIGIN, 1, "saved-test-token", key)

    def request(base_url, route, body, *, token):
        assert (base_url, route, token) == (ORIGIN, "/runner/v1/lease", "saved-test-token")
        return None

    monkeypatch.setattr(runner_execute, "load_profile", profile)
    monkeypatch.setattr(runner_signing, "request_local", request)
    assert runner.main(["run", "--base-url", ORIGIN, "--outbox-dir", str(tmp_path)]) == 0
    assert "No work available" in capsys.readouterr().out


def test_conflict_does_not_lease_again(gateway, tmp_path):
    req = httpx.Request("POST", ORIGIN)
    resp = httpx.Response(409, request=req, json={"code": "submission_conflict"})
    gateway.error = httpx.HTTPStatusError("conflict", request=req, response=resp)
    with pytest.raises(httpx.HTTPStatusError):
        drain(gateway, tmp_path)
    gateway.calls.clear()
    with pytest.raises(httpx.HTTPStatusError):
        drain(gateway, tmp_path)
    assert gateway.calls == ["/runner/v1/submit"]
    assert gateway.executions == [1201]
    assert len(list(scope(gateway, tmp_path).glob("*.pending.json"))) == 1
