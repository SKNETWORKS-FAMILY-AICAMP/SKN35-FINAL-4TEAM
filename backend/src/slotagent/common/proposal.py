"""plan-proposal — 제안 만들기와, 저장할 때 다시 만들어 비교하기 (담당 ①, 3차 5).

부르는 곳: api/eng_plan_proposal.py (화면·chatbot 에 제안) · intake.service.create_experiment_draft (④ 저장).
④는 "고쳤는지"를 적지 않는다. create 요청의 proposal = {request, as_of} 로 서버가 제안을 다시 만들어
저장할 값과 비교하고, plan.proposal = {request, as_of, hash, edited, edited_fields} 를 채운다.

같은 (request, as_of) 면 같은 제안이 나와야 함:
- settings 는 valid_from <= as_of 인 행만 (setting_at)
- task_exposures 는 seen_at <= as_of 인 행만, 파일럿 문항 선택 seed 는 canonical_hash(request) 에서
- as_of 는 지금부터 MAX_AGE 안이어야 함 (아주 옛 기본값으로 "제안 그대로"를 만들지 못하게) → 넘으면 proposal_stale

  sample_size 연결
- 순서 인자 4개(margin, alpha, power, p_base)는 그대로. 키워드 인자로 쓸 수 있는 유형 수·유형당 문항 수·반복 수·
  비교 수·검정 종류를 넘김. 예비 실험 실측값(엇갈림 비율·상관)은 전역 settings 에서 읽지 않음 — 한 실험에서 잰 값이
  다른 사용자·자리·후보의 설계에 쓰이게 됨. 같은 자리·후보·평가팩의 diagnostics.design_inputs 를 이어 주는 일은 아직 없음
- 필요한 유형 수가 쓸 수 있는 유형 수보다 많으면 거절(invalid_plan)하지 않고 있는 만큼 쓰고 warnings 에 이유·최소 차이를 적음
- 쓸 수 있는 유형이 0개면 이전처럼 invalid_plan
"""
from __future__ import annotations

import inspect
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from .checks import CheckError
from .hashing import canonical_hash

MAX_AGE = timedelta(hours=24)
CLOCK_SKEW = timedelta(minutes=5)
PILOT_TEMPLATE_LIMIT = 15
ALL_TEMPLATES = 10**6   # select_tasks(allow_shortfall=True) 에 넘겨 '쓸 수 있는 유형 전부'를 받음
EXPERIMENT_FIELDS = ("reps", "budget_krw", "candidates")
DEFAULT_SECONDARY_METRICS = ["cost_per_success_krw", "latency_p50_sec"]

def proposal_hash(prereg: Mapping[str, Any], plan: Mapping[str, Any]) -> str:
    """제안 {prereg, plan} 의 해시. plan 의 proposal 칸은 빼고 계산."""
    return canonical_hash({"prereg": prereg, "plan": {k: v for k, v in plan.items() if k != "proposal"}})


def setting_at(conn, key: str, as_of: datetime, scope: str = "global", scope_ref: str = ""):
    """settings 는 추가만 → as_of 시점에 살아 있던 값 (같은 키의 valid_from <= as_of 중 가장 최근)."""
    r = conn.execute("""SELECT value FROM sa_settings WHERE scope=%s AND scope_ref=%s AND key=%s AND valid_from <= %s
                        ORDER BY valid_from DESC, setting_id DESC LIMIT 1""", (scope, scope_ref, key, as_of)).fetchone()
    return None if r is None else r[0]


def propose(conn, req: Mapping[str, Any], *, as_of: datetime | None = None, sample_size=None) -> dict:
    """api.plan_proposal_request → api.plan_proposal_response (as_of 포함, plan 에 proposal 칸 없음).
    ③ sample_size 가 구현 전이면 요청 split의 파일럿 계획을 만들고 warnings 에 표시함."""
    from slotagent.engine import eng_cli
    from slotagent.packs.select import select_tasks
    from slotagent.stats import analyze

    as_of = as_of or datetime.now(UTC)
    _check_request(conn, req)

    def setting(key):
        value = setting_at(conn, key, as_of)
        if value is None:
            raise CheckError("invalid_plan", [f"기본값 settings '{key}' 가 없습니다 (as_of {as_of.isoformat()})"])
        return value

    margin, alpha = setting("ni_margin_pp"), setting("alpha")
    prereg = {
        "schema_version": 1, "primary_metric": "success_rate", "test": "ni_then_sup",
        "secondary_metrics": list(DEFAULT_SECONDARY_METRICS),
        "margin_pp": margin, "alpha": alpha, "regression_limit": setting("regression_limit"),
        "outcome_rules": {"agent_error": "fail", "timeout": "fail", "env_error": "retry_then_exclude",
                          "grader_error": "exclude", "undecidable": "exclude", "out_of_scope": setting("out_of_scope_rule"),
                          "env_error_reasons": setting("env_error_reasons")},
        "max_env_retries": setting("max_env_retries"),
    }
    power, p_base = setting("power"), setting("p_base")
    compare = len(req["candidate_ids"]) > 1
    cli = eng_cli.plan_tasks(conn, req["agent_version_id"], req["pack_version_id"], compare=compare)
    reps = req.get("reps") or (1 if cli else setting("reps"))
    split = req.get("split", "held")
    warnings: list[str] = []

    def respond(tasks: list[dict], n_templates: int) -> dict:
        response = {"prereg": prereg, "plan": {"schema_version": 1, "tasks": tasks}, "reps": reps,
                    "n_templates": n_templates, "n_tasks": len(tasks), "trials": len(req["candidate_ids"]) * len(tasks) * reps,
                    "as_of": as_of.isoformat()}
        if warnings:
            response["warnings"] = warnings
        return response

    if cli:
        types, = conn.execute("SELECT count(DISTINCT template_id) FROM sa_tasks WHERE task_id=ANY(%s)", ([t["task_id"] for t in cli],)).fetchone()
        warnings.append(f"내 PC 에서 실행하는 에이전트는 연습 문항만 풉니다. 문항 유형 {types}개에서 "
                        + (f"{len(cli)}문항을 모두 골랐습니다. 차이만 보여 주고 채택은 판정하지 않습니다." if compare else "하나씩 골랐습니다. 성적이 아니라 참고 결과입니다."))
        return respond(cli, types)

    def pick(n: int, **options) -> list[dict]:
        try:
            return select_tasks(conn, req["pack_version_id"], n, as_of=as_of, **options)
        except ValueError as exc:
            raise CheckError("invalid_plan", [f"문항을 고를 수 없습니다: {exc}"]) from None

    # sample_size 에 넘길 '쓸 수 있는 문항 유형' — select_tasks 와 같은 규칙(같은 split, as_of 시점에 노출 안 된 유형)
    try:
        pool = select_tasks(conn, req["pack_version_id"], ALL_TEMPLATES, split=split, as_of=as_of, allow_shortfall=True)
    except ValueError:
        pool = []   # 0개면 아래 선택 단계에서 invalid_plan
    available = _count_templates(conn, pool) if pool else 0
    options = {
        "test": prereg["test"],
        "tasks_per_template": len(pool) / available if available else None,
        "reps": reps,
        "n_comparisons": max(1, len(req["candidate_ids"]) - 1),   # 기준 대비 비교 수 (비교마다 α / 비교 수)
        "available_templates": available or None,
    }
    try:
        size = _call_sample_size(sample_size or analyze.sample_size, margin, alpha, power, p_base,
                                 {k: v for k, v in options.items() if v is not None})
    except NotImplementedError:
        pilot = True
    else:
        pilot = False
    if pilot:
        tasks = pick(PILOT_TEMPLATE_LIMIT, split=split, seed=canonical_hash(req), allow_shortfall=True)
        n_templates = _count_templates(conn, tasks)
        scope = "개발용 dev" if split == "dev" else "미열람 held"
        warnings.append(f"검정력 계산을 적용하지 않은 파일럿 계획입니다. {scope} 문항 유형을 최대 15개 사용합니다.")
    else:
        need = size.get("n_templates") if isinstance(size, Mapping) else None
        if isinstance(need, bool) or not isinstance(need, int) or need < 1:
            raise ValueError(f"sample_size 결과의 n_templates 가 1 이상 정수가 아닙니다: {need!r}")
        if not available:
            raise CheckError("invalid_plan", [f"문항을 고를 수 없습니다: 쓸 수 있는 {split} 문항 유형이 없습니다 (노출된 유형 제외)"])
        n_templates = min(need, available)
        tasks = pool if n_templates == available else pick(n_templates, split=split)
        if need > available:
            low, high = size.get("mde_range_pp") or [size.get("mde_pp")] * 2
            chance = size.get("power_if_equal")
            warnings.append(
                f"필요한 문항 유형은 {need}개지만 쓸 수 있는 유형이 {available}개라 {available}개만 사용합니다. "
                + (f"이 설계로 구별할 수 있는 최소 차이는 약 {_span(low, high)}%p 입니다. " if high is not None else "")
                + (f"두 후보의 실제 성공률이 같을 때 마진 {margin}%p 비열등성을 입증할 확률은 약 "
                   f"{_span(*(round(p * 100) for p in chance))}% 입니다. " if chance else "")
                + ("실측한 상관이 없어 가정에 따른 범위로 보여 줍니다(신뢰구간 아님). " if low != high else "")
                + "근거가 부족하면 판단 보류가 됩니다."
            )

    return respond(tasks, n_templates)


def tasks_for_templates(conn, pack_version_id: int, codes: list[str], split: str = "dev") -> list[dict]:
    """정한 문항 유형의 문항 전부로 plan.tasks 를 만듦 (파일럿처럼 유형을 사람이 고를 때, 묶음 1개).
    plan-proposal 은 유형을 거르지 못하므로 제안의 plan.tasks 를 이것으로 바꿔 저장 → plan.proposal.edited 에 남음.
    없는 코드·다른 split·문항 없는 유형이 하나라도 있으면 invalid_plan."""
    if len(set(codes)) != len(codes):
        raise CheckError("invalid_plan", ["문항 유형 코드가 겹칩니다."])
    rows = conn.execute(
        """SELECT t.code, k.task_id FROM sa_templates t JOIN sa_tasks k USING (template_id)
           WHERE t.pack_version_id=%s AND t.split=%s AND t.code = ANY(%s) ORDER BY k.task_id""",
        (pack_version_id, split, list(codes)),
    ).fetchall()
    missing = sorted(set(codes) - {code for code, _ in rows})
    if missing:
        raise CheckError("invalid_plan", [f"{split} 에 없는 문항 유형: {', '.join(missing)}"])
    order = {code: i for i, code in enumerate(codes)}
    return [{"task_id": task_id, "batch_no": 1} for code, task_id in sorted(rows, key=lambda r: (order[r[0]], r[1]))]


def _span(low, high) -> str:
    return f"{high}" if low == high else f"{low}~{high}"


def _count_templates(conn, tasks: list[dict]) -> int:
    return conn.execute(
        "SELECT count(DISTINCT template_id) FROM sa_tasks WHERE task_id = ANY(%s)",
        ([task["task_id"] for task in tasks],),
    ).fetchone()[0]


def _call_sample_size(fn, margin, alpha, power, p_base, options: Mapping[str, Any]):
    """순서 인자 4개는 늘 넘기고, 키워드 인자는 fn 이 받는 것만 넘김.
    (인자 4개만 받는 예전 형태·테스트용 가짜 함수도 그대로 동작하게)"""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return fn(margin, alpha, power, p_base)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params):
        return fn(margin, alpha, power, p_base, **options)
    names = {p.name for p in params if p.kind in (inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)}
    return fn(margin, alpha, power, p_base, **{k: v for k, v in options.items() if k in names})


def _check_request(conn, req: Mapping[str, Any]) -> None:
    """평가팩은 잠긴 것만, 자리는 그 에이전트 버전의 것, 후보는 그 자리의 것만."""
    pack = conn.execute("SELECT status FROM sa_pack_versions WHERE pack_version_id=%s", (req["pack_version_id"],)).fetchone()
    if pack is None:
        raise CheckError("not_found", ["평가팩 버전이 없습니다."])
    if pack[0] != "locked":
        raise CheckError("invalid_plan", ["잠긴 평가팩만 실험에 쓸 수 있습니다."])
    slot = conn.execute("SELECT agent_version_id FROM sa_slots WHERE slot_id=%s", (req["slot_id"],)).fetchone()
    if slot is None or slot[0] != req["agent_version_id"]:
        raise CheckError("not_found", ["이 에이전트 버전의 자리가 아닙니다."])
    found = conn.execute("SELECT count(*) FROM sa_candidates WHERE slot_id=%s AND candidate_id = ANY(%s)",
                         (req["slot_id"], list(req["candidate_ids"]))).fetchone()[0]
    if found != len(req["candidate_ids"]):
        raise CheckError("wrong_slot", ["이 자리의 후보가 아닌 것이 있습니다."])


def check_as_of(as_of: datetime, now: datetime) -> None:
    if as_of > now + CLOCK_SKEW or now - as_of > MAX_AGE:
        raise CheckError("proposal_stale", [f"제안 시각({as_of.isoformat()})이 너무 오래됐거나 미래입니다. plan-proposal 을 다시 받으세요"])


def _top_level_diff(prefix: str, a: Mapping[str, Any], b: Mapping[str, Any]) -> list[str]:
    keys = (set(a) | set(b)) - {"proposal"}
    return [f"{prefix}.{k}" for k in sorted(keys) if canonical_hash(a.get(k)) != canonical_hash(b.get(k))]


def edited_fields(proposed: Mapping[str, Any], saved: Mapping[str, Any]) -> list[str]:
    """proposed = plan-proposal 응답 + 요청의 실험 칸, saved = 저장할 값. 둘 다 {prereg, plan, reps, budget_krw, candidates}.
    prereg·plan 은 맨 위 칸 단위로, 실험 칸은 이름 그대로 (plan.schema proposal.edited_fields 패턴과 같음)."""
    out = _top_level_diff("prereg", proposed["prereg"], saved["prereg"]) + _top_level_diff("plan", proposed["plan"], saved["plan"])
    for k in EXPERIMENT_FIELDS:
        a, b = proposed.get(k), saved.get(k)
        if k == "candidates":
            a, b = sorted(a or []), sorted(b or [])
        if canonical_hash(a) != canonical_hash(b):
            out.append(k)
    return out


def record(request: Mapping[str, Any], as_of: str, proposed: Mapping[str, Any], saved: Mapping[str, Any]) -> dict:
    """plan.proposal 칸 (서버가 씀). proposed 에는 다시 만든 제안, saved 에는 ④가 저장하려는 값."""
    fields = edited_fields(proposed, saved)
    return {"request": dict(request), "as_of": as_of, "hash": proposal_hash(proposed["prereg"], proposed["plan"]),
            "edited": bool(fields), "edited_fields": fields}


def proposed_values(request: Mapping[str, Any], response: Mapping[str, Any]) -> dict:
    """plan-proposal 응답 + 요청 → 비교용 {prereg, plan, reps, budget_krw, candidates}."""
    return {"prereg": response["prereg"], "plan": response["plan"], "reps": response["reps"],
            "budget_krw": request.get("budget_krw"), "candidates": list(request["candidate_ids"])}


def verify(conn, req_proposal: Mapping[str, Any], saved: Mapping[str, Any], *, now: datetime | None = None) -> dict:
    """④ 저장 함수가 부름. req_proposal = create 요청의 proposal {request, as_of}. 돌려주는 값: plan.proposal 칸."""
    as_of = datetime.fromisoformat(req_proposal["as_of"])
    check_as_of(as_of, now or datetime.now(UTC))
    response = propose(conn, req_proposal["request"], as_of=as_of)
    return record(req_proposal["request"], req_proposal["as_of"], proposed_values(req_proposal["request"], response), saved)
