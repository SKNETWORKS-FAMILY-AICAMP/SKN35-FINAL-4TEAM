"""① 러너 풀이 배정. 큐·풀이 상태는 여기서만 바꾸고, 인증·응답 조립·배정 기록·제출 저장은 ④ 러너 API 가 맡습니다.

④ 임대 요청 하나의 순서 (외부 트랜잭션이 없는 연결):
    reclaim_expired(conn)
    with queue.transaction(conn):
        assigned = assign_trial(conn, agent_id, runner_name)
        ... 같은 트랜잭션에서 배정 기록 저장 ...
임대 연장은 queue.renew, 제출 저장은 queue.guard → advance.retry_env_error(환경 오류일 때) →
advance.on_trial_finished → queue.finish 를 한 트랜잭션에서 부릅니다.
풀기 전에 환경 오류(MCP 서버 시작·접속 실패)로 못 풀면 give_back 으로 바로 돌려줍니다(외부 트랜잭션 없이).
"""

from typing import NamedTuple

from slotagent.common import queue
from slotagent.common.llm import Price
from slotagent.engine import advance
from slotagent.engine.worker import _start_trial

KIND = queue.TRIAL_KINDS["runner"]


class Assignment(NamedTuple):
    job: dict  # job_id, attempts(= lease_attempt), leased_by(= lease_id), lease_until, payload
    trial: dict  # trial_id, attempt, rep, task_code, prompt, seed, confirmation, write_scenario, prereg, config_hash …
    config_snapshot: dict
    price_setting_id: int
    price: Price


def reclaim_expired(conn) -> int:
    """만료된 러너 임대를 회수합니다. 3번 빌려 간 풀이는 플랫폼 풀이와 같이 advance.close_exhausted 가 error 로 닫습니다."""
    reclaimed = queue.reclaim(conn, kinds=(KIND,), max_attempts=advance.TRIAL_JOB_MAX_ATTEMPTS)
    advance.close_exhausted(conn)
    return reclaimed


# 러너가 돌려줄 때 적을 수 있는 원인. 사람 검토 없이 닫을 수 있게 advance.JOB_FAILURE_REASONS 에 있는 것만 받습니다.
GIVE_BACK_REASONS = frozenset({"env_mcp_server_down"})


def give_back(conn, job: dict, reason: str = "env_mcp_server_down") -> None:
    """받은 풀이를 임대 만료(600초)를 기다리지 않고 돌려줍니다. 시도는 하나 쓴 것으로 셉니다.
    아직 3번이 안 됐으면 다시 줄 수 있게 두고, 3번째면 close_exhausted 가 error 로 닫습니다(만료 회수와 같은 규칙).
    임대를 잃었으면 queue.LeaseLost 를 올립니다(④ API 는 이미 회수된 것으로 응답)."""
    if reason not in GIVE_BACK_REASONS:
        raise ValueError(f"돌려줄 수 있는 원인이 아닙니다: {reason}")
    retry = job["attempts"] < advance.TRIAL_JOB_MAX_ATTEMPTS
    queue.fail(conn, job, retry=retry, error=reason)
    if not retry:
        advance.close_exhausted(conn)


def assign_trial(conn, agent_id: int, runner_name: str) -> Assignment | None:
    """이 에이전트의 다음 풀이를 빌리고 running 으로 표시합니다. 줄 것이 없으면 None. 호출자 트랜잭션에서 부릅니다."""
    if type(agent_id) is not int or agent_id < 1:
        raise ValueError("인증으로 확인한 에이전트 번호가 필요합니다.")  # None 이면 모든 에이전트의 작업이 열립니다
    while (job := queue.take(conn, runner_name, kinds=(KIND,), agent_id=agent_id)) is not None:
        started = _start_trial(conn, job["payload"]["trial_id"], None, job, source="runner")
        if started is not None:
            row, snap, price_id, price = started
            return Assignment(job, row, snap, price_id, price)
        # 이미 끝났거나 멈춘 실험의 작업은 _start_trial 이 끝냈으니 다음 작업을 봅니다.
    return None
