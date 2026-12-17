"""Opt-in basic diagnostic report for an operator-configured API agent."""

import os
from collections import deque
from datetime import UTC, datetime
from threading import Lock
from time import monotonic
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from slotagent.api.external_https import HttpsDiagnosticError, validate_https_endpoint
from slotagent.api.external_probe import TrialRequest, diagnose_agent_v1

router = APIRouter(prefix="/api/diagnostics")
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class BasicDiagnosticRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    questions: Annotated[list[Question], Field(min_length=1, max_length=5)]
    timeout_sec: Annotated[float, Field(ge=0.1, le=5, allow_inf_nan=False)] = 5


def configured_target() -> tuple[str, str, str]:
    """Only the operator can select the target; never accept a URL or key from the request."""
    endpoint = os.environ.get("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", "")
    key = os.environ.get("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", "")
    mode = os.environ.get("SLOTAGENT_BASIC_DIAGNOSTIC_MODE", "local_demo")
    if not endpoint or not key:
        raise HTTPException(503, "Local basic diagnostics are not configured")
    if mode == "external_https":
        try:
            validate_https_endpoint(endpoint)
        except HttpsDiagnosticError:
            raise HTTPException(503, "Invalid HTTPS diagnostic configuration") from None
        if not 16 <= len(key) <= 2048 or not key.isascii() or not all(33 <= ord(c) <= 126 for c in key):
            raise HTTPException(503, "Invalid HTTPS diagnostic configuration")
        return endpoint, key, mode
    if mode != "local_demo":
        raise HTTPException(503, "Invalid diagnostic mode")
    try:
        url = httpx.URL(endpoint)
    except (httpx.InvalidURL, TypeError):
        raise HTTPException(503, "Invalid local diagnostic configuration") from None
    if (
        url.scheme != "http" or url.host != "127.0.0.1" or url.userinfo or url.query or url.fragment
        or not key.isascii() or not all(33 <= ord(char) <= 126 for char in key)
    ):
        raise HTTPException(503, "Invalid local diagnostic configuration")
    return endpoint, key, mode


# External calls are opt-in, one batch at a time, with a conservative per-process cap.
_external_lock = Lock()
_external_attempts: deque[float] = deque()
_EXTERNAL_REQUESTS_PER_MINUTE = 10


@router.post("/external/basic")
def basic_diagnostic(req: BasicDiagnosticRequest) -> dict:
    """Generate a separate report, without invoking experiment, grading or statistics workers."""
    endpoint, key, mode = configured_target()
    if mode == "local_demo":
        return make_report(req, endpoint, key, mode)
    if not _external_lock.acquire(blocking=False):
        raise HTTPException(429, "HTTPS diagnostic busy")
    try:
        now = monotonic()
        while _external_attempts and now - _external_attempts[0] >= 60:
            _external_attempts.popleft()
        if len(_external_attempts) + len(req.questions) > _EXTERNAL_REQUESTS_PER_MINUTE:
            raise HTTPException(429, "HTTPS diagnostic rate limit")
        # Reserve even skipped requests to avoid circumventing the cap through early failures.
        _external_attempts.extend([now] * len(req.questions))
        return make_report(req, endpoint, key, mode)
    finally:
        _external_lock.release()


def make_report(req: BasicDiagnosticRequest, endpoint: str, key: str, mode: str) -> dict:
    rows = []
    stopped_reason = None
    for index, question in enumerate(req.questions, start=1):
        result = diagnose_agent_v1(endpoint, key, TrialRequest(trial_id=index, input=question),
                                   timeout_sec=req.timeout_sec, **({"external_https": True} if mode == "external_https" else {}))
        rows.append({"input": question, **result})
        if result["error_code"] in {
            "authentication_failed", "blocked_address", "dns_failed", "tls_failed", "redirect_blocked",
        }:
            stopped_reason = result["error_code"]
            break

    successes = [row for row in rows if row["status"] == "ok"]
    auth_failures = sum(row["error_code"] == "authentication_failed" for row in rows)
    eligible = len(rows) - auth_failures
    diagnostic_errors = eligible - len(successes)
    versions = sorted({row["agent_version"] for row in successes})
    if len(versions) > 1:
        consistency = "changed"
    elif len(successes) >= 2 and len(successes) == len(req.questions):
        consistency = "consistent"
    else:
        consistency = "insufficient"

    return {
        "schema_version": 1,
        "kind": "external_api_basic_diagnostic",
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": mode,
        "control_level": "C1" if consistency == "consistent" else "C0",
        "version_source": "agent_reported_unverified",
        "version_consistency": consistency,
        "agent_versions": versions,
        "notice": "Response-only diagnosis; answer correctness and failure causes are not assessed.",
        "unavailable_metrics": ["token_cost", "tool_diagnostics", "task_success_rate", "slot_replacement_verdict"],
        "summary": {
            "requested": len(req.questions),
            "attempted": len(rows),
            "succeeded": len(successes),
            "failed": len(rows) - len(successes),
            "authentication_failed": auth_failures,
            "skipped": len(req.questions) - len(rows),
            "stopped_reason": stopped_reason,
            "diagnostic_error_rate": round(diagnostic_errors / eligible, 4) if eligible else None,
            "diagnostic_error_rate_denominator": eligible,
            "mean_success_elapsed_ms": (
                round(sum(row["elapsed_ms"] for row in successes) / len(successes), 1) if successes else None
            ),
        },
        "results": rows,
    }
