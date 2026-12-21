"""Normalize explicit, trusted desktop MCP configs without starting a server."""

import os
import re
from pathlib import Path

from slotagent.runner_diagnostics import RunnerDiagnosticError

_REF = re.compile(r"\$\{(?:env:)?([A-Za-z_][A-Za-z0-9_]*)\}")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _invalid():
    return RunnerDiagnosticError("MCP_CONFIG_INVALID")


def _text(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise _invalid()
    return value


def _local_path(value, base):
    value = _text(value)
    if "${" in value or value.startswith(("//", "\\\\")):
        raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
    path = Path(value)
    if (path.drive or path.root) and not path.is_absolute():
        raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
    return Path(os.path.abspath(base / path))


def _argv(command, base):
    if not isinstance(command, (list, tuple)) or not command:
        raise _invalid()
    argv = [_text(arg) for arg in command]
    # Do not expand arbitrary desktop expressions or change flags/packages.
    if any("${" in arg for arg in argv):
        raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
    if "/" in argv[0] or "\\" in argv[0] or Path(argv[0]).drive or argv[0] in (".", ".."):
        argv[0] = str(_local_path(argv[0], base))
    return argv


def _desktop_servers(entries, base):
    if not isinstance(entries, dict) or not entries:
        raise _invalid()
    servers, working_dirs = {}, {}
    for name, item in entries.items():
        if not isinstance(item, dict):
            raise _invalid()
        if "url" in item:
            if (set(item) - {"url", "headers", "type"} or
                    item.get("type", "http") not in ("http", "streamable-http")):
                raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
            url = _text(item["url"])
            headers = item.get("headers", {})
            if "${" in url or not isinstance(headers, dict):
                raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
            normalized = {}
            for key, value in headers.items():
                value = _text(value)
                converted = _REF.sub(lambda match: "${" + match[1] + "}", value)
                if "${" in _REF.sub("", converted):
                    raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
                normalized[key] = converted
            servers[name] = {"url": url, "headers": normalized}
            continue
        if (set(item) - {"command", "args", "env", "cwd", "type"} or
                item.get("type", "stdio") != "stdio"):
            raise RunnerDiagnosticError("MCP_IMPORT_UNSUPPORTED")
        args, env = item.get("args", []), item.get("env", {})
        if not isinstance(args, list) or not isinstance(env, dict):
            raise _invalid()
        names = []
        for key, value in env.items():
            # The established transport passes only named environment variables
            # and redacts them. Do not import plaintext or silently rename keys.
            match = _REF.fullmatch(value) if isinstance(value, str) else None
            if not _NAME.fullmatch(key) or match is None or match[1] != key:
                raise RunnerDiagnosticError("MCP_IMPORT_ENV_REFERENCE")
            names.append(key)
        cwd = _local_path(item.get("cwd", "."), base)
        if not cwd.is_dir():
            raise RunnerDiagnosticError("MCP_CWD_INVALID")
        argv = _argv([item.get("command"), *args], cwd)
        servers[name] = {"command": argv, "env": names} if names else argv
        working_dirs[name] = cwd
    return servers, working_dirs


def normalize_local_config(spec, path):
    """Return native server declarations and local child working directories."""
    if not isinstance(spec, dict):
        raise _invalid()
    base = _local_path(str(path.parent.absolute()), Path.cwd())
    if "mcpServers" in spec:
        if "servers" in spec or "kind" in spec:
            raise _invalid()
        return _desktop_servers(spec["mcpServers"], base)
    entries = spec.get("servers")
    if not isinstance(entries, dict):
        raise _invalid()
    servers, working_dirs = {}, {}
    for name, item in entries.items():
        if isinstance(item, dict) and "url" in item:
            servers[name] = item
        elif isinstance(item, dict):
            servers[name] = {**item, "command": _argv(item.get("command"), base)}
            working_dirs[name] = base
        else:
            servers[name] = _argv(item, base)
            working_dirs[name] = base
    return servers, working_dirs
