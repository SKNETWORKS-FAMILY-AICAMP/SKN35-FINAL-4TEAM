"""외부 에이전트 API v1 시험 호출. 로컬 테스트 서버에서 계약을 확인한다."""

import math
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, ValidationError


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
    return result
