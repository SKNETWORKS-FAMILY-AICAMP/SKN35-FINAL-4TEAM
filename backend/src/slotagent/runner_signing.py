"""Local runner CLI for preparing and verifying signed trial submissions."""

import argparse
import base64
import hashlib
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash, canonical_json
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.runner_diagnostics import RunnerDiagnosticError


class RunnerVersionMismatch(httpx.HTTPStatusError):
    """The platform rejected the Runner's harness version."""


class RunnerServerURLPolicyError(ValueError):
    """A fixed, safe-to-display server address validation error."""


def validate_server_origin(base_url: str) -> httpx.URL:
    message = "Runner server URL must be an HTTPS origin or http://127.0.0.1 (optional port; no path, credentials, query or fragment)"
    try:
        # Check the original spelling before HTTPX normalizes paths or escapes.
        if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in base_url):
            raise RunnerServerURLPolicyError(message)
        parts = urlsplit(base_url)
        if (not parts.hostname or parts.path not in ("", "/") or "@" in parts.netloc
                or parts.netloc.endswith(":") or parts.port == 0
                or any(char in base_url for char in ("?", "#", "\\"))):
            raise RunnerServerURLPolicyError(message)
        url = httpx.URL(base_url)
        if (not url.host or url.path != "/" or url.userinfo or url.query or url.fragment
                or not (url.scheme == "https" or (url.scheme == "http" and url.host == "127.0.0.1"))):
            raise RunnerServerURLPolicyError(message)
    except (ValueError, httpx.InvalidURL):
        raise RunnerServerURLPolicyError(message) from None
    return url


def key_id(public_key: Ed25519PublicKey) -> str:
    return "sha256:" + hashlib.sha256(public_key.public_bytes_raw()).hexdigest()


def signing_bytes(payload: dict) -> bytes:
    return canonical_json(payload).encode("utf-8")


def sign_submission(
    work: dict, trace: dict, private_key: Ed25519PrivateKey, *, started_at: str, finished_at: str
) -> dict:
    job, trial, lease = work["job"], work["trial"], work["lease"]
    # shortcut: runner_trial is a draft kind. Validate the shared shape until the queue schema adds it.
    if job["kind"] != "runner_trial":
        raise ValueError("Expected runner_trial")
    contracts.validate("job_payload", {**job, "kind": "run_trial"})
    snapshot = contracts.validate("config_snapshot", trial["config_snapshot"])
    digest = canonical_hash(snapshot)
    if digest != trial["config_hash"]:
        raise ValueError("Configuration hash mismatch")
    job_id, lease_id = lease["job_id"], lease["lease_id"]
    if type(job_id) is not int or job_id < 1 or not isinstance(lease_id, str) or not lease_id:
        raise ValueError("Invalid lease")
    if type(trial["attempt"]) is not int or trial["attempt"] < 1:
        raise ValueError("Invalid trial attempt")
    for field, expected in (("trial_id", job["trial_id"]), ("attempt", trial["attempt"])):
        if field in trace and trace[field] is not None and (type(trace[field]) is not int or trace[field] != expected):
            raise ValueError(f"Trace {field} does not match the leased trial")
    trace = contracts.validate("trace", {**trace, "trial_id": job["trial_id"], "attempt": trial["attempt"]})
    start, end = datetime.fromisoformat(started_at), datetime.fromisoformat(finished_at)
    if start.tzinfo is None or end.tzinfo is None or end < start:
        raise ValueError("Trial timestamps must have time zones and be in order")
    payload = {
        "schema_version": 1,
        "lease": {"job_id": job_id, "lease_id": lease_id},
        "started_at": started_at,
        "finished_at": finished_at,
        "config_hash": digest,
        "harness_version": HARNESS_VERSION,
        "trace": trace,
    }
    return {
        "payload": payload,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": key_id(private_key.public_key()),
            "value_base64": base64.b64encode(private_key.sign(signing_bytes(payload))).decode("ascii"),
        },
    }


def verify_submission(submission: dict, public_key: Ed25519PublicKey) -> None:
    signature = submission["signature"]
    if signature["algorithm"] != "Ed25519" or signature["key_id"] != key_id(public_key):
        raise InvalidSignature
    raw = base64.b64decode(signature["value_base64"], validate=True)
    if base64.b64encode(raw).decode("ascii") != signature["value_base64"]:
        raise InvalidSignature
    public_key.verify(raw, signing_bytes(submission["payload"]))


def read_json(path: Path) -> dict:
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return result

    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def validate_runner_token(token: str) -> str:
    """Validate local bearer token format without exposing its value."""
    if not token or not token.strip():
        raise RunnerDiagnosticError("RUNNER_TOKEN_MISSING")
    if (not token.isascii() or not all(33 <= ord(char) <= 126 for char in token)
            or (token.startswith("<") and token.endswith(">"))):
        raise RunnerDiagnosticError("RUNNER_TOKEN_INVALID_FORMAT")
    return token


def request_local(base_url: str, route: str, body: dict | None = None, *, token: str | None = None) -> dict | None:
    url = validate_server_origin(base_url)
    token = validate_runner_token(os.environ.get("SLOTAGENT_RUNNER_TOKEN", "") if token is None else token)
    # Preserve short lease/renew deadlines. Larger signed traces may need more
    # time for upload and acknowledgement; still bound the connection timeout.
    timeout = httpx.Timeout(30, connect=5, pool=5) if route == "/runner/v1/submit" else httpx.Timeout(5)
    with httpx.Client(timeout=timeout, verify=True, trust_env=False, follow_redirects=False) as client:
        response = client.post(url.copy_with(path=route), headers={"Authorization": f"Bearer {token}"}, json=body)
    if response.status_code == 409:
        try:
            error = response.json()
        except ValueError:
            error = None
        if isinstance(error, dict) and error.get("code") == "runner_version_mismatch":
            raise RunnerVersionMismatch(
                "runner_version_mismatch", request=response.request, response=response,
            )
    response.raise_for_status()
    if route in {"/runner/v1/lease", "/runner/v1/renew"} and response.status_code == 204:
        return None
    value = response.json()
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON response object")
    return value


def write_json(path: Path, value: dict) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    # Publish only a complete, flushed file; never replace an existing outbox.
    fd, name = tempfile.mkstemp(prefix=".runner-write-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(encoded + "\n")
            output.flush()
            os.fsync(output.fileno())
        if os.name == "nt":
            # Windows rename fails if the destination exists.
            os.rename(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sign = commands.add_parser("sign")
    for name in ("job", "trace", "private-key", "output"):
        sign.add_argument(f"--{name}", type=Path, required=True)
    sign.add_argument("--started-at", required=True)
    sign.add_argument("--finished-at", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--submission", type=Path, required=True)
    verify.add_argument("--public-key-base64", required=True)
    lease = commands.add_parser("lease")
    lease.add_argument("--base-url", required=True)
    lease.add_argument("--output", type=Path, required=True)
    submit = commands.add_parser("submit")
    submit.add_argument("--base-url", required=True)
    submit.add_argument("--submission", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command in {"lease", "submit"}:
            validate_server_origin(args.base_url)
        if args.command == "verify":
            document = read_json(args.submission)
            public = Ed25519PublicKey.from_public_bytes(base64.b64decode(args.public_key_base64, validate=True))
            verify_submission(document.get("submission", document), public)
            print("Signature verified")
        elif args.command == "sign":
            document = read_json(args.job)
            key = load_pem_private_key(args.private_key.read_bytes(), password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("Expected an Ed25519 private key")
            submission = sign_submission(
                document.get("payload", document),
                read_json(args.trace),
                key,
                started_at=args.started_at,
                finished_at=args.finished_at,
            )
            write_json(args.output, submission)
        elif args.command == "lease":
            if args.output.exists():
                raise FileExistsError(args.output)
            work = request_local(args.base_url, "/runner/v1/lease", {"harness_version": HARNESS_VERSION})
            if work is None:
                print("No work available")
            else:
                write_json(args.output, work)
        else:
            document = read_json(args.submission)
            receipt = request_local(args.base_url, "/runner/v1/submit", document.get("submission", document))
            print(json.dumps(receipt, ensure_ascii=True))
    except RunnerVersionMismatch:
        parser.exit(1, "Runner request failed (HTTP 409): runner_version_mismatch\n")
    except RunnerServerURLPolicyError as error:
        parser.exit(1, f"{error}\n")
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status == 403:
            try:
                body = error.response.json()
            except ValueError:
                body = None
            if isinstance(body, dict) and body.get("code") == "signature_invalid":
                parser.exit(1, "Runner request failed (HTTP 403): signature_invalid\n")
        parser.exit(1, f"Runner request failed (HTTP {status})\n")
    except httpx.TimeoutException:
        parser.exit(1, "Runner request timed out\n")
    except httpx.RequestError:
        parser.exit(1, "Could not connect to the runner server\n")
    except InvalidSignature:
        parser.exit(1, "Signature verification failed\n")
    except (OSError, ValueError, KeyError, TypeError, OverflowError, UnsupportedAlgorithm, httpx.InvalidURL):
        parser.exit(1, "Invalid runner input, key or output path\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
