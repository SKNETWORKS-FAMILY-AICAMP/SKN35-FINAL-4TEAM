"""Runner routes mounted by the regular SlotAgent API."""

from typing import Annotated

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import Header, Response

from slotagent.api.intake_runner import (
    HarnessVersion,
    Lease,
    Runner,
    SignedFieldModel,
    _error,
    authenticated_runner,
    submit_router,
)
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.intake.runner_credentials import token_hash
from slotagent.intake.runner_lease import lease_work, renew_work
from slotagent.intake.runner_submission import submission_transactions


class LeaseRequest(SignedFieldModel):
    harness_version: HarnessVersion


def runner_router(connect):
    def authenticate(token):
        with connect() as conn:
            row = conn.execute(
                """SELECT agent_id, runner_public_key FROM sa_agents
                   WHERE runner_token_hash=%s AND runner_token_revoked_at IS NULL AND runner_public_key IS NOT NULL""",
                (token_hash(token),),
            ).fetchone()
        if row is not None:
            return Runner(row[0], Ed25519PublicKey.from_public_bytes(row[1]))
        return None

    router = submit_router(authenticate, submission_transactions(connect))

    @router.post("/lease")
    def lease(body: LeaseRequest | None = None, authorization: Annotated[str | None, Header()] = None):
        runner = authenticated_runner(authenticate, authorization)
        if runner is None:
            return _error(401, "runner_unauthorized")
        if body is None or body.harness_version != HARNESS_VERSION:
            return _error(409, "runner_version_mismatch")
        with connect() as conn:
            work = lease_work(conn, runner.runner_id)
        return Response(status_code=204) if work is None else work

    @router.post("/renew", status_code=204)
    def renew(lease: Lease, authorization: Annotated[str | None, Header()] = None) -> Response:
        runner = authenticated_runner(authenticate, authorization)
        if runner is None:
            return _error(401, "runner_unauthorized")
        with connect() as conn:
            renewed = renew_work(conn, runner.runner_id, lease.job_id, lease.lease_id)
        if renewed is None:
            return _error(404, "assignment_not_found")
        return Response(status_code=204) if renewed else _error(410, "lease_expired")

    return router
