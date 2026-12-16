"""Runner submit route. The platform supplies authentication and a transactional store."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Annotated, Literal, NamedTuple, Protocol, TypedDict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from slotagent.common import contracts, queue
from slotagent.common.hashing import canonical_hash
from slotagent.runner_signing import verify_submission

Id = Annotated[int, Field(gt=0, le=2**63 - 1)]
Hash = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
HarnessVersion = Annotated[str, Field(min_length=1, max_length=128)]


class SignedFieldModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Lease(SignedFieldModel):
    job_id: Id
    lease_id: Annotated[str, Field(min_length=1)]


class Payload(SignedFieldModel):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    lease: Lease
    started_at: str
    finished_at: str
    config_hash: Hash
    harness_version: HarnessVersion | None = None
    trace: dict


class Signature(SignedFieldModel):
    algorithm: Literal["Ed25519"]
    key_id: Hash
    value_base64: Annotated[str, Field(min_length=88, max_length=88)]


class Submission(SignedFieldModel):
    payload: Payload
    signature: Signature


class Runner(NamedTuple):
    runner_id: int
    public_key: Ed25519PublicKey


class Receipt(TypedDict):
    receipt_id: int
    trial_id: int


class Accepted(NamedTuple):
    runner_id: int
    payload_hash: str
    receipt: Receipt


class SubmissionTransaction(Protocol):
    def find_receipt(self) -> Accepted | None:
        """Read the receipt for the trial and attempt locked by the transaction."""
        ...

    def check_lease(
        self, runner_id: int, payload: Payload,
    ) -> Literal["active", "expired", "invalid", "version_mismatch"]:
        """Check server-owned assignment, identity, configuration hash and current lease."""
        ...

    def accept(self, runner_id: int, submission: Submission, payload_hash: str) -> Receipt:
        """Save the trace and receipt, finish the trial and queue job, and invoke the grading hook."""
        ...


OpenTransaction = Callable[[int, int], AbstractContextManager[SubmissionTransaction]]


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status)


def authenticated_runner(authenticate, authorization):
    scheme, _, token = (authorization or "").partition(" ")
    return authenticate(token) if scheme.lower() == "bearer" and token else None


def submit_router(
    authenticate: Callable[[str], Runner | None],
    open_transaction: OpenTransaction,
) -> APIRouter:
    """Build the route with an adapter that serializes each trial/attempt through commit.

    The transaction must lock even when no receipt exists and discard partial writes on failure.
    Authentication resolves the runner and its registered public key on the server.
    """
    router = APIRouter(prefix="/runner/v1")

    @router.post("/submit", response_model=Receipt)
    def submit(submission: Submission, authorization: Annotated[str | None, Header()] = None):
        runner = authenticated_runner(authenticate, authorization)
        if runner is None:
            return _error(401, "runner_unauthorized")

        payload = submission.payload
        trial_id, attempt = payload.trace.get("trial_id"), payload.trace.get("attempt")
        if type(trial_id) is not int or not 0 < trial_id < 2**63 or type(attempt) is not int or not 0 < attempt < 2**31:
            return _error(422, "invalid_submission")
        try:
            start, end = datetime.fromisoformat(payload.started_at), datetime.fromisoformat(payload.finished_at)
            if start.utcoffset() is None or end.utcoffset() is None or end < start:
                raise ValueError("Invalid execution timestamps")
            contracts.validate("trace", payload.trace)
            # Legacy signed documents may be replayed for their existing receipts.
            signed_document = submission.model_dump(exclude_unset=True)
            payload_hash = canonical_hash(signed_document["payload"])
        except (ValueError, OverflowError, RecursionError):
            return _error(422, "invalid_submission")
        try:
            verify_submission(signed_document, runner.public_key)
        except (InvalidSignature, ValueError):
            return _error(403, "signature_invalid")

        try:
            with open_transaction(trial_id, attempt) as transaction:
                existing = transaction.find_receipt()
                if existing is not None:
                    if existing.runner_id != runner.runner_id:
                        return _error(404, "assignment_not_found")
                    if existing.payload_hash != payload_hash:
                        return _error(409, "submission_conflict")
                    return existing.receipt

                lease = transaction.check_lease(runner.runner_id, payload)
                if lease == "expired":
                    return _error(410, "lease_expired")
                if lease == "version_mismatch":
                    return _error(409, "runner_version_mismatch")
                if lease != "active":
                    return _error(404, "assignment_not_found")
                receipt = transaction.accept(runner.runner_id, submission, payload_hash)
        except queue.LeaseLost:
            # finish may detect expiration after the first check. Respond only after rollback.
            return _error(410, "lease_expired")
        return receipt

    return router
