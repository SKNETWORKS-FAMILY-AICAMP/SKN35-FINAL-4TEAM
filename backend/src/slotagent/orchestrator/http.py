"""오케스트레이터 Backend 의 실제 HTTP 연결부 (설계 6절). 기존 API 를 부르기만 하고 DB 를 직접 쓰지 않습니다.

지금 실제로 잇는 것: 후보 목록·plan-proposal·초안 저장(중복 방지 키)·run·status·최종 결과(results?final=true, 시험용)·후보 등록.
"""

from __future__ import annotations

from collections.abc import Callable

import httpx

from slotagent.common import contracts, session
from slotagent.common.hashing import canonical_hash
from slotagent.orchestrator.graph import BackendError


class HttpBackend:
    def __init__(self, client: httpx.Client, drafts: Callable[[int], list[dict]] | None = None,
                 select_plan: Callable[..., list[dict]] | None = None, select_result: Callable[..., dict] | None = None):
        self.client = client  # base_url 이 정해진 클라이언트 (시험은 FastAPI TestClient)
        self._headers = session.forwarded_headers()  # 챗봇 요청을 보낸 사용자로 API 를 부름
        # shortcut: 개선 초안 API 가 없어 같은 프로세스 함수(improve.drafts_for_experiment·select_plan·select_result 를 감싼 것)를 받음.
        # 오케스트레이터를 API 서버와 떼어 놓을 때 초안 API 를 만듦
        self._drafts, self._select_plan, self._select_result = drafts, select_plan, select_result

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            r = self.client.request(method, path, json=body, headers=self._headers)
        except httpx.HTTPError as e:  # 연결 끊김·시간 초과 → 그래프가 blocked 로 받도록
            raise BackendError("unavailable", type(e).__name__) from None
        try:
            data = r.json()
        except ValueError:
            raise BackendError("bad_response", r.status_code) from None
        if r.status_code >= 400:
            code = data.get("code") if isinstance(data, dict) else None
            raise BackendError(code if isinstance(code, str) else f"http_{r.status_code}", data)
        if not isinstance(data, dict):
            raise BackendError("bad_response", r.status_code)
        return data

    def plan_proposal(self, req: dict) -> dict:
        out = self._call("POST", "/api/experiments/plan-proposal", req)
        if contracts.errors("api", out, "plan_proposal_response"):   # 틀린 계획이 승인 화면까지 가지 않게
            raise BackendError("bad_response", "plan_proposal_response")
        return out

    def run(self, experiment_id: int) -> dict:
        return self._call("POST", f"/api/experiments/{experiment_id}/run")

    def status(self, experiment_id: int) -> dict:
        return self._call("GET", f"/api/experiments/{experiment_id}/status")

    def list_candidates(self, slot_id: int) -> list[dict]:
        return self._call("GET", f"/api/slots/{slot_id}/candidates")["candidates"]

    def create_experiment(self, req: dict, create_key: str) -> int:
        # 같은 create_key 로 다시 보내면 서버가 처음 만든 실험을 돌려줌 (재시작해도 실험 하나)
        # 키는 해시로 보냄 — thread_id 에 공백·한글이 있거나 길어도 계약 모양(출력 가능한 ASCII 200자)에 맞음
        key = canonical_hash(create_key)
        return self._call("POST", "/api/experiments", {**req, "idempotency_key": key})["experiment_id"]

    def final_result(self, experiment_id: int) -> dict | None:
        # 최종 분석만 고름 (?final=true). 아직 없으면 404 not_found → BackendError 로 그래프가 blocked
        res = self._call("GET", f"/api/experiments/{experiment_id}/results?final=true")
        return {"analysis_id": res["analysis_id"], "report_ids": [r["report_id"] for r in res["reports"]],
                "comparisons": res["comparisons"]}

    def register_candidate(self, slot_id: int, req: dict) -> int:
        return self._call("POST", f"/api/slots/{slot_id}/candidates", req)["candidate_id"]

    def drafts(self, experiment_id: int) -> list[dict]:
        return self._local(self._drafts, experiment_id)

    def select_plan(self, experiment_id: int, basis: dict) -> list[dict]:
        return self._local(self._select_plan, experiment_id=experiment_id, basis=basis)

    def select_result(self, dev_experiment_id: int, experiment_id: int, sources: dict[int, int], basis: dict) -> dict:
        return self._local(self._select_result, dev_experiment_id=dev_experiment_id, experiment_id=experiment_id,
                           sources=sources, basis=basis)

    @staticmethod
    def _local(fn, *args, **kwargs):
        if fn is None:
            raise BackendError("not_supported", "개선 초안 함수가 연결되지 않았습니다")
        try:
            return fn(*args, **kwargs)
        except ValueError as e:  # 채점 실행 없음 등 → blocked 로 보여 줌
            raise BackendError("not_ready", str(e)) from None
