"""① 실험 실행·중지·상태. 라우터와 DB 조회만 하고, 상태 바꾸기는 engine.lock·advance 로만 합니다.

GET  /api/experiments             내가 시작한 비교 목록 (비교 기록 화면용, 12/29)
POST /api/experiments/{id}/run    잠금 + 풀이 작업 넣기. 같은 요청을 반복해도 한 번만
POST /api/experiments/{id}/stop   사용자 멈춤. 이미 멈춘 실험이면 지금 상태만 돌려줌
GET  /api/experiments/{id}/status
GET  /api/experiments/{id}/runner   내 PC 에서 푸는 실험이 러너를 기다리는지 (진행 화면의 연결 안내용)
GET  /api/experiments/{id}/results  가장 최근 분석, ?final=true 면 최종 분석(요약·상세 통합 리포트 있는 것, 오케스트레이터용)
POST /api/experiments/{id}/jobs/{job_id}/resume  끝내 실패한 작업 다시 넣기 (12/18)
POST /api/experiments/{id}/grading/continue  채점 중 예산이 모자라 멈춘 실험에 예산을 더해 남은 채점만 잇기 (12/27)
POST /api/experiments/{id}/abandon  실패한 작업이 있는 실험을 failed 로 끝내기 (12/18)

모든 길이 실험을 만든 사람만. 남의 실험과 없는 실험은 같은 404 입니다. 요금제 제한은 eng_limits.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictInt

from slotagent.api import eng_limits
from slotagent.api.eng_intake import ARCHIVED, _user
from slotagent.common import contracts, proposal, queue, session
from slotagent.common.checks import CheckError
from slotagent.common.hashing import canonical_hash
from slotagent.common.snapshot import model_names
from slotagent.engine import advance
from slotagent.engine.eng_tool_check import check_practice_tools
from slotagent.engine.lock import lock_and_enqueue

router = APIRouter(prefix="/api/experiments")
ExperimentId = Annotated[int, Path(ge=1, le=2**63 - 1)]
JobId = Annotated[int, Path(ge=1, le=2**63 - 1)]
STATES = ("pending", "running", "finished", "error", "cancelled")
RECENT_TRIALS = 30  # 진행 화면이 2초마다 받는 최근 풀이 수


def _check_owner(conn, experiment_id: int) -> int:
    user = _user()
    if conn.execute(
        "SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s", (experiment_id, user)
    ).fetchone() is None:
        raise CheckError("not_found", ["실험이 없습니다."])
    return user


def status(conn, experiment_id: int) -> dict:
    """계획 단위(후보, 문항, 반복)마다 마지막 실행으로 셉니다. 초안은 풀이 행이 없으므로 계획 수를 pending 으로 셉니다."""
    with queue.transaction(conn):
        # 한 문장으로 읽어 세는 동안 상태·풀이가 바뀌어도 같은 시점입니다.
        row = conn.execute(
            """SELECT e.status, e.stop_reason, experiment_budget_krw(e.experiment_id),
                 CASE WHEN jsonb_typeof(e.plan->'tasks')='array' THEN jsonb_array_length(e.plan->'tasks') ELSE 0 END * e.reps
                   * (SELECT count(*) FROM sa_experiment_candidates c WHERE c.experiment_id=e.experiment_id),
                 (SELECT coalesce(jsonb_object_agg(s, n), '{}') FROM (
                    SELECT status AS s, count(*) AS n FROM (
                      SELECT DISTINCT ON (experiment_candidate_id, task_id, rep) status FROM sa_trials t
                      WHERE t.experiment_id=e.experiment_id
                      ORDER BY experiment_candidate_id, task_id, rep, run_no DESC) last GROUP BY status) counts),
                 (SELECT count(*) FROM sa_trials t WHERE t.experiment_id=e.experiment_id AND t.run_no > 1),
                 (SELECT coalesce(sum(cost_krw),0) FROM sa_cost_ledger l WHERE l.experiment_id=e.experiment_id),
                 (SELECT max(grading_run_id) FROM sa_grading_runs g WHERE g.experiment_id=e.experiment_id),
                 (SELECT max(analysis_id) FROM sa_analyses a WHERE a.experiment_id=e.experiment_id)
               FROM sa_experiments e WHERE e.experiment_id=%s""",
            (experiment_id,),
        ).fetchone()
    if row is None:
        raise CheckError("not_found", ["실험이 없습니다."])
    state, stop_reason, budget, planned, counts, reruns, cost, grading, analysis = row
    failed = advance.failed_jobs(conn, experiment_id) if state in {"locked", "running"} else []
    trials = {name: counts.get(name, 0) for name in STATES}
    if state == "draft":
        trials["pending"] = planned
    if not sum(trials.values()):
        raise CheckError("invalid_plan", ["실험에 후보나 문항이 없습니다."])
    return contracts.validate(
        "api",
        {
            "experiment_id": experiment_id,
            "status": state,
            "stop_reason": stop_reason,
            "trials_total": sum(trials.values()),
            "trials": trials,
            "env_reruns": reruns,
            "cost_krw": float(cost),
            "budget_krw": None if budget is None else float(budget),
            "latest_grading_run_id": grading,
            "latest_analysis_id": analysis,
            "failed_jobs": failed,
            "grading_continue": _grading_continue(conn, experiment_id, state, stop_reason, budget, cost),
        },
        part="status_response",
    )


def progress(conn, experiment_id: int) -> dict | None:
    """진행 화면용 경과시간·채점 수·최근 풀이. 초안이면 None.

    끝나기 전에 결과가 보이지 않게 성공·실패, 실패 이유, 문항 글·이름은 넣지 않습니다.
    error 에는 후보가 못 푼 것과 시간 초과도 있어 finished 와 나누지 않고 ended 로만 줍니다.
    """
    row = conn.execute(
        """SELECT greatest(0, extract(epoch FROM CASE WHEN e.status IN ('locked','running') THEN now() ELSE coalesce(greatest(
                    (SELECT max(finished_at) FROM sa_trials t WHERE t.experiment_id=e.experiment_id),
                    (SELECT max(finished_at) FROM sa_grading_runs r WHERE r.experiment_id=e.experiment_id),
                    (SELECT max(created_at) FROM sa_analyses a WHERE a.experiment_id=e.experiment_id)), e.locked_at) END
                  - e.locked_at))::int,
                  (SELECT count(*) FROM sa_trial_grades tg WHERE tg.grading_run_id=g.grading_run_id),
                  (SELECT count(*) FROM sa_effective_trials t WHERE t.experiment_id=e.experiment_id
                     AND t.run_outcome<>'env_error' AND (g.upto_batch_no IS NULL OR t.batch_no<=g.upto_batch_no)),
                  g.grading_run_id
           FROM sa_experiments e
           LEFT JOIN LATERAL (SELECT grading_run_id, upto_batch_no FROM sa_grading_runs
                              WHERE experiment_id=e.experiment_id ORDER BY grading_run_id DESC LIMIT 1) g ON true
           WHERE e.experiment_id=%s AND e.locked_at IS NOT NULL""", (experiment_id,)).fetchone()
    if row is None:
        return None
    elapsed, graded, total, grading = row
    trials = conn.execute(
        """SELECT t.trial_id, c.label, p.no, t.rep + 1, t.run_no, CASE t.status WHEN 'running' THEN 'running' ELSE 'ended' END,
                  greatest(0, extract(epoch FROM coalesce(t.finished_at, now()) - t.started_at))::int
           FROM (SELECT * FROM sa_trials WHERE experiment_id=%(exp)s AND status IN ('running','finished','error')
                 ORDER BY (status='running') DESC, finished_at DESC, trial_id DESC LIMIT %(limit)s) t
           JOIN sa_experiment_candidates c USING (experiment_candidate_id)
           JOIN (SELECT (x.task->>'task_id')::bigint AS task_id, x.no::int AS no FROM sa_experiments e,
                   jsonb_array_elements(e.plan->'tasks') WITH ORDINALITY AS x(task, no)
                 WHERE e.experiment_id=%(exp)s) p ON p.task_id=t.task_id
           ORDER BY (t.status='running') DESC, t.finished_at DESC, t.trial_id DESC""",
        {"exp": experiment_id, "limit": RECENT_TRIALS}).fetchall()
    keys = ("trial_id", "label", "task_no", "rep", "run_no", "status", "sec")
    return {"elapsed_sec": elapsed, "grading": None if grading is None else {"graded": graded, "total": total},
            "recent_trials": [dict(zip(keys, trial, strict=True)) for trial in trials]}


def comparisons_for_analysis(
    conn, analysis_id: int, *, include_values: bool = False, include_statistics: bool = False,
) -> list[dict]:
    values = ", c.baseline_value, c.candidate_value" if include_values else ""
    if include_statistics:
        values += ", c.diagnostics, c.extra_needed, c.exclusions"
    comparisons = conn.execute(
        f"""SELECT c.comparison_id, ec.label, eb.label, c.metric, c.diff::float8, c.ci_low::float8, c.ci_high::float8,
                  c.ci_level::float8, c.verdict, c.reason, c.n_templates, c.n_tasks{values}
           FROM sa_comparisons c
           JOIN sa_experiment_candidates ec ON ec.experiment_candidate_id=c.exp_candidate_id
           JOIN sa_experiment_candidates eb ON eb.experiment_candidate_id=c.baseline_id
           WHERE c.analysis_id=%s ORDER BY c.comparison_id""",
        (analysis_id,),
    ).fetchall()
    keys = ("comparison_id", "label", "baseline_label", "metric", "diff", "ci_low", "ci_high", "ci_level", "verdict",
            "reason", "n_templates", "n_tasks")
    if include_values:
        keys += ("baseline_value", "candidate_value")
    if include_statistics:
        keys += ("diagnostics", "extra_needed", "exclusions")
    return [dict(zip(keys, row, strict=True)) for row in comparisons]


def results(conn, experiment_id: int, final: bool = False) -> dict:
    # shortcut: 시험용 읽는 길 (③·공동 라우트, 4명 확인 전). 상태와 분석을 한 시점에 읽지 않음, 화면에 붙일 때 묶음
    latest = status(conn, experiment_id)["latest_analysis_id"]
    analysis_id = advance.final_analysis_id(conn, experiment_id) if final else latest
    if analysis_id is None:
        raise CheckError("not_found", ["최종 분석이 아직 없습니다." if final else "분석이 아직 없습니다."])
    is_interim = conn.execute("SELECT is_interim FROM sa_analyses WHERE analysis_id=%s", (analysis_id,)).fetchone()[0]
    reports = conn.execute(
        "SELECT report_id, kind FROM sa_reports WHERE experiment_id=%s AND analysis_id=%s ORDER BY report_id",
        (experiment_id, analysis_id),
    ).fetchall()
    return contracts.validate(
        "api",
        {
            "experiment_id": experiment_id,
            "analysis_id": analysis_id,
            "is_interim": is_interim,
            "comparisons": [
                {key: value for key, value in row.items() if key not in {"n_templates", "n_tasks"}}
                for row in comparisons_for_analysis(conn, analysis_id)
            ],
            "reports": [{"report_id": i} for i, _ in reports],
            "primary_report_id": next((i for i, k in reports if k == "unified"), None),
        },
        part="results_response",
    )


def stop(conn, experiment_id: int) -> dict:
    with queue.transaction(conn):
        row = conn.execute(
            "SELECT status FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (experiment_id,)
        ).fetchone()
        if row is None:
            raise CheckError("not_found", ["실험이 없습니다."])
        if row[0] == "draft":
            raise CheckError("not_lockable", ["아직 시작하지 않은 실험입니다."])
        if row[0] in {"done", "failed"}:
            raise CheckError("experiment_locked", ["이미 끝난 실험입니다."])
        if row[0] in {"locked", "running"}:
            advance.stop_experiment(conn, experiment_id, "user")
    return status(conn, experiment_id)


class RunApproval(BaseModel):
    quote_id: str = Field(min_length=71, max_length=71)
    budget_krw: StrictInt = Field(gt=0, le=1_000_000_000)
    confirmed: bool


# 판정기 호출 1번의 토큰과 판정기까지 가는 풀이 비율(규칙에서 떨어진 풀이는 안 감). 실험 21·23·38·41·45·54 기록으로 잡음:
# 호출 평균 입력 6,115~7,479·출력 150~179, 비율 27~100%. 위쪽은 모든 풀이가 판정기까지 가는 경우.
JUDGE_SCENARIOS = ((0.25, 6_000, 150), (1.0, 9_000, 250))


def _judge_krw(conn, judge: dict | None, model: str | None, trials: int, now: datetime) -> list[float] | None:
    """판정기 예상 비용 [아래, 위]. 판정기 설정이 없으면 0, 판정 모델 가격이 없으면 None."""
    if not judge:
        return [0.0, 0.0]
    totals = [0.0, 0.0]
    for question in judge["questions"]:
        name = judge.get("grounded_model", model) if question == "grounded" else model
        price = proposal.setting_at(conn, f"price.{name}", now)
        if not price:
            return None
        for i, (share, inputs, outputs) in enumerate(JUDGE_SCENARIOS):
            totals[i] += trials * share * judge["votes"] * (
                inputs * float(price["in_per_1k_krw"]) + outputs * float(price["out_per_1k_krw"])) / 1000
    return totals


def _grading_continue(conn, experiment_id: int, state: str, stop_reason: str | None, budget, cost) -> dict | None:
    """예산을 더해 남은 채점만 이을 수 있으면 진행 수와 최소 금액, 아니면 None. DB 트리거(0027)와 같은 조건."""
    if state != "stopped" or stop_reason != "budget" or budget is None:
        return None
    run = _stopped_grading(conn, experiment_id)
    if run is None:
        return None
    grading, judge, model, graded, total = run
    krw = _judge_krw(conn, judge, model, total - graded, datetime.now(UTC))
    if krw is None:  # 판정 모델 가격이 없으면 이어도 다시 실패함
        return None
    # 장부 합이 예산과 같아도 멈추므로 넘겨 쓴 금액보다 1원은 더 있어야 함
    return {"graded": graded, "total": total,
            "min_add_krw": max(1, math.floor(cost - budget) + 1 + math.ceil(krw[1]))}


def _stopped_grading(conn, experiment_id: int):
    """풀이가 모두 끝났고 첫 채점이 예산 때문에 실패한 채점 실행 (번호, 판정 설정, 판정 모델, 채점한 수, 채점할 수)."""
    return conn.execute(
        """SELECT g.grading_run_id, g.judge_settings, g.judge_model,
                  (SELECT count(*) FROM sa_trial_grades tg WHERE tg.grading_run_id=g.grading_run_id),
                  (SELECT count(*) FROM sa_effective_trials t WHERE t.experiment_id=g.experiment_id AND t.run_outcome<>'env_error'
                      AND (g.upto_batch_no IS NULL OR t.batch_no<=g.upto_batch_no))
           FROM sa_grading_runs g
           WHERE g.experiment_id=%s AND g.purpose='initial' AND g.finished_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM sa_trials t WHERE t.experiment_id=g.experiment_id AND t.status NOT IN ('finished','error'))
             AND (SELECT j.status FROM sa_jobs j WHERE j.kind='grade' AND j.payload->>'grading_run_id'=g.grading_run_id::text
                  ORDER BY j.job_id DESC LIMIT 1)='failed'
           ORDER BY g.grading_run_id DESC LIMIT 1""", (experiment_id,)).fetchone()


def continue_grading(conn, experiment_id: int, user: int, body: dict) -> dict:
    """승인한 금액을 기록하고 멈춘 채점 작업을 다시 넣음. 한 트랜잭션이라 금액만 남거나 작업만 도는 일이 없음."""
    with queue.transaction(conn):
        # 실험 행을 먼저 잠가 같은 요청이 동시에 와도 한 번만 더함
        conn.execute("SELECT 1 FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (experiment_id,))
        saved = conn.execute("SELECT add_krw FROM sa_budget_topups WHERE experiment_id=%s AND request_id=%s",
                             (experiment_id, body["request_id"])).fetchone()
        if saved:
            if saved[0] != body["add_krw"]:
                raise CheckError("idempotency_conflict", ["같은 요청 번호로 다른 금액을 보냈습니다."])
            return status(conn, experiment_id)
        now = status(conn, experiment_id)
        ready = now["grading_continue"]
        if ready is None:
            raise CheckError("not_resumable", ["채점 중 예산이 모자라 멈춘 실험만 이어서 채점할 수 있습니다."])
        if body["add_krw"] < ready["min_add_krw"]:
            raise CheckError("invalid_plan", [f"추가 예산은 {ready['min_add_krw']:,}원 이상이어야 합니다."])
        conn.execute(
            """INSERT INTO sa_budget_topups(experiment_id, request_id, add_krw, spent_krw, created_by)
               VALUES (%s,%s,%s,(SELECT coalesce(sum(cost_krw),0) FROM sa_cost_ledger WHERE experiment_id=%s),%s)""",
            (experiment_id, body["request_id"], body["add_krw"], experiment_id, user))
        if not advance.resume_failed_grading(conn, _stopped_grading(conn, experiment_id)[0]):
            raise CheckError("not_resumable", ["채점 작업을 다시 넣지 못했습니다. 상태를 다시 확인해 주세요."])
        return status(conn, experiment_id)


def run_quote(conn, experiment_id: int) -> dict:
    """Scenario estimate, not a binding price or an upper bound on provider costs."""
    state, plan, reps, budget = conn.execute(
        "SELECT status, plan, reps, budget_krw FROM sa_experiments WHERE experiment_id=%s",
        (experiment_id,),
    ).fetchone()
    if state != "draft":
        raise CheckError("not_lockable", ["초안 상태에서만 실행 비용을 확인할 수 있습니다."])
    check_practice_tools(conn, experiment_id)  # 비용을 승인하기 전에 먼저 알림. 시작할 때 lock 에서 다시 봄
    rows = conn.execute(
        """SELECT config_hash, config_snapshot
           FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY experiment_candidate_id""",
        (experiment_id,),
    ).fetchall()
    per_candidate = len(plan["tasks"]) * reps
    # Explicit planning scenarios across all model calls per trial. Judge cost is added below because
    # it is charged to the same budget. Tool service, retry and externally billed usage are not included.
    scenarios = [(10_000, 2_000), (30_000, 5_000)]
    totals = [0.0, 0.0]
    known = bool(rows)
    now = datetime.now(UTC)
    for _, snap in rows:
        prices = [proposal.setting_at(conn, "price." + name, now) for name in (model_names(snap) if "model" in snap else [None]) if name]
        if not prices or not all(prices):
            known = False
            continue
        # 역할별 모델이 있으면 역할마다 토큰이 얼마일지 모르므로 가장 비싼 값으로 잡음
        price = {key: max(float(p[key]) for p in prices) for key in ("in_per_1k_krw", "out_per_1k_krw")}
        for i, (inputs, outputs) in enumerate(scenarios):
            totals[i] += per_candidate * (
                inputs * float(price["in_per_1k_krw"]) + outputs * float(price["out_per_1k_krw"])
            ) / 1000
    domain = conn.execute("""SELECT p.domain_code FROM sa_experiments e JOIN sa_pack_versions p USING (pack_version_id)
                             WHERE e.experiment_id=%s""", (experiment_id,)).fetchone()[0]
    judge = _judge_krw(conn, proposal.setting_at(conn, "judge.settings", now, "domain", domain),
                       proposal.setting_at(conn, "judge.model", now, "domain", domain), per_candidate * len(rows), now)
    out = {
        "trials": per_candidate * len(rows),
        "estimated_krw": [math.ceil(a + b) for a, b in zip(totals, judge, strict=True)] if known and judge else None,
        "judge_krw": [math.ceil(value) for value in judge] if judge else None,
        "budget_krw": float(budget) if budget is not None else None,
    }
    out["quote_id"] = canonical_hash({"experiment_id": experiment_id, "plan": plan,
                                      "configs": [row[0] for row in rows], **out})
    return out


def my_comparisons(conn, user: int, limit: int, before: int | None) -> list[dict]:
    """시작한 비교를 최신순으로. 조회 기한이 지난 것도 넣되 판정은 가림 (구독하면 다시 볼 수 있음)."""
    rows = conn.execute(
        f"""SELECT x.*, x.view_expires_at IS NOT NULL AND x.view_expires_at <= now() AS expired FROM (
              SELECT e.experiment_id, a.name AS agent_name, v.version_no AS agent_version, s.name AS slot_name,
                     (SELECT jsonb_agg(jsonb_build_object('label', ec.label, 'name', c.name, 'role', ec.role)
                                       ORDER BY ec.experiment_candidate_id)
                        FROM sa_experiment_candidates ec JOIN sa_candidates c USING (candidate_id)
                       WHERE ec.experiment_id=e.experiment_id) AS candidates,
                     e.status, e.stop_reason, e.created_at,
                     CASE WHEN {eng_limits.ENDED} THEN {eng_limits.ENDED_AT} END AS finished_at,
                     CASE WHEN %(limited)s AND {eng_limits.PLAN}='free' AND {eng_limits.ENDED}
                          THEN {eng_limits.VIEW_UNTIL} END AS view_expires_at
                FROM sa_experiments e JOIN sa_users u ON u.user_id=e.created_by
                JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_agents a USING (agent_id)
                LEFT JOIN sa_slots s ON s.slot_id=e.slot_id
                {eng_limits.FIRST_FINAL}
               WHERE e.created_by=%(user)s AND e.kind='compare' AND e.status<>'draft'
                 AND (%(before)s::bigint IS NULL OR e.experiment_id < %(before)s)
               ORDER BY e.experiment_id DESC LIMIT %(limit)s) x ORDER BY x.experiment_id DESC""",
        {"user": user, "limit": limit, "before": before, "limited": bool(session.public_url())})
    keys = [column.name for column in rows.description]
    out = [dict(zip(keys, row, strict=True)) for row in rows]
    # 실험마다 읽으면 Neon 왕복(약 0.07초)이 쌓여 15개에 3.5초가 걸렸음 (12/29)
    finals = advance.final_analysis_ids(conn, [i["experiment_id"] for i in out if i["finished_at"] and not i["expired"]])
    verdicts = {(exp, label): verdict for exp, label, verdict in conn.execute(
        """SELECT ec.experiment_id, ec.label, c.verdict FROM sa_comparisons c
             JOIN sa_experiment_candidates ec ON ec.experiment_candidate_id=c.exp_candidate_id
            WHERE c.analysis_id=ANY(%s) AND c.verdict IS NOT NULL""", (list(finals.values()),))}
    for item in out:
        item["candidates"] = [c | {"verdict": verdicts.get((item["experiment_id"], c["label"]))} for c in item["candidates"] or []]
    return out


@router.get("")
def list_route(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 20,
               before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None):
    with request.app.state.connect() as conn:
        rows = my_comparisons(conn, _user(), limit + 1, before)
    return {"experiments": rows[:limit], "next_before": rows[limit - 1]["experiment_id"] if len(rows) > limit else None}


@router.get("/{experiment_id}/run-quote")
def run_quote_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        _check_owner(conn, experiment_id)
        return run_quote(conn, experiment_id)


@router.post("/{experiment_id}/run-approved")
def run_approved_route(request: Request, experiment_id: ExperimentId, body: RunApproval):
    with request.app.state.connect() as conn:
        user = _check_owner(conn, experiment_id)
        with queue.transaction(conn):
            state, plan = conn.execute(
                "SELECT status, plan FROM sa_experiments WHERE experiment_id=%s FOR UPDATE",
                (experiment_id,),
            ).fetchone()
            if not body.confirmed:
                raise CheckError("invalid_spec", ["비용과 실행 조건을 확인하고 승인해 주세요."])
            eng_limits.check_result_access(conn, user, experiment_id)
            eng_limits.check_run(conn, user, experiment_id)
            if state in {"locked", "running"}:
                return lock_and_enqueue(conn, experiment_id)
            quote = run_quote(conn, experiment_id)
            if body.quote_id != quote["quote_id"]:
                raise CheckError("invalid_plan", ["실행 조건이 변경됐습니다. 비용을 다시 확인해 주세요."])
            if quote["estimated_krw"] and body.budget_krw < quote["estimated_krw"][1]:
                raise CheckError("invalid_plan", ["예산을 예상 비용 범위의 상단 이상으로 설정해 주세요."])
            if conn.execute(
                """SELECT a.archived_at IS NOT NULL FROM sa_experiments e
                   JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_agents a USING (agent_id)
                   WHERE e.experiment_id=%s FOR SHARE OF a""", (experiment_id,),
            ).fetchone()[0]:
                raise CheckError("invalid_spec", [ARCHIVED])
            # Preserve the original proposal and accurately record the budget edit.
            if meta := plan.get("proposal"):
                fields = [key for key in meta["edited_fields"] if key != "budget_krw"]
                if meta["request"].get("budget_krw") != body.budget_krw:
                    fields.append("budget_krw")
                meta.update(edited_fields=fields, edited=bool(fields))
            conn.execute("UPDATE sa_experiments SET budget_krw=%s, plan=%s WHERE experiment_id=%s",
                         (body.budget_krw, Jsonb(plan), experiment_id))
            return lock_and_enqueue(conn, experiment_id)


@router.post("/{experiment_id}/run")
def run_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        user = _check_owner(conn, experiment_id)
        with queue.transaction(conn):
            eng_limits.check_result_access(conn, user, experiment_id)
            eng_limits.check_run(conn, user, experiment_id)
            # FOR SHARE: 확인과 시작 사이에 보관되지 않게. 이미 시작한 실험은 그대로 둠
            if conn.execute(
                """SELECT a.archived_at IS NOT NULL AND e.status='draft' FROM sa_experiments e
                    JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_agents a USING (agent_id)
                    WHERE e.experiment_id=%s FOR SHARE OF a""", (experiment_id,)).fetchone()[0]:
                raise CheckError("invalid_spec", [ARCHIVED])
            return lock_and_enqueue(conn, experiment_id)


@router.post("/{experiment_id}/stop")
async def stop_route(request: Request, experiment_id: ExperimentId):
    raw = await request.body()
    if raw.strip():
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            raise CheckError("invalid_spec", ["본문이 JSON 이 아닙니다."]) from None
        if contracts.errors("api", body, part="stop_request"):
            raise CheckError("invalid_spec", ["멈춤 요청에는 본문을 넣지 않습니다."])

    def work():
        with request.app.state.connect() as conn:
            eng_limits.check_result_access(conn, _user(), experiment_id)
            return stop(conn, experiment_id)

    return await run_in_threadpool(work)


def resume(conn, experiment_id: int, job_id: int) -> dict:
    try:
        out = advance.resume_job(conn, experiment_id, job_id)
    except advance.UnmappedFailureError:
        raise CheckError("not_resumable", ["원인을 알 수 없는 실패라 사람이 먼저 확인해야 합니다."]) from None
    except advance.BudgetExhausted:
        raise CheckError("not_resumable", ["예산을 다 써서 다시 넣을 수 없습니다."]) from None
    except ValueError as exc:
        raise CheckError("not_resumable", [str(exc)]) from None
    return contracts.validate("api", out, part="resume_job_response")


def abandon(conn, experiment_id: int) -> dict:
    try:
        advance.abandon_failed_experiment(conn, experiment_id)
    except ValueError as exc:
        raise CheckError("not_resumable", [str(exc)]) from None
    return status(conn, experiment_id)


@router.post("/{experiment_id}/jobs/{job_id}/resume")
def resume_route(request: Request, experiment_id: ExperimentId, job_id: JobId):
    with request.app.state.connect() as conn:
        user = _check_owner(conn, experiment_id)
        # The engine owns the resume transaction and requires an idle connection.
        eng_limits.check_external_execution(conn, user, experiment_id)
        return resume(conn, experiment_id, job_id)


@router.post("/{experiment_id}/grading/continue")
async def continue_grading_route(request: Request, experiment_id: ExperimentId):
    try:
        body = json.loads(await request.body())
    except (ValueError, RecursionError):
        raise CheckError("invalid_spec", ["본문이 JSON 이 아닙니다."]) from None
    if contracts.errors("api", body, part="continue_grading_request"):
        raise CheckError("invalid_spec", ["추가 예산과 동의를 확인해 주세요."])

    def work():
        with request.app.state.connect() as conn:
            user = _check_owner(conn, experiment_id)
            eng_limits.check_result_access(conn, user, experiment_id)
            return continue_grading(conn, experiment_id, user, body)

    return await run_in_threadpool(work)


@router.post("/{experiment_id}/abandon")
def abandon_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        return abandon(conn, experiment_id)


@router.get("/{experiment_id}/status")
def status_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        body = status(conn, experiment_id) | {"progress": progress(conn, experiment_id)}
        return contracts.validate("api", body, part="status_response")


@router.get("/{experiment_id}/runner")
def runner_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        row = conn.execute(
            """WITH jobs AS (
                 SELECT j.status, j.lease_until, j.updated_at FROM sa_jobs j JOIN sa_trials t ON t.trial_id::text = j.payload->>'trial_id'
                 WHERE t.experiment_id = %(id)s AND j.kind IN ('runner_trial', 'gateway_trial'))
               SELECT v.agent_id, v.connection_type, a.runner_token_hash IS NOT NULL AND a.runner_token_revoked_at IS NULL,
                      e.status IN ('locked', 'running') AND EXISTS (SELECT 1 FROM jobs WHERE status = 'queued')
                      AND NOT EXISTS (SELECT 1 FROM jobs WHERE lease_until > now()
                                      OR (status <> 'queued' AND updated_at > now() - interval '1 minute')),
                      ARRAY(SELECT DISTINCT c.config_snapshot #>> '{model,provider}' FROM sa_experiment_candidates c
                            WHERE c.experiment_id = e.experiment_id AND c.config_snapshot #>> '{model,provider}' IS NOT NULL ORDER BY 1),
                      ARRAY(SELECT DISTINCT s->>'name' FROM sa_experiment_candidates c, jsonb_array_elements(c.config_snapshot->'mcp_servers') s
                            WHERE c.experiment_id = e.experiment_id ORDER BY 1)
               FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_agents a USING (agent_id)
               WHERE e.experiment_id = %(id)s""", {"id": experiment_id}).fetchone()
    if row[1] not in ("runner", "cli"):
        return {"connection": None}
    return {"connection": row[1], "agent_id": row[0], "linked": row[2], "waiting": row[3], "providers": row[4], "servers": row[5]}


@router.get("/{experiment_id}/attempt-costs")
def attempt_costs_route(request: Request, experiment_id: ExperimentId):
    """후보별 풀이 1회 평균 비용. 결과 화면이 사용자가 넣은 월 호출 수를 곱해 씀.

    조건은 reports._monthly_costs 와 같음: 환경 오류를 뺀 최종 시행, 비용 기록이 하나라도 빠지면 null.
    """
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        if status(conn, experiment_id)["latest_analysis_id"] is None:   # 끝나기 전에 결과가 보이지 않게
            raise CheckError("not_found", ["분석이 아직 없습니다."])
        rows = conn.execute(
            """SELECT c.label, c.role, count(t.trial_id), count(t.cost_krw), avg(t.cost_krw)::float8
               FROM sa_experiment_candidates c LEFT JOIN sa_effective_trials t
                 ON t.experiment_candidate_id = c.experiment_candidate_id
                AND t.run_outcome IN ('completed', 'agent_error', 'timeout')
               WHERE c.experiment_id = %s GROUP BY c.experiment_candidate_id ORDER BY c.experiment_candidate_id""",
            (experiment_id,)).fetchall()
    return {"experiment_id": experiment_id, "candidates": [
        {"label": label, "role": role, "trials": total, "trials_with_cost": measured,
         "avg_cost_krw": average if total == measured else None} for label, role, total, measured, average in rows]}


@router.get("/{experiment_id}/results")
def results_route(request: Request, experiment_id: ExperimentId, final: bool = False):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        return results(conn, experiment_id, final)
