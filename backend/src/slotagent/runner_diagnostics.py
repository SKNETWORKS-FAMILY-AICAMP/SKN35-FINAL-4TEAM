"""Safe, stable diagnostic messages for the Runner CLI (no raw exception output)."""

import ssl

import httpx

_MESSAGES = {
    "PROFILE_NAME_INVALID": "Use a profile name containing letters, numbers, hyphens or underscores.",
    "PROFILE_NOT_FOUND": "Login with this profile before running the Runner.",
    "PROFILE_EXISTS": "This profile already exists. Use --replace only if you intend to reconnect.",
    "PROFILE_BUSY": "Another login is using this profile. Finish it before retrying.",
    "PROFILE_INVALID": "Stored credentials are invalid. Reconnect after preserving previous outbox files.",
    "PROFILE_ORIGIN_MISMATCH": "The profile belongs to a different server origin. Use the matching address or another profile.",
    "PROFILE_STORAGE_FAILED": "Secure local profile storage is unavailable. No plaintext fallback is used on Windows.",
    "LINK_CODE_INVALID": "The connection code is invalid, expired or already used. Request a new code.",
    "LOGIN_PUBLIC_KEY_REJECTED": "The server rejected the generated public key. Check Runner/server versions.",
    "LOGIN_API_UNAVAILABLE": "The login API is not available on this server yet.",
    "LOGIN_RESPONSE_INVALID": "The server returned invalid login credentials. Request a new connection code.",
    "LOGIN_INPUT_UNAVAILABLE": "Hidden input is unavailable. Run login in an interactive terminal.",
    "LOGIN_SAVE_FAILED": "Server login may have completed, but local save failed. Preserve old outbox files and request a new code.",
    "RUNNER_TOKEN_MISSING": "Set SLOTAGENT_RUNNER_TOKEN before running the Runner.",
    "RUNNER_TOKEN_INVALID_FORMAT": "Check SLOTAGENT_RUNNER_TOKEN format; use the issued token without spaces or placeholders.",
    "PRIVATE_KEY_NOT_FOUND": "Private key file not found. Check --private-key.",
    "PRIVATE_KEY_INVALID": "Private key is not a valid Ed25519 PEM. Check --private-key.",
    "LOCAL_FILE_ACCESS_DENIED": "Cannot read or write a local file. Check file permissions and output directory.",
    "MCP_CONFIG_NOT_FOUND": "MCP configuration file not found. Check --mcp-config.",
    "MCP_CONFIG_INVALID": "Invalid MCP configuration. Check JSON syntax and the servers configuration.",
    "MCP_IMPORT_UNSUPPORTED": "Unsupported desktop MCP setting. Use a local command or supported HTTP URL and explicit local paths.",
    "MCP_IMPORT_ENV_REFERENCE": "Use same-name environment references (e.g. ${env:API_KEY}) instead of literal MCP env values or aliases.",
    "MCP_CWD_INVALID": "MCP working directory does not exist. Check the directory relative to the configuration file.",
    "MCP_CONFIG_REQUIRED": "This work requires a trusted MCP configuration. Set --mcp-config.",
    "OUTBOX_INVALID": "Saved submission or receipt is invalid. Preserve the outbox and reconcile with the platform.",
    "OUTBOX_BUSY": "Another run is using this outbox. Wait for it to finish.",
    "OUTBOX_UNSAFE": "Use a private local outbox directory with regular files; preserve existing submissions.",
    "OUTBOX_WRITE_FAILED": "Cannot save the signed submission. Check --outbox and its parent directory.",
    "SERVER_UNREACHABLE": "Cannot connect to the Runner server. Check the server address, network and server process.",
    "STATUS_API_UNAVAILABLE": "Runner status API is unavailable (HTTP 404). Update or check the server deployment.",
    "STATUS_RESPONSE_INVALID": "Runner status API returned an invalid response. Check server compatibility.",
    "RUNNER_AGENT_MISMATCH": "Authenticated agent does not match the saved profile. Check the intended agent before reconnecting.",
    "RUNNER_KEY_MISMATCH": "Local public key does not match the server's registered key. Check the key or reconnect; preserve outbox files.",
    "STATUS_HARNESS_MISMATCH": "Runner and server Harness versions differ. Synchronize versions before executing work.",
    "SERVER_TIMEOUT": "Runner server request timed out. Check connectivity and retry.",
    "SERVER_TLS_ERROR": "TLS verification failed. Check the server certificate and hostname; do not disable verification.",
    "RUNNER_UNAUTHORIZED": "Runner authentication failed (HTTP 401). Check whether the token is correct or revoked.",
    "SIGNATURE_INVALID": "Signature invalid. Check that the private key matches the registered public key.",
    "ASSIGNMENT_NOT_FOUND": "Runner assignment not found. Check the agent and work assignment.",
    "RUNNER_VERSION_MISMATCH": "Runner version mismatch (HTTP 409). Match the platform and Runner versions.",
    "SUBMISSION_CONFLICT": "Submission conflict (HTTP 409). Reconcile the existing submission; do not overwrite it.",
    "LEASE_EXPIRED": "Lease expired (HTTP 410). Preserve any expired submission before requesting new work.",
    "SERVER_UNAVAILABLE": "Runner server returned an error (HTTP 5xx). Retry after recovery.",
    "SERVER_REQUEST_REJECTED": "Runner server rejected the request. Check the server and Runner configuration.",
    "RUNNER_UNKNOWN": "Runner input or execution failed. Check local configuration and the assigned work.",
}


class RunnerDiagnosticError(ValueError):
    """A fixed diagnostic code; the original error may contain sensitive data."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(_MESSAGES[code])


def diagnostic_message(code: str) -> str:
    return f"[{code}] {_MESSAGES[code]}"


def _is_tls_error(error: BaseException) -> bool:
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, ssl.SSLError):
            return True
        error = error.__cause__ or error.__context__
    return False


def request_error_code(error: httpx.HTTPError) -> str:
    """Map only known HTTP statuses/codes; never echo response or request data."""
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        try:
            body = error.response.json()
        except (ValueError, RecursionError):
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if status == 401:
            return "RUNNER_UNAUTHORIZED"
        if status == 403 and code == "signature_invalid":
            return "SIGNATURE_INVALID"
        if status == 404 and code == "assignment_not_found":
            return "ASSIGNMENT_NOT_FOUND"
        if status == 409 and code == "runner_version_mismatch":
            return "RUNNER_VERSION_MISMATCH"
        if status == 409 and code == "submission_conflict":
            return "SUBMISSION_CONFLICT"
        if status == 410 and code == "lease_expired":
            return "LEASE_EXPIRED"
        if status >= 500:
            return "SERVER_UNAVAILABLE"
        return "SERVER_REQUEST_REJECTED"
    if isinstance(error, httpx.TimeoutException):
        return "SERVER_TIMEOUT"
    if _is_tls_error(error):
        return "SERVER_TLS_ERROR"
    if isinstance(error, httpx.RequestError):
        return "SERVER_UNREACHABLE"
    return "RUNNER_UNKNOWN"
