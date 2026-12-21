"""Exchange a one-time connection code for a local protected Runner profile."""

import argparse
import base64
import getpass
import re
import warnings

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from slotagent import runner_signing
from slotagent.runner_diagnostics import RunnerDiagnosticError, diagnostic_message, request_error_code
from slotagent.runner_profiles import Profile, origin_id, profile_slot, save_profile


def exchange(base_url: str, code: str, key: Ed25519PrivateKey) -> Profile:
    url = runner_signing.validate_server_origin(base_url)
    if not re.fullmatch(r"[A-Za-z0-9_-]{22,512}", code):
        raise RunnerDiagnosticError("LINK_CODE_INVALID")
    expected = runner_signing.key_id(key.public_key())
    body = {
        "connection_code": code,
        "public_key_base64": base64.b64encode(key.public_key().public_bytes_raw()).decode("ascii"),
    }
    try:
        with httpx.Client(timeout=10, verify=True, trust_env=False, follow_redirects=False) as client:
            response = client.post(url.copy_with(path="/runner/v1/login"), json=body)
    except httpx.HTTPError as exc:
        raise RunnerDiagnosticError(request_error_code(exc)) from exc
    if response.status_code == 401:
        raise RunnerDiagnosticError("LINK_CODE_INVALID")
    if response.status_code == 422:
        raise RunnerDiagnosticError("LOGIN_PUBLIC_KEY_REJECTED")
    if response.status_code == 404:
        raise RunnerDiagnosticError("LOGIN_API_UNAVAILABLE")
    if response.status_code not in (200, 201):
        raise RunnerDiagnosticError("SERVER_UNAVAILABLE" if response.status_code >= 500 else "SERVER_REQUEST_REJECTED")
    try:
        data = response.json()
        if type(data["agent_id"]) is not int or data["agent_id"] < 1 or data["key_id"] != expected:
            raise ValueError()
        if not isinstance(data["runner_token"], str):
            raise ValueError()
        token = runner_signing.validate_runner_token(data["runner_token"])
        return Profile(origin_id(base_url), data["agent_id"], token, key)
    except (RunnerDiagnosticError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise RunnerDiagnosticError("LOGIN_RESPONSE_INVALID") from exc


def login(base_url: str, profile: str, *, replace: bool = False) -> None:
    runner_signing.validate_server_origin(base_url)
    with profile_slot(profile, replace=replace) as path:
        if replace:
            print("Reconnecting invalidates the previous token. Keep any previous outbox; leased work may be reassigned.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                code = getpass.getpass("Connection code (hidden): ").strip()
        except (getpass.GetPassWarning, EOFError, OSError) as exc:
            raise RunnerDiagnosticError("LOGIN_INPUT_UNAVAILABLE") from exc
        key = Ed25519PrivateKey.generate()
        result = exchange(base_url, code, key)
        try:
            save_profile(path, result)
        except (RunnerDiagnosticError, OSError, ValueError) as exc:
            # The server may already have consumed the code and replaced credentials.
            raise RunnerDiagnosticError("LOGIN_SAVE_FAILED") from exc
    print("Runner login complete. Use --profile with this Runner origin.")


class _SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage()
        self.exit(2, "Runner login: invalid arguments. See --help.\n")


def main(argv=None) -> int:
    parser = _SafeParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--profile", default="default")
    parser.add_argument("--replace", action="store_true", help="Explicitly replace the previous login for this profile")
    args = parser.parse_args(argv)
    try:
        login(args.base_url, args.profile, replace=args.replace)
    except runner_signing.RunnerServerURLPolicyError:
        parser.exit(1, "[SERVER_URL_INVALID] Use an HTTPS origin or permitted http://127.0.0.1.\n")
    except RunnerDiagnosticError as exc:
        parser.exit(1, diagnostic_message(exc.code) + "\n")
    except (OSError, ValueError, TypeError, KeyboardInterrupt):
        parser.exit(1, "Runner login failed. No credentials are displayed. Check profile storage and request a new code if needed.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
