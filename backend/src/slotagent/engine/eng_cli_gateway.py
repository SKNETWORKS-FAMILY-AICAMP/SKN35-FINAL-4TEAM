"""① 고객 PC 의 에이전트가 푸는 원격 관문, 작업 큐·DB 판 (계약 api cli_*, 12/28). 시행을 여닫는 부분은 시험판(eng_remote_gateway)을 이어받습니다.

  start      러너 토큰의 에이전트가 시작한 실험에서 다음 풀이(gateway_trial 작업)를 빌려 줌. 에이전트마다 한 번에 하나
  heartbeat  올 때마다 작업 임대를 연장. LOST_SEC 동안 끊기면 풀이를 닫고 다시 배정(3번까지)
  finish     기록을 저장하고 끝냄. 채점은 다른 풀이와 같은 grade 작업이 하고, 정답 여부는 알려 주지 않음

연습 자료는 이 프로세스가 동결 파일에서 읽습니다. P-03(풀이마다 새 컨테이너)과 달라 기록에 gateway.practice=in_process 를 남깁니다.
시행 상태는 메모리에만 있어 프로세스 하나로만 띄웁니다. 꺼지면 임대가 끝난 뒤 다시 배정됩니다.

실행: python -m slotagent.engine.eng_cli_gateway --public-url https://...
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import secrets
from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import NamedTuple

import jsonschema
from mcp import types
from starlette.responses import JSONResponse, Response

from slotagent.common import checks, contracts, db, queue
from slotagent.engine import advance, eng_cli, fixed_tools
from slotagent.engine.eng_agent_push import end_reason
from slotagent.engine.eng_gateway import ReadOnlyPack, TrialKey
from slotagent.engine.eng_gateway import _error as _tool_error
from slotagent.engine.eng_remote_gateway import DrainingServer, RemoteGateway, _error, _Run
from slotagent.engine.loop import RunCancelled
from slotagent.engine.worker import _save_with_retry, _start_trial
from slotagent.engine.write_proxy import fill_defaults
from slotagent.intake.runner_credentials import token_hash

log = logging.getLogger(__name__)
KIND = queue.TRIAL_KINDS["gateway"]
PROTOCOL = 1
HEARTBEAT_SEC = 15
LEASE_SEC = 180   # 신호가 올 때마다 다시 채움. 관문이 꺼지면 이만큼 뒤에 다시 배정됨


class _TaskPack:
    """관문이 읽는 평가팩 모양. 문항은 DB 행, 도구는 실험 스냅숏, 자료는 동결 파일입니다."""

    same_builtins = True   # 채점 문맥(eng_context.from_snapshot)과 같게 사용자 확인 도구를 늘 보여 줌

    def __init__(self, snap: dict, row: dict, pack: ReadOnlyPack):
        self.tools, self.environment, self.sha256 = snap["tools"], pack.environment, pack.sha256
        self.clarify_invalid_calls = pack.clarify_invalid_calls
        self.connect, self.disconnect, self._call = pack.connect, pack.disconnect, pack.call
        self.tool_search = snap.get("tool_search")
        self._fixed = {t["name"]: t for t in self.tools if fixed_tools.is_fixed_read(t)}
        self.scopes = {"": "in_scope"}   # 범위는 실험을 만들 때 정해 DB 에 있음(P-01)
        self._task = {"code": row["task_code"], "template": "", "prompt": row["prompt"],
                      "confirmation": row["confirmation"], "write_scenario": row["write_scenario"]}

    def task(self, code: str) -> dict:
        return self._task

    async def call(self, data, name: str, args: dict, seconds: float):
        if (tool := self._fixed.get(name)) is None:
            return await self._call(data, name, args, seconds)
        try:   # 직접 만든 조회 도구는 정해 둔 응답으로 (engine/loop.py 와 같은 규칙)
            jsonschema.validate(args, tool["parameters"])
        except jsonschema.ValidationError:
            return _tool_error("invalid_tool_arguments"), "agent_invalid_tool_call"
        text = fixed_tools.match(tool, fill_defaults(tool["parameters"], args))
        return types.CallToolResult(content=[types.TextContent(type="text", text=fixed_tools.no_match() if text is None else text)],
                                    isError=text is None), "tool_error" if text is None else None


class Given(NamedTuple):
    agent_id: int
    job: dict
    row: dict
    snap: dict
    pack: _TaskPack

    @property
    def key(self) -> tuple[int, int]:
        return self.row["trial_id"], self.row["attempt"]

    @property
    def timeout_sec(self) -> float:
        return self.snap["runtime"]["timeout_sec"]


class CliGateway(RemoteGateway):
    def __init__(self, connect, public_url: str, *, max_active: int = 8, **options):
        super().__init__(None, public_url, secrets.token_urlsafe(32), None, max_active=max_active, **options)
        self.connect = connect
        self._busy: set[int] = set()   # 풀이를 받는 중이거나 푸는 중인 에이전트

    async def _who(self, token: str) -> int | None:
        def find():
            with self.connect() as conn:
                row = conn.execute("SELECT agent_id FROM sa_agents WHERE runner_token_hash=%s AND runner_token_revoked_at IS NULL",
                                   (token_hash(token),)).fetchone()
            return row and row[0]
        return await asyncio.to_thread(find) if token else None

    async def _start(self, data: dict, who: int) -> Response:
        if contracts.errors("api", data, part="cli_start_request"):
            return _error(422, "invalid_request")
        if data["protocol"] != PROTOCOL:
            return _error(409, "protocol_mismatch")
        if self.draining:
            return _error(503, "gateway_draining")
        if who in self._busy or len(self._busy) >= self.max_active:
            return _error(429, "too_many_trials")
        self._busy.add(who)
        run = given = None
        try:
            given = await asyncio.to_thread(self._assign, who, data["setup_hash"])
            if isinstance(given, str):
                return _error(409, given)
            if given is None:
                return Response(status_code=204)
            run = await self._begin(TrialKey(given.snap["whole_agent"]["agent"]["name"], given.row["task_code"], 1), given)
        except Exception as exc:
            log.error("풀이를 열지 못함: %s", type(exc).__name__)   # 문구에는 접속 정보가 섞일 수 있음
            if isinstance(given, Given):
                await asyncio.to_thread(self._give_back, given, type(exc).__name__)
            return _error(500, "internal")
        finally:
            if run is None:
                self._busy.discard(who)
        trial = run.trial
        return JSONResponse(contracts.validate("api", {
            "trial_id": given.row["trial_id"], "attempt": given.row["attempt"], "prompt": trial.task["prompt"], "mcp_url": self.url,
            "mcp_token": trial.credential, "timeout_sec": max(1, int(trial.remaining_sec())), "heartbeat_sec": HEARTBEAT_SEC}, part="cli_start_response"))

    async def _heartbeat(self, data: dict, who: int) -> JSONResponse:
        if contracts.errors("api", data, part="cli_heartbeat_request"):
            return _error(422, "invalid_request")
        run = self._find(data, who)
        if run is not None and not run.done.done():
            try:
                if not await asyncio.to_thread(self._renew, run.given.job):
                    run = None   # 임대를 잃어 저장할 수 없는 풀이
            except queue.TRANSIENT_ERRORS:
                pass   # 잠금 경합은 임대 상실이 아님. 다음 신호에서 다시 연장
        return await super()._heartbeat(data, who) if run is not None else _error(404, "trial_not_found")

    async def _finish(self, data: dict, who: int) -> JSONResponse:
        if contracts.errors("api", data, part="cli_finish_request"):
            return _error(422, "invalid_request")
        run = self._find(data, who)
        if run is None:
            return _error(404, "trial_not_found")
        if not run.finished.is_set():
            run.exit_code, run.reason, run.usage = data["exit_code"], data["reason"], data["usage"]
            run.finished.set()
        try:
            result = await asyncio.shield(run.done)
        except Exception:
            return _error(500, "internal")   # 풀이는 _record 가 이미 돌려보냄
        return JSONResponse(contracts.validate("api", result, part="cli_finish_response")) if result else _error(404, "trial_not_found")

    def _find(self, data: dict, who: int | None = None) -> _Run | None:
        """남의 풀이와 없는 풀이는 같은 404."""
        run = self._runs.get((data["trial_id"], data["attempt"]))
        return run if run is not None and who in (None, run.given.agent_id) else None

    def _assign(self, agent_id: int, setup_hash: str) -> Given | str | None:
        """다음 풀이. 줄 것이 없으면 None, 설정이 달라 못 주면 오류 이름."""
        with self.connect() as conn:
            queue.reclaim(conn, kinds=(KIND,), max_attempts=advance.TRIAL_JOB_MAX_ATTEMPTS)
            advance.close_exhausted(conn)
            while True:
                with queue.transaction(conn):
                    job = queue.take(conn, "cli-gateway", kinds=(KIND,), agent_id=agent_id, setups=[setup_hash], lease_sec=LEASE_SEC)
                    if job is None:
                        waiting = conn.execute(
                            """SELECT 1 FROM sa_jobs WHERE status='queued' AND kind=%s AND payload->>'trial_id' IN (
                                 SELECT t.trial_id::text FROM sa_trials t JOIN sa_experiments e USING (experiment_id)
                                 JOIN sa_agent_versions v USING (agent_version_id) WHERE v.agent_id=%s) LIMIT 1""", (KIND, agent_id)).fetchone()
                        return "setup_changed" if waiting else None
                    started = _start_trial(conn, job["payload"]["trial_id"], None, job, source="gateway")
                if started is None:   # 이미 끝났거나 멈춘 실험의 작업
                    continue
                row, snap = started[:2]
                try:
                    pack = conn.execute("""SELECT p.pack_code, p.version FROM sa_experiments e JOIN sa_pack_versions p USING (pack_version_id)
                                           WHERE e.experiment_id=%s""", (row["experiment_id"],)).fetchone()
                    if row["task_code"] not in eng_cli.gradable(*pack):   # 시작할 때 막았지만 밖으로 내보내기 직전에 다시 봄
                        raise ValueError("이 실행 방식으로 풀 수 없는 문항입니다.")
                    return Given(agent_id, job, row, snap, _TaskPack(snap, row, eng_cli.open_pack(*pack)))
                except Exception as exc:
                    queue.fail(conn, job, retry=False, error=type(exc).__name__)
                    raise

    def _renew(self, job: dict) -> bool:
        with self.connect() as conn:
            return queue.renew(conn, job, lease_sec=LEASE_SEC)

    async def _solve(self, key: TrialKey, opened: asyncio.Future, given: Given | None = None):
        try:
            await super()._solve(key, opened, given)
        finally:
            self._busy.discard(given.agent_id)

    async def _record(self, run: _Run, stopped: str | None) -> dict | None:
        try:
            if stopped == "env_worker_lost" and run.trial.answer is None:
                await asyncio.to_thread(self._give_back, run.given, stopped)
                return None
            return await asyncio.to_thread(self._save, run, stopped)
        except queue.LeaseLost:
            return None   # 다른 시도로 넘어간 풀이
        except Exception as exc:
            stopped_run = isinstance(exc, RunCancelled)   # 실험이 멈춤. 저장하지 않고 작업도 취소로 끝냄
            if not stopped_run:
                log.error("풀이 %s 저장 실패: %s", run.given.key, type(exc).__name__)
            try:
                await asyncio.to_thread(self._give_back, run.given, type(exc).__name__)
            except queue.LeaseLost:
                pass   # 회수하는 쪽이 이미 돌려놓음
            if stopped_run:
                return None
            raise

    def _give_back(self, given: Given, error: str) -> None:
        with self.connect() as conn:
            queue.retry_transient(lambda: queue.fail(
                conn, given.job, retry=given.job["attempts"] < advance.TRIAL_JOB_MAX_ATTEMPTS, error=error))
            advance.close_exhausted(conn)

    def _save(self, run: _Run, stopped: str | None) -> dict:
        trial, given = run.trial, run.given
        launched = stopped or run.reason or ("agent_crash" if run.exit_code else None)
        reason = end_reason(trial, launched)
        at = datetime.fromisoformat(trial.submission["accepted_at"]) if trial.submission else datetime.now().astimezone()
        trial.recorder.add("plan", "gateway", at, 0, attributes={
            **({"gateway.submission": "accepted"} if trial.answer is not None else {}),
            "gateway.practice": "in_process", "gateway.outside_gateway_tools": "unknown",
            "gateway.rejected_calls": list(trial.rejected_calls),
            "gateway.launch": {"reason": launched, "exit_code": run.exit_code},
            **({"gateway.reported_usage": run.usage} if run.usage else {})})   # 에이전트가 알려 준 값이라 토큰 칸에 안 넣음
        trace = trial._redact(trial.recorder.finish(checks.run_outcome_for(reason, given.row["prereg"]), reason, trial.answer, trial.proxy.intents))
        for name in ("in_tokens", "out_tokens", "cost_krw", "api_retries"):   # 모델 호출이 안 보이므로 0 이 아니라 모름
            del trace["usage"][name]
        trace.update(trial_id=given.row["trial_id"], attempt=given.row["attempt"])
        contracts.validate("trace", trace)
        trace["usage"]["llm_sec"] = None
        end = trial.accepted if trial.accepted is not None else trial.finished
        with self.connect() as conn:
            _save_with_retry(conn, given.row, trace, trace["run_outcome"], {}, given.job, {
                "wall_sec": Decimal(str(round(end - trial.started, 3))), "cost_source": "none", "container_used": False, "relay_used": False})
        return {"submitted": trial.answer is not None, "run_outcome": trace["run_outcome"], "outcome_reason": reason}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--public-url", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    DrainingServer(CliGateway(partial(db.connect, autocommit=True), args.public_url), args.host, args.port).run()


if __name__ == "__main__":
    main()
