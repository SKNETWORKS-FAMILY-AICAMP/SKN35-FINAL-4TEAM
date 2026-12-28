import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Lock

import pytest
from conftest import load
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_intake_runner_execute import work_item

from slotagent.api.intake_runner import Accepted, Runner, submit_router
from slotagent.common.hashing import canonical_hash
from slotagent.runner_signing import sign_submission, signing_bytes

AUTH = {"Authorization": "Bearer runner-token"}
RECEIPT = {"receipt_id": 1, "trial_id": 1201}


class Store:
    def __init__(self, work):
        self.work = work
        self.lock = Lock()
        self.accepted = None
        self.writes = 0
        self.checks = 0
        self.expired = False
        self.fail_commit = False

    @contextmanager
    def transaction(self, trial_id, attempt):
        assert (trial_id, attempt) == (1201, 1)
        with self.lock:
            self.pending = None
            yield self
            if self.pending is not None:
                if self.fail_commit:
                    raise RuntimeError("commit failed")
                self.accepted = self.pending
                self.writes += 1

    def find_receipt(self):
        return self.accepted

    def check_lease(self, runner_id, payload):
        self.checks += 1
        if (runner_id, payload.lease.job_id, payload.lease.lease_id, payload.config_hash) != (
            101, self.work["lease"]["job_id"], self.work["lease"]["lease_id"], self.work["trial"]["config_hash"]
        ):
            return "invalid"
        return "expired" if self.expired else "active"

    def accept(self, runner_id, submission, payload_hash):
        self.pending = Accepted(runner_id, payload_hash, RECEIPT)
        return RECEIPT


@pytest.fixture
def runner_api():
    work = work_item()
    key = Ed25519PrivateKey.generate()
    store = Store(work)
    app = FastAPI()
    runners = {"runner-token": Runner(101, key.public_key()), "other-token": Runner(102, key.public_key())}
    app.include_router(submit_router(runners.get, store.transaction))

    def signed(finished_at="2026-12-15T10:00:04Z", *, legacy=False):
        trace = {**load("trace.json"), "trial_id": 1201, "attempt": 1}
        document = sign_submission(work, trace, key, started_at="2026-12-15T10:00:00Z", finished_at=finished_at)
        if legacy:
            del document["payload"]["harness_version"]
            signature = key.sign(signing_bytes(document["payload"]))
            document["signature"]["value_base64"] = base64.b64encode(signature).decode("ascii")
        return document

    return TestClient(app, raise_server_exceptions=False), signed, store


def test_retry_returns_same_receipt_after_expiry_and_changed_submission_conflicts(runner_api):
    client, signed, store = runner_api
    payload = signed()
    first = client.post("/runner/v1/submit", json=payload, headers=AUTH)
    assert (first.status_code, first.json()) == (200, RECEIPT)

    store.expired = True
    retried = client.post("/runner/v1/submit", json=payload, headers=AUTH)
    assert (retried.status_code, retried.json()) == (200, RECEIPT)
    conflict = client.post("/runner/v1/submit", json=signed("2026-12-15T10:00:05Z"), headers=AUTH)
    assert (conflict.status_code, conflict.json()) == (409, {"code": "submission_conflict"})
    unrelated = client.post("/runner/v1/submit", json=payload, headers={"Authorization": "Bearer other-token"})
    assert unrelated.status_code == 404
    assert store.writes == store.checks == 1


def test_expired_first_submit_returns_gone(runner_api):
    client, signed, store = runner_api
    store.expired = True
    response = client.post("/runner/v1/submit", json=signed(), headers=AUTH)
    assert (response.status_code, response.json()) == (410, {"code": "lease_expired"})
    assert store.writes == 0


def test_legacy_signed_submission_can_retrieve_saved_receipt(runner_api):
    client, signed, store = runner_api
    document = signed(legacy=True)
    store.accepted = Accepted(101, canonical_hash(document["payload"]), RECEIPT)
    store.expired = True
    response = client.post("/runner/v1/submit", json=document, headers=AUTH)
    assert (response.status_code, response.json()) == (200, RECEIPT)
    assert store.writes == store.checks == 0


def test_auth_and_signature_checked_before_returning_existing_receipt(runner_api):
    client, signed, store = runner_api
    payload = signed()
    assert client.post("/runner/v1/submit", json=payload, headers=AUTH).status_code == 200
    assert client.post("/runner/v1/submit", json=payload).status_code == 401
    payload["payload"]["finished_at"] = "2026-12-15T10:00:05Z"
    rejected = client.post("/runner/v1/submit", json=payload, headers=AUTH)
    assert (rejected.status_code, rejected.json()) == (403, {"code": "signature_invalid"})
    assert store.writes == store.checks == 1


def test_failed_commit_cannot_return_a_receipt(runner_api):
    client, signed, store = runner_api
    payload = signed()
    store.fail_commit = True
    assert client.post("/runner/v1/submit", json=payload, headers=AUTH).status_code == 500
    assert store.accepted is None
    store.fail_commit = False
    retry = client.post("/runner/v1/submit", json=payload, headers=AUTH)
    assert (retry.status_code, retry.json()) == (200, RECEIPT)
    assert store.writes == 1


def test_simultaneous_identical_requests_share_one_receipt(runner_api):
    client, signed, store = runner_api
    payload = signed()
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=5)
        response = client.post("/runner/v1/submit", json=payload, headers=AUTH)
        return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(submit) for _ in range(2)]
        assert [call.result(timeout=10) for call in calls] == [(200, RECEIPT), (200, RECEIPT)]
    assert store.writes == store.checks == 1
