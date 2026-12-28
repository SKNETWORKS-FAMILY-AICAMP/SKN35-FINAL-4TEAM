"""체크포인트(스키마 orchestrator)와 외부 구동기.

감시는 watch → wait(interrupt) → tick → watch. 구동기는 kind="wait" 대기만 tick 으로 깨웁니다 (승인 대기는 안 건드림).
"""

from __future__ import annotations

import logging
import math
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, suppress

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row

SCHEMA = "orchestrator"
log = logging.getLogger(__name__)


@contextmanager
def checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    """orchestrator 스키마에만 LangGraph 체크포인트 표를 만듭니다 (sa_ 규칙 밖)."""
    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    with psycopg.connect(database_url, autocommit=True, prepare_threshold=0, row_factory=dict_row,
                         options=f"-c search_path={SCHEMA} -c lock_timeout=60s") as conn:
        saver = PostgresSaver(conn)
        saver.setup()
        yield saver


def safe_error(e: BaseException) -> str:
    """로그용: 예외 종류와 난 곳만. 문구에는 문항·정답 값이 섞일 수 있음."""
    frames = traceback.extract_tb(e.__traceback__)
    return type(e).__name__ + (f" ({frames[-1].filename}:{frames[-1].lineno})" if frames else "")


def config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


@contextmanager
def _claim(graph, thread_id: str, *, wait: bool) -> Iterator[bool]:
    """스레드 하나는 한 번에 한 곳에서만 진행. 잠금은 체크포인트 연결에 걸려 프로세스가 죽으면 저절로 풀립니다.
    wait=False 면 남이 쓰는 중일 때 False."""
    # shortcut: 같은 DB 연결을 나눠 쓰는 스레드끼리는 못 막음, 연결을 공유하게 되면 프로세스 안 잠금을 더함
    saver = getattr(graph, "checkpointer", None)
    if not isinstance(saver, PostgresSaver):
        yield True
        return
    key = f"{SCHEMA}:{thread_id}"
    with saver._cursor() as cur:
        cur.execute(f"SELECT {'pg_advisory_lock' if wait else 'pg_try_advisory_lock'}(hashtextextended(%s, 0)) AS got", (key,))
        got = cur.fetchone()["got"] is not False
    try:
        yield got
    finally:
        if got:
            with suppress(psycopg.Error), saver._cursor() as cur:   # 연결이 끊겼으면 잠금도 이미 풀림
                cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))


def step(graph, value, thread_id: str):
    """한 번 진행. durability=sync: 노드가 끝날 때마다 체크포인트를 쓴 뒤 다음으로 (중간에 죽어도 그 노드부터).
    같은 스레드를 다른 곳이 진행 중이면 끝날 때까지 기다림 (60초 넘으면 LockNotAvailable)."""
    with _claim(graph, thread_id, wait=True):
        return graph.invoke(value, config(thread_id), durability="sync")


BIGINT = 2**63 - 1
MAX_DEPTH = 32  # 응답은 몇 단계면 충분. 순환·아주 깊은 값도 이 상한에서 끊김 (재귀 한도 전에)


def _bad_value(v, depth: int = 0) -> bool:
    if depth > MAX_DEPTH:
        return True
    if isinstance(v, dict):
        return any(not isinstance(k, str) or _bad_value(x, depth + 1) for k, x in v.items())
    if isinstance(v, list):
        return any(_bad_value(x, depth + 1) for x in v)
    if type(v) is int:
        return not -BIGINT - 1 <= v <= BIGINT  # 체크포인트 직렬화·DB bigint 범위
    if type(v) is float:
        return not math.isfinite(v)  # NaN·Infinity 는 JSON 값이 아니고 해시도 안 됨
    return not (v is None or isinstance(v, (str, bool)))


def resume(graph, thread_id: str, answer):
    """사용자 응답으로 재개하는 유일한 입구. 응답이 dict·JSON 값·bigint 범위가 아니면 그래프에 넣지 않음
    (넣으면 체크포인트에 먼저 저장돼 같은 오류가 반복됨)."""
    if not isinstance(answer, dict) or _bad_value(answer):
        raise ValueError("invalid_answer")
    return step(graph, Command(resume=answer), thread_id)


def waiting(graph, thread_id: str) -> list[dict]:
    """지금 걸려 있는 interrupt 값들."""
    return [i.value for i in graph.get_state(config(thread_id)).interrupts]


def thread_ids(saver: PostgresSaver) -> list[str]:
    # shortcut: 체크포인트 표 전체에서 스레드를 고름, 스레드가 많아지면 대기 목록 표를 따로 둠
    with saver._cursor() as cur:
        cur.execute("SELECT DISTINCT thread_id FROM checkpoints WHERE checkpoint_ns = '' ORDER BY thread_id")
        return [r["thread_id"] for r in cur.fetchall()]


# 읽기·계획만 하는 노드 (승인 대기·등록·저장·실행 요청·모델 호출은 없음)
RESUMABLE = {("watch",), ("select_plan",), ("choose",), ("propose",)}


def tick(graph, saver: PostgresSaver) -> list[str]:
    """kind="wait" 로 대기 중인 스레드만 한 번씩 재개. 돌려주는 값: 깨운 thread_id."""
    woke = []
    for tid in thread_ids(saver):
        try:
            with _claim(graph, tid, wait=False) as mine:
                if not mine:
                    continue   # 사용자 요청이나 다른 tick 이 진행 중
                state = graph.get_state(config(tid))
                if any(i.value.get("kind") == "wait" for i in state.interrupts):
                    step(graph, Command(resume={"action": "tick"}), tid)
                    woke.append(tid)
                elif not state.interrupts and state.next in RESUMABLE:
                    step(graph, None, tid)  # 지난번에 예외·종료로 멈춤 → 그 노드부터 이어서
                    woke.append(tid)
        except Exception as e:  # 한 스레드가 깨져도 나머지는 깨움. 깨진 스레드는 체크포인트에 남아 다음 tick 에 다시
            log.error("tick 실패: %s %s", tid, safe_error(e))
    return woke
