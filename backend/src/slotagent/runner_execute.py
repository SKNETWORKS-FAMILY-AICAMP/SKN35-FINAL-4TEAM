"""Execute one leased trial locally and submit a durable signed result."""

import argparse
import json
import re
import sys
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from ipaddress import ip_address
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from slotagent import runner_signing
from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import Price, ProviderModel
from slotagent.common.snapshot import HARNESS_VERSION, model_names, trial_seed
from slotagent.engine import fixed_tools
from slotagent.engine.loop import Dependencies, ToolEnvironmentError, run_agent
from slotagent.engine.tracing import Recorder
from slotagent.runner_diagnostics import RunnerDiagnosticError, diagnostic_message, request_error_code
from slotagent.runner_profiles import load_profile


def _unconnected_tool(name, args, timeout_sec):
    raise RuntimeError("Trusted tool transport is not configured")


class RunnerMCPPolicyError(ValueError):
    """A configuration rejection whose fixed message is safe to show to the user."""


def load_runner_mcp_config(path: Path):
    """One trusted local configuration for stdio and limited HTTP MCP."""
    from slotagent.engine.eng_stdio import LocalStdioConfig
    from slotagent.runner_mcp_config import normalize_local_config
    from slotagent.workers.eng_serve import load_stdio

    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict):
        raise RunnerDiagnosticError("MCP_CONFIG_INVALID")
    if "mcpServers" not in spec and spec.get("kind") != "local":
        return load_stdio(path)  # preserve the existing Docker configuration

    servers, working_dirs = normalize_local_config(spec, path)
    for server in servers.values():
        if not isinstance(server, dict) or "url" not in server:
            continue
        url = server["url"]
        if not isinstance(url, str):
            raise RunnerMCPPolicyError("Invalid HTTP MCP URL")
        parts = urlsplit(url)
        try:
            local = ip_address(parts.hostname or "").is_loopback
        except ValueError:
            local = parts.hostname == "localhost"
        if not local:
            if parts.scheme != "https":
                raise RunnerMCPPolicyError("Remote MCP requires HTTPS")
            if parts.query:
                raise RunnerMCPPolicyError("Remote MCP URL query parameters are not supported; use headers")
            headers = server.get("headers", {})
            if not isinstance(headers, dict):
                raise RunnerMCPPolicyError("Invalid HTTP MCP headers")
            header = {k.lower(): v for k, v in headers.items()}
            ref = r"\$\{[A-Za-z_][A-Za-z0-9_]*\}"
            bearer = header.get("authorization", "")
            api_key = header.get("x-api-key", "")
            if "authorization" in header and not (isinstance(bearer, str) and re.fullmatch(r"Bearer " + ref, bearer, re.I)):
                raise RunnerMCPPolicyError("Remote MCP Authorization requires an environment-referenced Bearer token")
            if "x-api-key" in header and not (isinstance(api_key, str) and re.fullmatch(ref, api_key)):
                raise RunnerMCPPolicyError("Remote MCP X-API-Key requires an environment reference")
            if "cookie" in header:
                raise RunnerMCPPolicyError("Remote MCP cookie authentication is not supported")
            if "authorization" not in header and "x-api-key" not in header:
                raise RunnerMCPPolicyError("Remote MCP requires an environment-referenced Bearer token or X-API-Key")
    timeouts = {k: spec[k] for k in ("timeout_sec", "startup_timeout_sec") if k in spec}
    return LocalStdioConfig(servers, working_dirs=working_dirs, **timeouts)


def _check_http_mcp_work(snapshot, transport):
    """Use the registered read allowlist for HTTP preflight; never send real writes."""
    servers = {s["name"] for s in snapshot["mcp_servers"] if s.get("transport") == "http"}
    if not servers:
        return
    for server in servers:
        tools = [t for t in snapshot["tools"] if t["origin"] == f"mcp:{server}"]
        if any(t["access"] == "write" and t.get("write_mode", "fake") != "fake" for t in tools):
            raise ToolEnvironmentError(detail="HTTP MCP supports fake writes only")
        check = getattr(transport, "checks", {}).get(server)
        if check is not None and not any(t["name"] == check["tool"] and t["access"] == "read" for t in tools):
            raise ToolEnvironmentError(detail="HTTP MCP preflight requires a registered read tool")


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
    def rate(value):
        return Price(Decimal(str(value["in_per_1k_krw"])), Decimal(str(value["out_per_1k_krw"])))

    price = {name: rate(value) for name, value in task["prices"].items()} if "prices" in task else rate(task["price"])
    if isinstance(price, dict) and not set(model_names(snap)) <= set(price):
        raise ValueError("Missing price for a role model")
    execution = {"trial_id": job["trial_id"], "attempt": trial["attempt"], "job_id": lease["job_id"],
                 "lease_attempt": lease["lease_attempt"], "task_code": task.get("code")}
    if type(execution["lease_attempt"]) is not int or execution["lease_attempt"] < 1:
        raise ValueError("Invalid lease attempt")
    seed = trial_seed(task["seed"], task["rep"])
    with ExitStack() as stack:
        try:
            _check_http_mcp_work(snap, stdio)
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
def _renew_while_running(base_url, work, request):
    lease = work["lease"]
    body = {key: lease[key] for key in ("job_id", "lease_id")}
    stopped = Event()

    def renew():
        while not stopped.wait(20):
            try:
                request(base_url, "/runner/v1/renew", body)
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


def _archive_terminal_submission(outbox: Path, reason: str) -> None:
    # Batch files already have unique IDs: replace the pending suffix rather
    # than appending a second UUID (which can exceed Windows MAX_PATH).
    if re.fullmatch(r"[0-9a-f]{32}\.pending\.json", outbox.name):
        archive = outbox.with_name(outbox.name.removesuffix(".pending.json") + f".{reason}.json")
    else:
        # Preserve the legacy single-trial outbox naming contract.
        archive = outbox.with_name(f"{outbox.stem}.{uuid4().hex}.{reason}{outbox.suffix}")
    if archive.exists() or archive.is_symlink():
        raise RunnerDiagnosticError("OUTBOX_UNSAFE")
    outbox.rename(archive)


def run_once(base_url: str, outbox: Path, key: Ed25519PrivateKey, execute_work, *, request=None) -> dict | None:
    """Resume a saved submission before leasing any new work. Never rerun on upload failure."""
    request = request if request is not None else runner_signing.request_local
    if outbox.exists():
        try:
            submission = runner_signing.read_json(outbox)
            runner_signing.verify_submission(submission, key.public_key())
        except (ValueError, TypeError, KeyError, InvalidSignature, OverflowError, RecursionError) as exc:
            raise RunnerDiagnosticError("OUTBOX_INVALID") from exc
    else:
        work = request(base_url, "/runner/v1/lease", {"harness_version": HARNESS_VERSION})
        if work is None:
            return None
        started = datetime.now(UTC).isoformat()
        with _renew_while_running(base_url, work, request):
            trace = execute_work(work)
        finished = datetime.now(UTC).isoformat()
        submission = runner_signing.sign_submission(work, trace, key, started_at=started, finished_at=finished)
        try:
            runner_signing.write_json(outbox, submission)
        except OSError as exc:
            raise RunnerDiagnosticError("OUTBOX_WRITE_FAILED") from exc
    try:
        receipt = request(base_url, "/runner/v1/submit", submission)
    except runner_signing.RunnerVersionMismatch:
        _archive_terminal_submission(outbox, "version-mismatch")
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 410:
            # The platform rejected this expired submission. Preserve the signed
            # evidence without blocking the next invocation from leasing work.
            _archive_terminal_submission(outbox, "expired")
        raise
    if (not isinstance(receipt, dict) or type(receipt.get("receipt_id")) is not int
            or receipt["receipt_id"] < 1 or type(receipt.get("trial_id")) is not int
            or receipt["trial_id"] != submission["payload"]["trace"]["trial_id"]):
        raise RunnerDiagnosticError("OUTBOX_INVALID")
    return receipt


def main(argv=None, *, batch=False) -> int:
    parser = argparse.ArgumentParser(description="Drain available Runner work." if batch else __doc__)
    parser.add_argument("--base-url", required=True)
    if batch:
        parser.add_argument("--outbox-dir", type=Path, help="Private outbox root (default: user Runner data directory)")
        parser.add_argument("--max-jobs", type=int, help="Maximum new jobs; pending submissions are recovered first")
    else:
        parser.add_argument("--outbox", type=Path, required=True, help="Unique file for this trial; retain until receipt is reconciled")
    credentials = parser.add_mutually_exclusive_group(required=not batch)
    credentials.add_argument("--private-key", type=Path)
    credentials.add_argument("--profile")
    parser.add_argument("--mcp-config", "--stdio", dest="mcp_config", type=Path,
                        help="Trusted SlotAgent, Claude Desktop or Cursor MCP JSON; --stdio is the legacy alias")
    args = parser.parse_args(argv)
    if batch:
        if args.profile is None and args.private_key is None:
            args.profile = "default"
        if args.max_jobs is not None and args.max_jobs < 1:
            parser.error("--max-jobs must be positive")
    try:
        runner_signing.validate_server_origin(args.base_url)
        request = None
        if args.profile is not None:
            profile = load_profile(args.profile, args.base_url)
            key = profile.key
            request = partial(runner_signing.request_local, token=profile.token)
        else:
            try:
                key = load_pem_private_key(args.private_key.read_bytes(), password=None)
                if not isinstance(key, Ed25519PrivateKey):
                    raise RunnerDiagnosticError("PRIVATE_KEY_INVALID")
            except FileNotFoundError as exc:
                raise RunnerDiagnosticError("PRIVATE_KEY_NOT_FOUND") from exc
            except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
                raise RunnerDiagnosticError("PRIVATE_KEY_INVALID") from exc
        stdio = None
        if args.mcp_config:
            try:
                stdio = load_runner_mcp_config(args.mcp_config)
            except FileNotFoundError as exc:
                raise RunnerDiagnosticError("MCP_CONFIG_NOT_FOUND") from exc
            except (RunnerMCPPolicyError, RunnerDiagnosticError):
                raise
            except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
                raise RunnerDiagnosticError("MCP_CONFIG_INVALID") from exc

        def run(work):
            tools = work["trial"]["config_snapshot"]["tools"]
            if stdio is None and any(t["access"] == "read" and not fixed_tools.is_fixed_read(t) for t in tools):
                raise RunnerDiagnosticError("MCP_CONFIG_REQUIRED")
            return execute(work, Dependencies(ProviderModel(), _unconnected_tool), stdio=stdio)

        if batch:
            from slotagent.runner_run import run_all

            run_all(args.base_url, key, run, request=request, root=args.outbox_dir, max_jobs=args.max_jobs)
        else:
            receipt = run_once(args.base_url, args.outbox, key, run, request=request)
            print("No work available" if receipt is None else json.dumps(receipt, ensure_ascii=True))
    except KeyboardInterrupt:
        parser.exit(130, "Runner interrupted. Retain any outbox file.\n")
    except runner_signing.RunnerVersionMismatch:
        parser.exit(1, diagnostic_message("RUNNER_VERSION_MISMATCH") + " Retain any outbox file.\n")
    except runner_signing.RunnerServerURLPolicyError as exc:
        parser.exit(1, f"[SERVER_URL_INVALID] {exc}. Retain any outbox file.\n")
    except RunnerMCPPolicyError as exc:
        parser.exit(1, f"[MCP_POLICY_REJECTED] Runner MCP configuration rejected: {exc}. Retain any outbox file.\n")
    except RunnerDiagnosticError as exc:
        parser.exit(1, diagnostic_message(exc.code) + " Retain any outbox file.\n")
    except httpx.HTTPError as exc:
        parser.exit(1, diagnostic_message(request_error_code(exc)) + " Retain any outbox file.\n")
    except OSError:
        parser.exit(1, diagnostic_message("LOCAL_FILE_ACCESS_DENIED") + " Retain any outbox file.\n")
    except InvalidSignature:
        parser.exit(1, diagnostic_message("SIGNATURE_INVALID") + " Retain any outbox file.\n")
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, UnsupportedAlgorithm):
        parser.exit(1, diagnostic_message("RUNNER_UNKNOWN") + " Retain any outbox file.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
