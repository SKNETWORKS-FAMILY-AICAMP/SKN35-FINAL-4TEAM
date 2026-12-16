"""FastAPI entry point for a single explicitly configured Runner pilot."""

import base64
import os
from functools import partial
from secrets import compare_digest
from typing import Annotated

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import Header, Response

from slotagent.api.eng_app import create_app
from slotagent.api.intake_runner import Runner, _error, submit_router
from slotagent.common import db
from slotagent.intake.runner_pilot import lease_pilot_work
from slotagent.intake.runner_submission import submission_transactions


def create_runner_app(connect, authenticate, experiment_id):
    app = create_app(connect)
    router = submit_router(authenticate, submission_transactions(connect))

    @router.post("/lease")
    def lease(authorization: Annotated[str | None, Header()] = None):
        scheme, _, token = (authorization or "").partition(" ")
        runner = authenticate(token) if scheme.lower() == "bearer" and token else None
        if runner is None:
            return _error(401, "runner_unauthorized")
        with connect() as conn:
            work = lease_pilot_work(conn, runner.runner_id, experiment_id)
        return Response(status_code=204) if work is None else work

    app.include_router(router)
    return app


def create_pilot_app():
    token = os.getenv("SLOTAGENT_RUNNER_TOKEN", "")
    if len(token) < 32 or not token.isascii() or not all(33 <= ord(c) <= 126 for c in token):
        raise ValueError("Configure a Runner bearer token of at least 32 ASCII characters")
    runner_id = int(os.environ["SLOTAGENT_RUNNER_ID"])
    experiment_id = int(os.environ["SLOTAGENT_RUNNER_EXPERIMENT_ID"])
    if min(runner_id, experiment_id) < 1:
        raise ValueError("Runner and experiment IDs must be positive")
    raw_key = base64.b64decode(os.environ["SLOTAGENT_RUNNER_PUBLIC_KEY"], validate=True)
    runner = Runner(runner_id, Ed25519PublicKey.from_public_bytes(raw_key))

    def authenticate(presented):
        return runner if compare_digest(token.encode(), presented.encode()) else None

    return create_runner_app(partial(db.connect, autocommit=True), authenticate, experiment_id)
