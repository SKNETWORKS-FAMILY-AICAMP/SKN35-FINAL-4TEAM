"""Execute one leased trial locally and submit a durable signed result."""

import argparse
import json
import sys
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from slotagent import runner_signing
from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import Price, ProviderModel
from slotagent.common.snapshot import HARNESS_VERSION, trial_seed
from slotagent.engine import fixed_tools
from slotagent.engine.loop import Dependencies, ToolEnvironmentError, run_agent
from slotagent.engine.tracing import Recorder


def _unconnected_tool(name, args, timeout_sec):
    raise RuntimeError("Trusted tool transport is not configured")


def execute(work: dict, deps: Dependencies, *, stdio=None) -> dict:
    """Run the engine using only the leased snapshot and supplied task context."""
    job, trial, lease = work["job"], work["trial"], work["lease"]
    if job["kind"] != "runner_trial":
        raise ValueError("Invalid job kind")
    contracts.validate("job_payload", job)
    snap = contracts.validate("config_snapshot", trial["config_snapshot"])
    if canonical_hash(snap) != trial["config_hash"]:
        raise ValueError("Configuration hash mismatch")
    if type(trial["attempt"]) is not int or trial["attempt"] < 1:
        raise ValueError("Invalid attempt")
    if type(lease["job_id"]) is not int or lease["job_id"] < 1 or not isinstance(lease["lease_id"], str) or not lease["lease_id"]:
        raise ValueError("Invalid lease")
    task = work["task"]
    if not isinstance(task["prompt"], str) or not task["prompt"].strip():
        raise ValueError("Invalid task prompt")
    if type(task["seed"]) is not int or type(task["rep"]) is not int or task["rep"] < 0:
        raise ValueError("Invalid task seed or repetition")
    price = task["price"]
    price = Price(Decimal(str(price["in_per_1k_krw"])), Decimal(str(price["out_per_1k_krw"])))
    execution = {"trial_id": job["trial_id"], "attempt": trial["attempt"], "job_id": lease["job_id"],
                 "lease_attempt": lease["lease_attempt"], "task_code": task.get("code")}
    if type(execution["lease_attempt"]) is not int or execution["lease_attempt"] < 1:
        raise ValueError("Invalid lease attempt")
    seed = trial_seed(task["seed"], task["rep"])
    with ExitStack() as stack:
        try:
            context = stdio.open(snap, execution=execution) if stdio is not None else nullcontext(deps.call_tool)
            call_tool = stack.enter_context(context)
        except ToolEnvironmentError as exc:
            # No model call has happened. Submit a contract-valid trace so the
            # platform can finish this lease and apply its existing retry policy.
            # Do not expose startup details: they can contain customer credentials.
            outcome = checks.run_outcome_for(exc.reason, work["prereg"])
            trace = Recorder(seed).finish(outcome, exc.reason, None)
            print("Runner MCP startup failed; submitting the trial outcome.", file=sys.stderr)
            return contracts.validate("trace", {**trace, "trial_id": job["trial_id"], "attempt": trial["attempt"]})
        result = run_agent(snap, task["prompt"], seed,
                           replace(deps, call_tool=call_tool, price=price), prereg=work["prereg"],
                           confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario"))
    return contracts.validate("trace", {**result.trace, "trial_id": job["trial_id"], "attempt": trial["attempt"]})


@contextmanager
def _renew_while_running(base_url, work):
    lease = work["lease"]
    body = {key: lease[key] for key in ("job_id", "lease_id")}
    stopped = Event()

    def renew():
        while not stopped.wait(20):
            try:
                runner_signing.request_local(base_url, "/runner/v1/renew", body)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {401, 404, 410}:
                    return
            except httpx.RequestError:
                continue

    thread = Thread(target=renew)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()


def run_once(base_url: str, outbox: Path, key: Ed25519PrivateKey, execute_work) -> dict | None:
    """Resume a saved submission before leasing any new work. Never rerun on upload failure."""
    if outbox.exists():
        submission = runner_signing.read_json(outbox)
        runner_signing.verify_submission(submission, key.public_key())
    else:
        work = runner_signing.request_local(base_url, "/runner/v1/lease", {"harness_version": HARNESS_VERSION})
        if work is None:
            return None
        started = datetime.now(UTC).isoformat()
        with _renew_while_running(base_url, work):
            trace = execute_work(work)
        finished = datetime.now(UTC).isoformat()
        submission = runner_signing.sign_submission(work, trace, key, started_at=started, finished_at=finished)
        runner_signing.write_json(outbox, submission)
    try:
        receipt = runner_signing.request_local(base_url, "/runner/v1/submit", submission)
    except runner_signing.RunnerVersionMismatch:
        rejected = outbox.with_name(f"{outbox.stem}.{uuid4().hex}.version-mismatch{outbox.suffix}")
        outbox.rename(rejected)
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 410:
            # The platform rejected this expired submission. Preserve the signed
            # evidence without blocking the next invocation from leasing work.
            expired = outbox.with_name(f"{outbox.stem}.{uuid4().hex}.expired{outbox.suffix}")
            outbox.rename(expired)
        raise
    if not isinstance(receipt, dict) or receipt.get("trial_id") != submission["payload"]["trace"]["trial_id"]:
        raise ValueError("Invalid receipt; keep the outbox for reconciliation")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--outbox", type=Path, required=True, help="Unique file for this trial; retain until receipt is reconciled")
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--stdio", type=Path, help="Trusted local or Docker MCP configuration")
    args = parser.parse_args()
    try:
        key = load_pem_private_key(args.private_key.read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Expected Ed25519 key")
        from slotagent.workers.eng_serve import load_stdio

        stdio = load_stdio(args.stdio) if args.stdio else None

        def run(work):
            tools = work["trial"]["config_snapshot"]["tools"]
            if stdio is None and any(t["access"] == "read" and not fixed_tools.is_fixed_read(t) for t in tools):
                raise ValueError("Trusted stdio configuration is required")
            return execute(work, Dependencies(ProviderModel(), _unconnected_tool), stdio=stdio)

        receipt = run_once(args.base_url, args.outbox, key, run)
        print("No work available" if receipt is None else json.dumps(receipt, ensure_ascii=True))
    except runner_signing.RunnerVersionMismatch:
        parser.exit(1, "Runner version mismatch (HTTP 409). Match the platform and Runner versions.\n")
    except (OSError, ValueError, TypeError, KeyError, InvalidSignature, httpx.HTTPError) as exc:
        parser.exit(1, f"Runner failed ({type(exc).__name__}); retain any outbox file.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
