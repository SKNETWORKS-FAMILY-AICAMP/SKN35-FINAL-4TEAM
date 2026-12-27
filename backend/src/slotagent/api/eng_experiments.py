"""① 실험 실행·중지·상태. 라우터와 DB 조회만 하고, 상태 바꾸기는 engine.lock·advance 로만 합니다.

POST /api/experiments/{id}/run    잠금 + 풀이 작업 넣기. 같은 요청을 반복해도 한 번만
POST /api/experiments/{id}/stop   사용자 멈춤. 이미 멈춘 실험이면 지금 상태만 돌려줌
GET  /api/experiments/{id}/status
GET  /api/experiments/{id}/results  가장 최근 분석, ?final=true 면 최종 분석(요약·상세 통합 리포트 있는 것, 오케스트레이터용)
POST /api/experiments/{id}/jobs/{job_id}/resume  끝내 실패한 작업 다시 넣기 (12/18)
POST /api/experiments/{id}/abandon  실패한 작업이 있는 실험을 failed 로 끝내기 (12/18)

모든 길이 실험을 만든 사람만. 남의 실험과 없는 실험은 같은 404 입니다. 요금제 제한은 eng_limits.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Request
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictInt

from slotagent.api import eng_limits
from slotagent.api.eng_intake import ARCHIVED, _user
from slotagent.common import contracts, proposal, queue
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
            """SELECT e.status, e.stop_reason, e.budget_krw,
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
        },
        part="status_response",
    )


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
    # Explicit planning scenarios across all model calls per trial. Tool service,
    # judge/retry and externally billed usage are not included.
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
    out = {
        "trials": per_candidate * len(rows),
        "estimated_krw": [math.ceil(value) for value in totals] if known else None,
        "budget_krw": float(budget) if budget is not None else None,
    }
    out["quote_id"] = canonical_hash({"experiment_id": experiment_id, "plan": plan,
                                      "configs": [row[0] for row in rows], **out})
    return out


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
        raise CheckError("not_resumable", ["예산을 다 써서 다시 넣을 수 없습니다. 예산을 늘린 뒤 다시 하세요."]) from None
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


@router.post("/{experiment_id}/abandon")
def abandon_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        return abandon(conn, experiment_id)


@router.get("/{experiment_id}/status")
def status_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        return status(conn, experiment_id)


@router.get("/{experiment_id}/results")
def results_route(request: Request, experiment_id: ExperimentId, final: bool = False):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _user(), experiment_id)
        return results(conn, experiment_id, final)
