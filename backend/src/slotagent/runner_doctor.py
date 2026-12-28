"""Read-only Runner preflight. Never lease work or start a model/MCP process."""

import argparse
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import httpx
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from slotagent import runner_signing
from slotagent.common.llm import KEY_NAMES
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine.eng_docker import DockerStdioConfig
from slotagent.engine.eng_stdio import MIN_SECRET, LocalStdioConfig
from slotagent.runner_diagnostics import RunnerDiagnosticError, diagnostic_message, request_error_code
from slotagent.runner_execute import RunnerMCPPolicyError, load_runner_mcp_config
from slotagent.runner_profiles import load_profile


@dataclass(frozen=True)
class Check:
    status: str
    name: str
    message: str


def _failed(name: str, code: str) -> Check:
    return Check("FAIL", name, diagnostic_message(code))


def _check_token() -> tuple[Check, str | None]:
    try:
        token = runner_signing.validate_runner_token(os.environ.get("SLOTAGENT_RUNNER_TOKEN", ""))
    except RunnerDiagnosticError as exc:
        return _failed("RUNNER_TOKEN", exc.code), None
    return Check("PASS", "RUNNER_TOKEN", "Token format checked locally."), token


def _check_key(path: Path) -> tuple[Check, str | None]:
    try:
        key = load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            return _failed("PRIVATE_KEY", "PRIVATE_KEY_INVALID"), None
    except FileNotFoundError:
        return _failed("PRIVATE_KEY", "PRIVATE_KEY_NOT_FOUND"), None
    except OSError:
        return _failed("PRIVATE_KEY", "LOCAL_FILE_ACCESS_DENIED"), None
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return _failed("PRIVATE_KEY", "PRIVATE_KEY_INVALID"), None
    return Check("PASS", "PRIVATE_KEY", "Ed25519 PEM format checked locally."), runner_signing.key_id(key.public_key())


def _check_model(provider: str | None) -> Check:
    if provider is None:
        return Check("SKIP", "MODEL_KEY", "Select --provider to check its environment variable.")
    name = KEY_NAMES[provider]
    if not os.environ.get(name, "").strip():
        return Check("FAIL", "MODEL_KEY", f"Set {name} for the selected provider.")
    return Check("PASS", "MODEL_KEY", f"{name} is set; key validity and model access not checked.")


def _check_mcp_env(config: LocalStdioConfig) -> Check:
    from slotagent.engine.eng_http_mcp import check_spec

    names = {name for group in config.env.values() for name in group}
    for server, headers in config.headers.items():
        names.update(check_spec(config.commands[server][0], headers))
    if not names:
        return Check("SKIP", "MCP_ENV", "No explicit MCP environment references.")
    missing = sorted(name for name in names if not os.environ.get(name, "").strip())
    short = sorted(name for name in names if 0 < len(os.environ.get(name, "")) < MIN_SECRET and name not in missing)
    if missing or short:
        messages = []
        if missing:
            messages.append("Missing or empty: " + ", ".join(missing))
        if short:
            messages.append(f"Shorter than {MIN_SECRET} characters: " + ", ".join(short))
        return Check("FAIL", "MCP_ENV", "; ".join(messages) + ". Values are not shown.")
    return Check("PASS", "MCP_ENV", "Declared MCP environment variables are set; credentials not verified.")


def _check_commands(commands: list[str]) -> Check:
    if not commands:
        return Check("SKIP", "MCP_EXECUTABLE", "No local MCP executable configured.")
    missing = relative = 0
    for command in commands:
        try:
            path = Path(command)
            if command.startswith(("//", "\\\\")):
                relative += 1  # Do not probe remote file shares.
            elif path.is_absolute():
                missing += not (path.is_file() and os.access(path, os.X_OK))
            elif path.drive or "/" in command or "\\" in command:
                relative += 1
            else:
                missing += shutil.which(command) is None
        except (OSError, ValueError):
            missing += 1
    if missing:
        return Check("FAIL", "MCP_EXECUTABLE", f"{missing} executable(s) not found or inaccessible. Check PATH or absolute command paths.")
    if relative:
        return Check("WARN", "MCP_EXECUTABLE", f"{relative} relative or remote command path(s) not verified. Use trusted absolute paths.")
    return Check("PASS", "MCP_EXECUTABLE", "Local command paths found; startup and command arguments not checked.")


def _check_mcp(path: Path | None) -> list[Check]:
    if path is None:
        result = Check("SKIP", "MCP_CONFIG", "No --mcp-config provided; required tools depend on assigned work.")
    else:
        try:
            config = load_runner_mcp_config(path)
        except FileNotFoundError:
            result = _failed("MCP_CONFIG", "MCP_CONFIG_NOT_FOUND")
        except OSError:
            result = _failed("MCP_CONFIG", "LOCAL_FILE_ACCESS_DENIED")
        except RunnerMCPPolicyError:
            result = Check("FAIL", "MCP_CONFIG", "[MCP_POLICY_REJECTED] Check the existing Runner HTTPS and authentication policy.")
        except RunnerDiagnosticError as exc:
            result = _failed("MCP_CONFIG", exc.code)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, AttributeError):
            result = _failed("MCP_CONFIG", "MCP_CONFIG_INVALID")
        else:
            result = Check("PASS", "MCP_CONFIG", "Runner MCP configuration parsed and validated; no server started.")
            if isinstance(config, LocalStdioConfig):
                commands = [argv[0] for server, argv in config.commands.items() if server not in config.headers]
                return [result, _check_mcp_env(config), _check_commands(commands)]
            if isinstance(config, DockerStdioConfig):
                return [
                    result,
                    Check("SKIP", "MCP_ENV", "Docker uses restricted explicit environment settings."),
                    _check_commands([config.control.executable]),
                    Check("WARN", "MCP_DOCKER", "Docker daemon, images, mounts and container startup not checked."),
                ]
            result = _failed("MCP_CONFIG", "MCP_CONFIG_INVALID")
    return [
        result,
        Check("SKIP", "MCP_ENV", "Valid MCP configuration required for environment checks."),
        Check("SKIP", "MCP_EXECUTABLE", "Valid MCP configuration required for executable checks."),
    ]


def _check_profile(name: str, base_url: str, valid_origin: bool):
    if not valid_origin:
        result = Check("SKIP", "RUNNER_PROFILE", "Valid server origin required.")
    else:
        try:
            saved = load_profile(name, base_url)
        except RunnerDiagnosticError as exc:
            result = _failed("RUNNER_PROFILE", exc.code)
        else:
            return [
                Check("PASS", "RUNNER_PROFILE", "Stored profile opened and matched to this server origin."),
                Check("PASS", "RUNNER_TOKEN", "Stored token format checked locally."),
                Check("PASS", "PRIVATE_KEY", "Stored Ed25519 key and local key ID matched."),
            ], saved
    return [
        result,
        Check("SKIP", "RUNNER_TOKEN", "Valid stored profile required."),
        Check("SKIP", "PRIVATE_KEY", "Valid stored profile required."),
    ], None


_STATUS_CHECKS = ("SERVER_REACH", "RUNNER_AUTH", "RUNNER_AGENT", "RUNNER_KEY", "HARNESS_VERSION")


def _skip_status(reason: str, names=_STATUS_CHECKS) -> list[Check]:
    return [Check("SKIP", name, reason) for name in names]


def _check_status(url, token, local_key_id, expected_agent, *, offline):
    """Only GET the agreed endpoint, never redirect or start a Runner lease."""
    if offline:
        return _skip_status("Offline mode; no network request made.")
    if url is None or token is None:
        return _skip_status("Valid server origin and Runner token required; no network request made.")
    try:
        with httpx.Client(timeout=5, verify=True, trust_env=False, follow_redirects=False) as client:
            response = client.get(str(url.copy_with(path="/runner/v1/status")), headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        return [
            _failed("SERVER_REACH", request_error_code(exc)),
            *_skip_status("Server status request failed.", _STATUS_CHECKS[1:]),
        ]
    reach = Check("PASS", "SERVER_REACH", "Server responded to the status request; authentication checked separately.")
    if response.status_code != 200:
        code = {
            401: "RUNNER_UNAUTHORIZED",
            404: "STATUS_API_UNAVAILABLE",
        }.get(response.status_code, "SERVER_UNAVAILABLE" if response.status_code >= 500 else "SERVER_REQUEST_REJECTED")
        return [reach, _failed("RUNNER_AUTH", code), *_skip_status("Successful status response required.", _STATUS_CHECKS[2:])]
    try:
        data = response.json()
        if (not isinstance(data, dict)
                or type(data.get("agent_id")) is not int or not 1 <= data["agent_id"] <= 2**63 - 1
                or not isinstance(data.get("key_id"), str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", data["key_id"])
                or not isinstance(data.get("harness_version"), str) or not 1 <= len(data["harness_version"]) <= 128
                or not data["harness_version"].isprintable() or not data["harness_version"].strip()):
            raise ValueError()
    except (ValueError, TypeError, KeyError, RecursionError):
        return [
            reach, _failed("RUNNER_AUTH", "STATUS_RESPONSE_INVALID"),
            *_skip_status("Valid status response required.", _STATUS_CHECKS[2:]),
        ]
    authentication = Check("PASS", "RUNNER_AUTH", "Server accepted the Runner token.")
    if expected_agent is None:
        agent = Check("SKIP", "RUNNER_AGENT", "Legacy credentials have no locally stored agent ID.")
    elif expected_agent != data["agent_id"]:
        agent = _failed("RUNNER_AGENT", "RUNNER_AGENT_MISMATCH")
    else:
        agent = Check("PASS", "RUNNER_AGENT", "Authenticated agent matches the saved profile.")
    if local_key_id is None:
        key = Check("SKIP", "RUNNER_KEY", "Valid local private key required.")
    elif local_key_id != data["key_id"]:
        key = _failed("RUNNER_KEY", "RUNNER_KEY_MISMATCH")
    else:
        key = Check("PASS", "RUNNER_KEY", "Local public key fingerprint matches the registered key.")
    version = (Check("PASS", "HARNESS_VERSION", "Runner and server Harness versions match.")
               if data["harness_version"] == HARNESS_VERSION else _failed("HARNESS_VERSION", "STATUS_HARNESS_MISMATCH"))
    return [reach, authentication, agent, key, version]


def diagnose(
    base_url: str, private_key: Path | None, mcp_config: Path | None, provider: str | None, *,
    offline: bool = False, profile: str | None = None,
) -> list[Check]:
    try:
        url = runner_signing.validate_server_origin(base_url)
        origin = Check("PASS", "SERVER_URL", "Allowed server origin format.")
    except runner_signing.RunnerServerURLPolicyError:
        url = None
        origin = Check("FAIL", "SERVER_URL", "[SERVER_URL_INVALID] Use an HTTPS origin or permitted http://127.0.0.1.")
    expected_agent = None
    if profile is not None:
        credentials, saved = _check_profile(profile, base_url, origin.status == "PASS")
        token, local_key_id = (saved.token, saved.key_id) if saved is not None else (None, None)
        expected_agent = saved.agent_id if saved is not None else None
    else:
        token_check, token = _check_token()
        key_check, local_key_id = (_check_key(private_key) if private_key is not None else
                                   (_failed("PRIVATE_KEY", "PRIVATE_KEY_NOT_FOUND"), None))
        credentials = [token_check, key_check]
    return [
        origin,
        *credentials,
        _check_model(provider),
        *_check_mcp(mcp_config),
        *_check_status(url, token, local_key_id, expected_agent, offline=offline),
    ]


class _SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage()
        self.exit(2, "Runner doctor: invalid arguments. See --help.\n")


def main(argv=None) -> int:
    parser = _SafeParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    credentials = parser.add_mutually_exclusive_group(required=True)
    credentials.add_argument("--private-key", type=Path)
    credentials.add_argument("--profile")
    parser.add_argument("--mcp-config", "--stdio", dest="mcp_config", type=Path,
                        help="Trusted SlotAgent, Claude Desktop or Cursor MCP JSON")
    parser.add_argument("--provider", choices=sorted(KEY_NAMES))
    parser.add_argument("--offline", action="store_true", help="Keep all network checks disabled")
    args = parser.parse_args(argv)
    results = diagnose(args.base_url, args.private_key, args.mcp_config, args.provider, offline=args.offline, profile=args.profile)
    for check in results:
        print(f"[{check.status}] {check.name}: {check.message}")
    counts = {status: sum(c.status == status for c in results) for status in ("PASS", "FAIL", "WARN", "SKIP")}
    print("Summary: " + ", ".join(f"{status} {count}" for status, count in counts.items()))
    print("This preflight does not establish evaluation readiness or verify model/MCP credentials. No work leased.")
    return int(counts["FAIL"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
