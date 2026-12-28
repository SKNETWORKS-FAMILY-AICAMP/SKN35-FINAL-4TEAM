"""로컬 테스트 서버. backend에서 uv run uvicorn --app-dir tests external_api_v1_fixture:app."""

import asyncio
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from slotagent.api.external_probe import TrialRequest, TrialResponse

TEST_KEY = "slotagent-local-test"


def verify_key(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]):
    if credentials is None or not compare_digest(credentials.credentials.encode("utf-8"), TEST_KEY.encode("ascii")):
        raise HTTPException(401, "Invalid test key", headers={"WWW-Authenticate": "Bearer"})


app = FastAPI(dependencies=[Depends(verify_key)])


@app.post("/v1/agent", response_model=TrialResponse, response_model_exclude_none=True)
async def answer(request: TrialRequest):
    return TrialResponse(trial_id=request.trial_id, output=request.input, agent_version="local-test-v1")


@app.post("/v1/agent/variant", response_model=TrialResponse, response_model_exclude_none=True)
async def variant(request: TrialRequest):
    return TrialResponse(trial_id=request.trial_id, output=f"B: {request.input}", agent_version="local-test-v2")


@app.post("/v1/agent/slow")
async def slow(request: TrialRequest):
    await asyncio.sleep(1)
    return await answer(request)


@app.post("/v1/agent/invalid-response")
async def invalid_response(request: TrialRequest):
    return {"trial_id": request.trial_id, "output": request.input}


@app.post("/v1/agent/echo-key/{location}")
async def echo_key(request: TrialRequest, location: str):
    output = {
        "text": f"Bearer {TEST_KEY}",
        "nested-value": {"items": [{"value": TEST_KEY}]},
        "nested-key": {"items": [{TEST_KEY: "value"}]},
        "version": "ordinary answer",
    }[location]
    version = f"version-{TEST_KEY}" if location == "version" else "local-test-v1"
    return TrialResponse(trial_id=request.trial_id, output=output, agent_version=version)
