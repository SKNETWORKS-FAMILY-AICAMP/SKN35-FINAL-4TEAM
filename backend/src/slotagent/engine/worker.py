"""① 읽기 실행 코어를 제품 DB와 임대 작업에 연결합니다.

모델은 명시적으로 주입하고 읽기 도구는 deps 또는 신뢰한 stdio 설정으로 연결합니다.
stdio 설정이 있으면 풀이마다 새 세션을 열어 모델 호출 전에 검사하고 최종 저장 전에 닫습니다.
기본값으로 실제 모델을 과금 호출하지 않습니다.
실행 중 DB 트랜잭션을 붙잡지 않고 시작·소유권 확인·응답별 비용·최종 저장을 짧게 처리합니다.
"""

from __future__ import annotations

import copy
import time
from contextlib import ExitStack
from dataclasses import replace
from decimal import Decimal

from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slotagent.common import contracts, queue
from slotagent.common.db_names import col
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import Price, add_cost
from slotagent.common.snapshot import HARNESS_VERSION, model_names, trial_seed
from slotagent.engine import advance
from slotagent.engine.costs import is_recorded, record_trial_cost, recorded_costs
from slotagent.engine.loop import Dependencies, RunCancelled, RunResult, run_agent

# 시도 사이 대기(초). 시도마다 잠금 대기 상한이 따로 있습니다.
FINAL_SAVE_DELAYS = (0.5, 1, 2, 4)
OWNER_CHECK_SEC = 2.0


def run_trial(
    conn,
    trial_id: int,
    *,
    deps: Dependencies | None = None,
    job: dict | None = None,
    stdio=None,
    cancel_signals=(),
    agents=None,
) -> RunResult | None:
    """풀이 하나를 시작하고 결과와 다음 단계 요청을 저장합니다.

    외부 트랜잭션이 없는 연결을 넘겨야 합니다. 완료된 풀이·예산 중단은 아무것도 실행하지 않습니다.
    큐 실행은 job을 넘겨 임대·시도 토큰을 함께 검사합니다. job 생략은 독립 실행·검증용입니다.
    agents(eng_external.AgentSetups)는 외부 에이전트 후보(whole_agent, cli)를 실행할 워커만 넘깁니다.
    """
    if deps is None:
        raise NotImplementedError("모델과 읽기 도구 어댑터를 deps로 명시하세요. Docker 연결은 다음 단계입니다.")
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("실행 시작 전 외부 트랜잭션을 끝내고 독립된 연결을 넘기세요.")
    # 시작 트랜잭션은 모델·도구를 부르기 전이라 잠금 경합으로 롤백되면 그대로 다시 해도 안전합니다.
    started = queue.retry_transient(lambda: _start_trial(conn, trial_id, deps, job))
    if started is None:
        return None
    row, snap, price_id, price = started

    try:
        return _execute_trial(conn, row, snap, price_id, price, deps, job, stdio, cancel_signals, agents)
    except BaseException as exc:
        # 모델·도구·최종 저장 어디서 실패해도 현재 시도만 반환합니다.
        # 자동 재호출은 하지 않습니다. 호출자가 원인을 고친 뒤 다시 실행합니다.
        try:
            if job is None:
                queue.retry_transient(lambda: _release_attempt(conn, trial_id, row["attempt"], row["experiment_id"]))
            else:

                def release():
                    with queue.transaction(conn):
                        queue.guard(conn, job)
                        _release_attempt(conn, trial_id, row["attempt"], row["experiment_id"])

                queue.retry_transient(release)
        except queue.LeaseLost:
            pass  # 만료 뒤의 상태 복구는 회수 워커만 담당합니다.
        except Exception as recovery_error:
            exc.add_note(f"풀이 상태 복구 실패({type(recovery_error).__name__}): DB 연결과 현재 attempt를 확인하세요.")
        raise


def _start_trial(conn, trial_id, deps, job, source="platform"):
    """시작 검사와 running 표시를 한 트랜잭션으로. 실행하지 않을 풀이면 None (작업은 이미 끝냄).
    source = 실행하는 쪽(sa_trials.record_source). 러너·관문 배정은 deps 없이 부릅니다 (engine/runner_queue, engine/eng_cli_gateway)."""
    with queue.transaction(conn):
        if job is not None:
            if job["kind"] != queue.TRIAL_KINDS[source] or job["payload"]["trial_id"] != trial_id:
                raise ValueError("풀이와 작업이 일치하지 않습니다.")
            queue.guard(conn, job)
        conn.execute(
            """SELECT e.experiment_id FROM sa_experiments e JOIN sa_trials t USING (experiment_id)
               WHERE t.trial_id=%s FOR NO KEY UPDATE OF e""",
            (trial_id,),
        )
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                """SELECT t.*, ec.config_snapshot, ec.config_hash, k.code AS task_code, k.prompt, k.seed, k.confirmation, k.write_scenario, e.prereg, e.status AS exp_status
                   FROM sa_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                   JOIN sa_tasks k USING (task_id) JOIN sa_experiments e ON e.experiment_id=t.experiment_id
                   WHERE t.trial_id=%s FOR UPDATE OF t""",
                (trial_id,),
            ).fetchone()
        if row is None:
            raise ValueError("풀이가 없습니다.")
        if row["status"] in {"finished", "error", "cancelled"} or row["exp_status"] not in {"locked", "running"}:
            if job is not None:
                queue.finish(conn, job)
            return None
        if row["status"] != "pending":
            raise ValueError("이미 실행 중인 풀이는 임대 회수 절차 없이 다시 시작할 수 없습니다.")
        snap = contracts.validate("config_snapshot", row["config_snapshot"])
        if canonical_hash(snap) != row["config_hash"]:
            raise ValueError("실행 스냅샷의 해시가 일치하지 않습니다.")
        if row["record_source"] != source:
            raise ValueError("러너·고객 기록은 전용 수신 경로를 사용하세요.")
        external = _is_external(snap)
        if source == "runner" and "whole_agent" in snap:
            raise ValueError("에이전트 전체 비교는 러너로 실행하지 않습니다.")
        if (source == "gateway") != (external and snap["whole_agent"]["network"] == "open"):
            raise ValueError("고객 PC 에서 도는 에이전트의 풀이만 관문으로 실행합니다.")
        if source == "gateway":   # 모델을 고객 쪽에서 직접 불러 가격을 모름
            price_id, price, missing = {}, {}, False
        elif external:
            from slotagent.engine.eng_external import check_runnable

            found = {m["name"]: _price(conn, m["name"]) for m in check_runnable(snap["whole_agent"])}
            price_id, price = ({name: pair[n] for name, pair in found.items()} for n in (0, 1))   # 모델마다 하나씩
            missing = None in price_id.values()
        else:
            found = {name: _price(conn, name) for name in model_names(snap)}
            price_id, price = (next(iter(found.values())) if len(found) == 1 else
                               ({name: pair[n] for name, pair in found.items()} for n in (0, 1)))
            missing = any(pair[0] is None for pair in found.values()) and (deps is None or not deps.model.is_fake)
        if missing:
            raise ValueError("실제 모델 호출 전에 settings 가격표를 등록하세요.")
        if not advance.check_budget(conn, row["experiment_id"]):
            if job is not None:
                queue.finish(conn, job)
            return None
        advance.mark_running(conn, row["experiment_id"])
        conn.execute(
            "UPDATE sa_trials SET status='running', started_at=now(), harness_version=%s WHERE trial_id=%s",
            (HARNESS_VERSION, trial_id),
        )
    return row, snap, price_id, price


def _price(conn, model_name: str) -> tuple[int | None, Price]:
    row = conn.execute(
        """SELECT setting_id, value FROM sa_settings WHERE scope='global' AND scope_ref='' AND key=%s
           AND valid_from<=now() ORDER BY valid_from DESC, setting_id DESC LIMIT 1""",
        ("price." + model_name,),
    ).fetchone()
    if row is None:
        return None, Price()
    contracts.validate("settings", row[1], part="price")
    return row[0], Price(Decimal(str(row[1]["in_per_1k_krw"])), Decimal(str(row[1]["out_per_1k_krw"])))


def _price_id(price_id, span):
    """span 을 만든 모델의 가격표 번호. 모델이 여럿이면(외부 에이전트·역할별 모델) {모델 이름: 번호} 입니다."""
    return price_id[span["name"]] if isinstance(price_id, dict) else price_id


def _is_external(snap) -> bool:
    return snap.get("whole_agent", {}).get("run_by") == "cli"


def _release_attempt(conn, trial_id, attempt, experiment_id):
    with queue.transaction(conn):
        status = conn.execute(
            "SELECT status FROM sa_experiments WHERE experiment_id=%s FOR NO KEY UPDATE", (experiment_id,)
        ).fetchone()[0]
        released = conn.execute(
            """UPDATE sa_trials SET status='pending', attempt=attempt+1, started_at=NULL
               WHERE trial_id=%s AND status='running' AND attempt=%s RETURNING trial_id""",
            (trial_id, attempt),
        ).fetchone()
        if released and status in {"stopped", "failed"}:
            conn.execute("UPDATE sa_trials SET status='cancelled' WHERE trial_id=%s", (trial_id,))


def _execute_trial(conn, row, snap, price_id, price, deps, job, stdio=None, cancel_signals=(), agents=None):
    trial_id = row["trial_id"]

    def lost_in_transaction() -> bool:
        # 읽기만 합니다. 작업 행을 잠그면 임대 연장이 기다리다 만료될 수 있습니다. 저장은 queue.guard 로 잠그고 다시 봅니다.
        lease = (job["job_id"], job["attempts"], job["leased_by"]) if job is not None else (None, None, None)
        return conn.execute(
            """SELECT 1 FROM sa_trials t JOIN sa_experiments e USING (experiment_id)
               WHERE t.trial_id=%s AND t.status='running' AND t.attempt=%s AND e.status IN ('locked','running')
                 AND (%s::bigint IS NULL OR EXISTS (SELECT 1 FROM sa_jobs WHERE job_id=%s AND status='leased'
                      AND attempts=%s AND leased_by=%s AND lease_until>clock_timestamp()))""",
            (trial_id, row["attempt"], lease[0], *lease),
        ).fetchone() is None

    def owner_lost() -> bool:
        with queue.transaction(conn):
            return lost_in_transaction()

    checked = None

    def cancelled() -> bool:
        # 모델·도구 호출 앞뒤마다 불려, 먼 DB 에서는 풀이 시간의 3분의 1을 씀. 취소는 최대 OWNER_CHECK_SEC 늦게 알아챔.
        # 모델 호출의 앞뒤와 결과 저장 앞에서는 늘 다시 확인합니다. 밖으로 쓰기를 보내는 실행은 매번 확인합니다.
        nonlocal checked
        if deps.cancelled():
            return True
        if deps.send_write is None and checked is not None and time.monotonic() - checked < OWNER_CHECK_SEC:
            return False
        lost = queue.retry_transient(owner_lost)
        checked = None if lost else time.monotonic()
        return lost

    def model_received(span):
        # 임대 상실 뒤 도착한 응답도 비용은 보존합니다. 결과 펜싱과 분리합니다.
        nonlocal checked
        checked = None   # 응답을 기다리는 동안 중단됐을 수 있음
        record_trial_cost(
            conn,
            trial_id=trial_id,
            attempt=row["attempt"],
            span=span,
            experiment_id=row["experiment_id"],
            price_setting_id=_price_id(price_id, span),
        )
        deps.on_model_span(span)

    def before_model_call(reserved=0):
        # 보고서 ⑨: 시작 전 한 번만 보면 진행 중 풀이가 예산을 계속 넘김. 새 호출마다 커밋된 장부 합으로 확인.
        # shortcut: 예약 장부 없음 → 확인을 통과한 동시 호출(풀이·판정)의 비용만큼은 넘을 수 있음. 상한 보장이 필요하면 예약 칸 추가
        nonlocal checked

        def budget_ok():
            with queue.transaction(conn):
                if not advance.check_budget(conn, row["experiment_id"], reserved):   # 넘었으면 실험 stopped(budget)까지 커밋
                    return False
                if lost_in_transaction():   # 예산을 보는 동안 중단·만료됐을 수 있어 호출 바로 앞에서 봄
                    raise RunCancelled("풀이가 취소됐거나 현재 시도의 소유권을 잃었습니다.")
                return True

        ok = queue.retry_transient(budget_ok)
        if not ok:
            raise RunCancelled("예산에 도달해 새 모델 호출을 보내지 않습니다.")
        checked = time.monotonic()

    external, extra = _is_external(snap), None
    if external and (agents is None or stdio is None):
        raise ValueError("외부 에이전트를 실행할 설정이 없는 워커입니다(--agents).")
    with ExitStack() as stack:
        active = replace(deps, price=price, cancelled=cancelled, on_model_span=model_received,
                         before_model_call=before_model_call)
        if stdio is not None:
            execution = {
                "trial_id": trial_id,
                "attempt": row[col("trials", "attempt")],
                "job_id": job[col("jobs", "id")] if job else None,
                "lease_attempt": job[col("jobs", "attempts")] if job else None,
                "task_code": row["task_code"],
            }
            call_tool = stack.enter_context(
                stdio.open(snap, cancel_signals=(deps.cancelled, *cancel_signals), execution=execution)
            )
            active = replace(active, call_tool=call_tool)
        if external:
            from slotagent.engine.eng_external import run_external  # 관문·서버 모듈은 쓸 때만

            # 앞선 풀이에서 사용량을 못 받은 호출의 어림값. 실패해 저장되지 않은 시도의 것은 빠짐.
            earlier = conn.execute(
                """SELECT coalesce(sum((s.attributes->>'gateway.unmeasured_krw')::numeric),0) FROM sa_spans s JOIN sa_trials t USING (trial_id)
                   WHERE t.experiment_id=%s AND s.kind='plan' AND s.name='gateway'""", (row["experiment_id"],)).fetchone()[0]
            trace, extra = run_external(snap, row, active.call_tool, agents, price, cancelled=cancelled, earlier=earlier,
                                        before_model_call=before_model_call, on_model_span=model_received)
        else:
            begun = time.monotonic()
            trace = run_agent(
                snap,
                row["prompt"],
                trial_seed(row["seed"], row["rep"]),
                active,
                prereg=row["prereg"],
                confirmation=row["confirmation"],
                write_scenario=row["write_scenario"],
            ).trace
            if "whole_agent" in snap:
                extra = {"wall_sec": Decimal(str(round(time.monotonic() - begun, 3))), "cost_source": "measured"}
    trace = copy.deepcopy(trace)
    trace.update(trial_id=trial_id, attempt=row["attempt"])
    contracts.validate("trace", trace)
    _save_with_retry(conn, row, trace, trace["run_outcome"], price_id, job, extra)
    return RunResult(trace)


def _save_with_retry(conn, row, trace, outcome, price_id, job, extra=None):
    """일시 잠금이면 저장 트랜잭션만 다시 시도합니다. 모델·도구는 다시 부르지 않습니다.

    실패한 시도는 모두 롤백되고, 시도마다 임대·실험 상태·attempt를 다시 검사합니다.
    상한을 넘으면 원래 오류를 올려 기존 작업 재시도 규칙을 따릅니다.
    """
    for delay in (*FINAL_SAVE_DELAYS, None):
        try:
            return _save_result(conn, row, trace, outcome, price_id, job, extra)
        except queue.TRANSIENT_ERRORS:
            if delay is None:
                raise
        time.sleep(delay)


def _save_result(conn, row, trace, outcome, price_id, job, extra=None):
    """결과·trace·비용 확인·다음 단계·작업 완료를 한 트랜잭션으로 저장합니다.

    extra: 에이전트 전체 비교 풀이에만 있는 sa_trials 칸(DB 0020). 없으면 그 칸을 건드리지 않습니다."""
    extra = extra or {}
    trial_id = row["trial_id"]
    with queue.transaction(conn):
        if job is not None:
            queue.guard(conn, job)
        exp_status = conn.execute(
            "SELECT status FROM sa_experiments WHERE experiment_id=%s FOR NO KEY UPDATE", (row["experiment_id"],)
        ).fetchone()[0]
        if exp_status not in {"locked", "running"}:
            raise RunCancelled("실험이 중단되어 결과를 저장하지 않습니다.")
        current = conn.execute(
            "SELECT status, attempt FROM sa_trials WHERE trial_id=%s FOR UPDATE", (trial_id,)
        ).fetchone()
        if current != ("running", row["attempt"]):
            raise RunCancelled("현재 시도의 소유권을 잃어 결과를 저장하지 않습니다.")
        total_cost, span_ids = Decimal(0), {}
        spans = [(span, dict(span.get("attributes", {}))) for span in trace["spans"]]
        # 실험 행을 잠근 동안이라 span 을 한 번에 보냅니다 (하나씩 보내면 다른 워커의 시작·저장이 그만큼 기다림).
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO sa_spans(trial_id,attempt,seq,kind,name,started_at,duration_sec,wait_sec,
                   in_tokens,out_tokens,output,tool_args,tool_result,error,attributes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING span_id""",
                [(
                    trial_id,
                    row["attempt"],
                    span["seq"],
                    span["kind"],
                    span["name"],
                    span["started_at"],
                    span["duration_sec"],
                    span.get("wait_sec", 0),
                    span.get("in_tokens"),
                    span.get("out_tokens"),
                    span.get("output"),
                    Jsonb(span["tool_args"]) if "tool_args" in span else None,
                    span.get("tool_result"),
                    span.get("error"),
                    Jsonb(attrs),
                ) for span, attrs in spans],
                returning=True,
            )
            for span, _ in spans:   # 결과는 넣은 순서대로 하나씩
                span_ids[span["seq"]] = cur.fetchone()[0]
                cur.nextset()
        recorded = recorded_costs(conn, trial_id, row["attempt"])
        for span, attrs in spans:
            if span["kind"] == "llm" and "in_tokens" in span:
                total_cost = add_cost(total_cost, Decimal(attrs["cost_krw"]))
                receipt = {"span": span, "experiment_id": row["experiment_id"], "price_setting_id": _price_id(price_id, span)}
                if not is_recorded(recorded, **receipt):   # 없으면 넣고, 값이 다르면 여기서 오류
                    record_trial_cost(conn, trial_id=trial_id, attempt=row["attempt"], **receipt)
        # DB 트리거가 running 상태와 현재 시도의 span인지 확인하므로 풀이 상태를 바꾸기 전에 넣습니다.
        for intent in trace["write_intents"]:
            conn.execute(
                """INSERT INTO sa_write_intents(trial_id,span_id,tool_name,payload,in_rule_list,user_confirmed)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (
                    trial_id,
                    span_ids[intent["span_seq"]],
                    intent["tool_name"],
                    Jsonb(intent["payload"]),
                    intent["in_rule_list"],
                    intent["user_confirmed"],
                ),
            )
        usage = trace["usage"]
        more = "".join(f",{name}=%s" for name in extra)   # 이름은 워커 코드가 정한 것뿐
        conn.execute(
            f"""UPDATE sa_trials SET status=%s,run_outcome=%s,outcome_reason=%s,finished_at=now(),final_answer=%s,
               in_tokens=%s,out_tokens=%s,tool_desc_tokens=%s,cost_krw=%s,llm_sec=%s,tool_sec=%s,wait_sec=%s,api_retries=%s{more}
               WHERE trial_id=%s AND attempt=%s""",
            (
                "finished" if outcome == "completed" else "error",
                outcome,
                trace.get("outcome_reason"),
                trace["final_answer"],
                usage.get("in_tokens"),
                usage.get("out_tokens"),
                usage.get("tool_desc_tokens"),
                None if extra.get("cost_source") == "none" else total_cost,
                usage["llm_sec"],
                usage["tool_sec"],
                usage["wait_sec"],
                usage.get("api_retries"),
                *extra.values(),
                trial_id,
                row["attempt"],
            ),
        )
        if outcome == "env_error":
            advance.retry_env_error(conn, trial_id)   # 새 행이 생기면 아래는 채점 범위 미완료라 아무것도 안 함
        advance.on_trial_finished(conn, trial_id)
        if job is not None:
            queue.finish(conn, job)
