"""외부 에이전트 API v1 시험 호출. 로컬 테스트 서버에서 계약을 확인한다."""

import math
from time import perf_counter
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, ValidationError

from slotagent.api.external_https import HttpsDiagnosticError, post_https


class TrialRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    trial_id: int = Field(gt=0)
    input: str


class TrialResponse(BaseModel):
    model_config = ConfigDict(strict=True)

    trial_id: int = Field(gt=0)
    output: JsonValue
    agent_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    usage: dict[str, JsonValue] | None = None
    trace: dict[str, JsonValue] | None = None


class ProbeError(RuntimeError):
    def __init__(self, code: str, status_code: int | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def probe_agent_v1(
    endpoint: str,
    api_key: str,
    request: TrialRequest,
    *,
    timeout_sec: float = 5,
) -> TrialResponse:
    """유효한 응답을 반환하고 HTTP·연결·형식 실패는 ProbeError로 구분한다."""
    result, _ = _request_trial(endpoint, api_key, request, timeout_sec)
    return result


def diagnose_agent_v1(
    endpoint: str,
    api_key: str,
    request: TrialRequest,
    *,
    timeout_sec: float = 5,
    external_https: bool = False,
) -> dict[str, JsonValue]:
    """시험 호출 한 건을 기본 진단 JSON으로 변환한다. elapsed_ms는 클라이언트가 측정한 경과 시간이다."""
    started = perf_counter()
    try:
        if external_https:
            result, http_status = _request_https_trial(endpoint, api_key, request, timeout_sec)
        else:
            result, http_status = _request_trial(endpoint, api_key, request, timeout_sec)
    except ProbeError as error:
        outcome = {
            "status": "failed",
            "error_code": error.code,
            "http_status": error.status_code,
            "response_format_valid": False if error.code == "invalid_response" else None,
            "output": None,
            "agent_version": None,
        }
    else:
        outcome = {
            "status": "ok",
            "error_code": None,
            "http_status": http_status,
            "response_format_valid": True,
            "output": result.output,
            "agent_version": result.agent_version,
        }
    return {
        "trial_id": request.trial_id,
        **outcome,
        "elapsed_ms": round((perf_counter() - started) * 1000, 1),
        "unavailable_metrics": ["token_cost", "tool_diagnostics"],
    }


def _request_trial(endpoint: str, api_key: str, request: TrialRequest, timeout_sec: float) -> tuple[TrialResponse, int]:
    try:
        url = httpx.URL(endpoint)
    except (httpx.InvalidURL, TypeError):
        raise ProbeError("invalid_endpoint") from None
    # shortcut: 로컬 fixture만 허용. 고객 URL 정책과 승인된 전송 경로를 정한 뒤 외부 주소를 연다.
    if url.scheme != "http" or url.host != "127.0.0.1" or url.userinfo or url.query or url.fragment:
        raise ProbeError("invalid_endpoint")
    if not api_key or not api_key.isascii() or not all(33 <= ord(char) <= 126 for char in api_key):
        raise ProbeError("invalid_api_key")
    if not math.isfinite(timeout_sec) or not 0 < timeout_sec <= 300:
        raise ProbeError("invalid_timeout")

    try:
        with httpx.Client(timeout=timeout_sec, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                url,
                json=request.model_dump(),
                headers={"Authorization": f"Bearer {api_key}"},
            )
    except httpx.TimeoutException:
        raise ProbeError("timeout") from None
    except httpx.RequestError:
        raise ProbeError("connection_error") from None

    if response.status_code == 401:
        raise ProbeError("authentication_failed", 401)
    if not response.is_success:
        raise ProbeError("http_error", response.status_code)
    try:
        result = TrialResponse.model_validate_json(response.content)
    except ValidationError:
        raise ProbeError("invalid_response", response.status_code) from None
    if result.trial_id != request.trial_id:
        raise ProbeError("invalid_response", response.status_code)
    _reject_credential_echo(result, api_key, response.status_code)
    return result, response.status_code

def _contains_key(value: JsonValue, key: str) -> bool:
    if isinstance(value, str):
        return key in value
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    if isinstance(value, dict):
        return any(key in name or _contains_key(item, key) for name, item in value.items())
    return False


def _reject_credential_echo(result: TrialResponse, api_key: str, status: int) -> None:
    # Neither local nor HTTPS diagnostics may expose the operator's credential in the report.
    if _contains_key(result.output, api_key) or api_key in result.agent_version:
        raise ProbeError("invalid_response", status)


def _request_https_trial(endpoint: str, api_key: str, request: TrialRequest, timeout_sec: float):
    if not 16 <= len(api_key) <= 2048 or not api_key.isascii() or not all(33 <= ord(c) <= 126 for c in api_key):
        raise ProbeError("invalid_api_key")
    if not math.isfinite(timeout_sec) or not 0 < timeout_sec <= 5:
        raise ProbeError("invalid_timeout")
    try:
        status, raw = post_https(endpoint, api_key, request.model_dump_json().encode("utf-8"), timeout_sec)
    except HttpsDiagnosticError as error:
        raise ProbeError(error.code, error.status_code) from None
    try:
        result = TrialResponse.model_validate_json(raw)
    except ValidationError:
        raise ProbeError("invalid_response", status) from None
    if result.trial_id != request.trial_id:
        raise ProbeError("invalid_response", status)
    _reject_credential_echo(result, api_key, status)
    return result, status
