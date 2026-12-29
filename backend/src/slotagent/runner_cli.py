"""Opt-in customer Codex pilot; draft gateway protocol 1, not the signed Runner queue.

The preflight is read-only. Running work requires an explicitly isolated pilot
environment; disabling configured MCPs is not a general network sandbox.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from slotagent.common.hashing import canonical_hash
from slotagent.runner_profiles import load_profile
from slotagent.runner_signing import validate_runner_token, validate_server_origin

PROTOCOL = 1
PREFIX = "/runner/v1/cli/"
EVAL_NAME = "slotagent_eval"
TOKEN_ENV = "SLOTAGENT_MCP_TOKEN"
NAME = re.compile(r"[A-Za-z0-9_-]+\Z")
VERSION = re.compile(r"codex-cli ([0-9][A-Za-z0-9.+-]{0,100})\Z")
COMMAND_TEMPLATE = ("codex", "-a", "never", "exec", "--json", "--ephemeral", "--sandbox", "read-only",
                    "--skip-git-repo-check", "--color", "never", "-")
MODEL_ENV = ("OPENAI_API_KEY", "CODEX_API_KEY")


class PilotError(RuntimeError):
    """Only fixed error messages are displayed; never gateway bodies or CLI output."""


def resolve_codex(value: str = "codex") -> Path:
    found = shutil.which(value) or (value if Path(value).is_file() else None)
    candidates = []
    if found:
        path = Path(found).resolve()
        if os.name != "nt" or path.suffix.lower() == ".exe":
            candidates.append(path)
        elif path.suffix.lower() == ".cmd" and path.stem.lower() == "codex":
            # Known npm native layout only; never execute the .cmd via a shell.
            root = path.parent / "node_modules" / "@openai" / "codex"
            vendors = [root / "vendor"]
            for arch in ("x64", "arm64"):
                package = f"codex-win32-{arch}"
                vendors.extend([root / "node_modules" / "@openai" / package / "vendor",
                                root.parent / package / "vendor"])
            for vendor in vendors:
                candidates.extend(vendor.glob("*/codex/codex.exe"))
    if not found and value == "codex" and os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            candidates.extend(sorted((Path(local) / "OpenAI" / "Codex" / "bin").glob("*/codex.exe"),
                                     key=lambda p: p.stat().st_mtime, reverse=True))
    for path in candidates:
        if path.is_file() and (os.name != "nt" or path.suffix.lower() == ".exe"):
            return path.resolve()
    raise PilotError("CODEX_EXECUTABLE_NOT_FOUND: specify the native executable with --codex")


def child_environment() -> dict[str, str]:
    # Keep OS paths/locale and model authentication only; no Runner/DB/customer MCP keys.
    names = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "HOME",
             "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
             "PROGRAMFILES", "PROGRAMFILES(X86)", "CODEX_HOME", "LANG", "LC_ALL", *MODEL_ENV}
    return {k: v for k, v in os.environ.items() if k.upper() in names}


def _safe_config(value, key: str = ""):
    """Fingerprint settings, not credential values or header/env contents."""
    lower = key.lower()
    if lower == "mcp_servers" and isinstance(value, dict):
        # Customer MCPs are all disabled. Their commands/arguments may embed
        # credentials; fingerprint only the server names that must be disabled.
        return sorted(value)
    if lower in {"env", "headers", "http_headers", "env_http_headers"} and isinstance(value, dict):
        return sorted(value)
    if any(part in lower for part in ("secret", "password", "credential", "token", "api_key", "authorization")):
        # An environment variable *name* is configuration, not its secret value.
        return value if lower.endswith("env_var") and isinstance(value, str) and NAME.fullmatch(value) else "<redacted>"
    if isinstance(value, dict):
        return {k: _safe_config(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_safe_config(v, key) for v in value]
    if isinstance(value, str):
        for name in MODEL_ENV:
            secret = os.environ.get(name)
            if secret:
                value = value.replace(secret, "<redacted>")
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def setup_hash(version: str, home: Path, profile: str | None = None) -> str:
    files = {}
    for name in ("config.toml", *([f"{profile}.config.toml"] if profile else [])):
        path = home / name
        if path.exists():
            if path.stat().st_size > 1024 * 1024:
                raise PilotError("CODEX_CONFIG_TOO_LARGE")
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            if data.get("hooks") or data.get("plugins"):
                raise PilotError("CODEX_HOOKS_OR_PLUGINS_UNSUPPORTED_FOR_PILOT")
            files[name] = _safe_config(data)
    # Hash only; no local paths, content, or tokens are sent to the gateway.
    for name in ("AGENTS.md", "AGENTS.override.md"):
        path = home / name
        if path.exists():
            if path.stat().st_size > 1024 * 1024:
                raise PilotError("CODEX_CONFIG_TOO_LARGE")
            files[name] = canonical_hash(_safe_config(path.read_text(encoding="utf-8")))
    return canonical_hash({"version": version, "command": COMMAND_TEMPLATE, "profile": profile,
                           "env_names": sorted(k for k in child_environment() if k in MODEL_ENV), "files": files})


def _capture(command, *, cwd: Path, env: dict) -> str:
    result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=20, check=False, encoding="utf-8", errors="strict")
    if result.returncode or len(result.stdout) > 2_000_000:
        raise PilotError("CODEX_PREFLIGHT_FAILED")
    return result.stdout


def _mcp_list(exe: Path, cwd: Path, env: dict, profile: str | None, overrides=()) -> list:
    before = [str(exe), *(["-p", profile] if profile else []), "mcp", "list", "--json"]
    data = json.loads(_capture([*before, *overrides], cwd=cwd, env=env))
    if not isinstance(data, list) or any(not isinstance(x, dict) or not isinstance(x.get("name"), str)
                                        or type(x.get("enabled")) is not bool for x in data):
        raise PilotError("CODEX_MCP_LIST_INVALID")
    names = [x["name"] for x in data]
    if len(names) != len(set(names)) or any(not NAME.fullmatch(n) for n in names):
        raise PilotError("CODEX_MCP_NAME_UNSUPPORTED")
    return data


def mcp_overrides(exe: Path, cwd: Path, env: dict, profile: str | None, url: str) -> list[str]:
    servers = _mcp_list(exe, cwd, env, profile)
    if any(x["name"] == EVAL_NAME for x in servers):
        raise PilotError("CODEX_EVALUATION_NAME_COLLISION")
    args = []
    for data in servers:
        args += ["-c", f'mcp_servers.{data["name"]}.enabled=false']
    args += ["-c", f"mcp_servers.{EVAL_NAME}.url={json.dumps(url)}", "-c",
             f'mcp_servers.{EVAL_NAME}.bearer_token_env_var="{TOKEN_ENV}"', "-c",
             f"mcp_servers.{EVAL_NAME}.enabled=true"]
    effective = _mcp_list(exe, cwd, env, profile, args)
    active = [x for x in effective if x["enabled"]]
    if len(active) != 1 or active[0]["name"] != EVAL_NAME:
        raise PilotError("CODEX_MCP_ISOLATION_CHECK_FAILED")
    transport = active[0].get("transport", {})
    if transport.get("url") != url or transport.get("bearer_token_env_var") != TOKEN_ENV:
        raise PilotError("CODEX_EVALUATION_MCP_MISMATCH")
    return args


def validate_mcp_url(origin: str, url: str) -> str:
    if not isinstance(url, str) or any(c.isspace() or c in "\\?#" for c in url):
        raise PilotError("GATEWAY_MCP_URL_INVALID")
    target = urlsplit(url)
    if target.path != PREFIX + "mcp" or target.username or target.password:
        raise PilotError("GATEWAY_MCP_URL_INVALID")
    if validate_server_origin(f"{target.scheme}://{target.netloc}") != validate_server_origin(origin):
        raise PilotError("GATEWAY_MCP_ORIGIN_MISMATCH")
    return url


class Gateway:
    def __init__(self, origin: str, token: str, client: httpx.Client):
        self.origin = validate_server_origin(origin)
        self.token = validate_runner_token(token)
        self.client = client

    def post(self, route: str, body: dict) -> tuple[int, dict]:
        response = self.client.post(self.origin.copy_with(path=PREFIX + route),
                                    headers={"Authorization": f"Bearer {self.token}"}, json=body)
        if response.status_code == 204:
            return 204, {}
        try:
            data = response.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            raise PilotError("GATEWAY_RESPONSE_INVALID")
        return response.status_code, data


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def validate_work(work: dict, origin: str) -> dict:
    if (set(work) != {"trial_id", "attempt", "prompt", "mcp_url", "mcp_token", "timeout_sec", "heartbeat_sec"}
            or not _integer(work.get("trial_id"), 1) or not _integer(work.get("attempt"), 1)
            or not isinstance(work.get("prompt"), str) or len(work["prompt"]) > 1_000_000
            or not _integer(work.get("timeout_sec"), 1) or work["timeout_sec"] > 3600
            or work.get("heartbeat_sec") != 15 or not isinstance(work.get("mcp_token"), str)):
        raise PilotError("GATEWAY_WORK_INVALID")
    validate_mcp_url(origin, work["mcp_url"])
    validate_runner_token(work["mcp_token"])
    return work


def usage_event(line: str) -> dict | None:
    try:
        event = json.loads(line)
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            return None
        usage = event.get("usage")
        if isinstance(usage, dict) and all(_integer(usage.get(k)) for k in ("input_tokens", "output_tokens")):
            return {"in_tokens": usage["input_tokens"], "out_tokens": usage["output_tokens"]}
    except (ValueError, TypeError):
        pass
    return None


def _stop(process):
    if process.poll() is None:
        if os.name == "nt":
            system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
            try:
                subprocess.run([str(system), "/PID", str(process.pid), "/T", "/F"], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        else:
            import signal
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.kill()
    process.wait(timeout=5)


def execute_work(gateway: Gateway, work: dict, exe: Path, cwd: Path, env: dict, profile: str | None) -> dict | None:
    identity = {k: work[k] for k in ("trial_id", "attempt")}
    # Establish the lease before potentially slow CLI configuration discovery.
    status, data = gateway.post("heartbeat", identity)
    if status == 404:
        return None
    remaining = data.get("remaining_sec")
    if status != 200 or type(remaining) not in (int, float) or not 0 < remaining <= 3600:
        raise PilotError("GATEWAY_HEARTBEAT_FAILED")
    deadline = time.monotonic() + min(work["timeout_sec"], remaining)
    next_heartbeat = time.monotonic() + 15
    # The bearer secret is passed in child environment only and never in argv or stdout.
    child_env = {**env, TOKEN_ENV: work["mcp_token"]}
    overrides = mcp_overrides(exe, cwd, child_env, profile, work["mcp_url"])
    command = [str(exe), *(["-p", profile] if profile else []), *COMMAND_TEMPLATE[1:-1], *overrides, "-"]
    usage = []
    if time.monotonic() >= deadline:
        return {**identity, "exit_code": 1, "reason": "timeout_wall_clock", "usage": None}
    reason = None
    try:
        process = subprocess.Popen(command, cwd=cwd, env=child_env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                   errors="replace", start_new_session=os.name != "nt")
    except OSError:
        return {**identity, "exit_code": 1, "reason": "agent_crash", "usage": None}

    def drain():
        for line in process.stdout:
            item = usage_event(line)
            if item is not None:
                usage[:] = [item]

    def send_prompt():
        try:
            process.stdin.write(work["prompt"])
            process.stdin.close()
        except (OSError, BrokenPipeError):
            pass

    reader = threading.Thread(target=drain, daemon=True)
    writer = threading.Thread(target=send_prompt, daemon=True)
    reader.start()
    writer.start()
    try:
        while process.poll() is None:
            now = time.monotonic()
            if now >= deadline:
                reason = "timeout_wall_clock"
                break
            if now >= next_heartbeat:
                status, data = gateway.post("heartbeat", identity)
                if status == 404:
                    return None  # Server closed assignment; never finish a stale attempt.
                remaining = data.get("remaining_sec")
                if (status != 200 or type(remaining) not in (int, float) or not 0 < remaining <= 3600):
                    raise PilotError("GATEWAY_HEARTBEAT_FAILED")
                deadline = min(deadline, time.monotonic() + remaining)
                next_heartbeat = time.monotonic() + 15
            time.sleep(0.1)
    finally:
        _stop(process)
        reader.join(timeout=3)
        writer.join(timeout=3)
        process.stdout.close()
        process.stdin.close()
    exit_code = process.returncode
    return {**identity, "exit_code": exit_code, "reason": reason or ("agent_crash" if exit_code else None),
            "usage": usage[0] if usage else None}


def finish(gateway: Gateway, result: dict) -> None:
    # Identical body on transient failure, per draft idempotency guarantee.
    for attempt in range(3):
        try:
            status, data = gateway.post("finish", result)
            if status == 200 and data.get("submitted") is True:
                return
            if status < 500:
                break
        except httpx.TransportError:
            pass
        if attempt < 2:
            time.sleep(1)
    raise PilotError("GATEWAY_FINISH_UNCONFIRMED")


def run_gateway(gateway, exe, cwd, env, profile, version, home, *, max_jobs: int | None, once: bool):
    digest = setup_hash(version, home, profile)
    status, data = gateway.post("agent", {"protocol": PROTOCOL, "agent": {"name": "codex", "version": version},
                                          "setup_hash": digest, "models": []})
    if status != 200 or not all(_integer(data.get(k), 1) for k in ("agent_version_id", "slot_id", "version_no")):
        raise PilotError("GATEWAY_AGENT_REGISTRATION_FAILED")
    completed = 0
    while max_jobs is None or completed < max_jobs:
        if setup_hash(version, home, profile) != digest:
            raise PilotError("CLI_SETUP_CHANGED")
        status, data = gateway.post("start", {"protocol": PROTOCOL, "setup_hash": digest})
        if status == 409:
            code = data.get("code")
            raise PilotError("GATEWAY_PROTOCOL_MISMATCH" if code == "protocol_mismatch" else "CLI_SETUP_CHANGED")
        if status in (204, 429, 503):
            if once:
                return completed
            time.sleep(15 if status == 503 else 3)
            continue
        if status != 200:
            raise PilotError("GATEWAY_START_FAILED")
        work = validate_work(data, str(gateway.origin))
        if setup_hash(version, home, profile) != digest:
            raise PilotError("CLI_SETUP_CHANGED")
        result = execute_work(gateway, work, exe, cwd, env, profile)
        if result is not None:
            finish(gateway, result)
            completed += 1
        if once:
            break
    return completed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--profile", default="default", help="Existing SlotAgent login profile")
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--codex-profile")
    parser.add_argument("--max-jobs", type=int, default=1)
    parser.add_argument("--once", action="store_true", help="Return if no work is immediately available")
    parser.add_argument("--pilot-isolated", action="store_true", help="Opt into execution in an independently isolated test environment")
    args = parser.parse_args(argv)
    try:
        if args.max_jobs < 1 or (args.codex_profile and not NAME.fullmatch(args.codex_profile)):
            raise PilotError("CLI_ARGUMENT_INVALID")
        origin = validate_server_origin(args.base_url)
        exe = resolve_codex(args.codex)
        env = child_environment()
        home = Path(env.get("CODEX_HOME", str(Path.home() / ".codex")))
        with tempfile.TemporaryDirectory(prefix="slotagent-cli-pilot-") as folder:
            cwd = Path(folder)
            version_line = _capture([str(exe), "--version"], cwd=cwd, env=env).strip()
            match = VERSION.fullmatch(version_line)
            if not match:
                raise PilotError("CODEX_VERSION_UNRECOGNIZED")
            version = match[1]
            setup_hash(version, home, args.codex_profile)
            mcp_overrides(exe, cwd, env, args.codex_profile, str(origin.copy_with(path=PREFIX + "mcp")))
            if not args.pilot_isolated:
                print("CLI preflight passed (configuration only). No work started.")
                return 0
            login = load_profile(args.profile, args.base_url)
            with httpx.Client(timeout=5, trust_env=False, follow_redirects=False, verify=True) as client:
                gateway = Gateway(args.base_url, login.token, client)
                count = run_gateway(gateway, exe, cwd, env, args.codex_profile, version, home,
                                    max_jobs=args.max_jobs, once=args.once)
            print(f"CLI pilot finished: {count} submitted.")
        return 0
    except KeyboardInterrupt:
        print("CLI pilot stopped.", file=sys.stderr)
        return 130
    except PilotError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, httpx.HTTPError, subprocess.SubprocessError):
        print("CLI_PILOT_FAILED: check local configuration and gateway availability.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
