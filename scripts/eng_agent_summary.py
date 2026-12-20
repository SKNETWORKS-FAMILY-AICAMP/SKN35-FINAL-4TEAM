"""① 외부 에이전트 결과 요약. 모델 호출 없음. 순위와 통계 판정은 하지 않습니다(③ 몫).

  python scripts/eng_agent_summary.py 결과1.jsonl [결과2.jsonl ...] [--judged 판정.jsonl] [--leak-check 검사.json] [--json]
  python scripts/eng_agent_summary.py --experiment 실험번호 [--grading-run 채점번호] [--json]   # 워커로 돌린 DB 결과, 읽기만

성공률에 넣는 시행(② 12/19 합의): 격리 컨테이너 + 모델 중계 + 이미지에 팩 흔적 없음. 나머지는 이유와 함께 건수만 보여 줍니다.
보류와 판정기 대기는 실패가 아니므로 성공률을 범위(모두 실패일 때 ~ 모두 통과일 때)로 적습니다.
고객 주소 서버는 자료가 고정되지 않아 성공률 없이 확정 실패와 보류 건수만 냅니다.
채점 방법(12/20 ①② 합의): 규칙으로 다 확인되는 문항은 규칙만으로, 글 내용까지 봐야 하는 문항은 판정기가 정합니다.
전체 성공률 옆에 두 묶음의 성공률을 같이 적습니다. 예전 방법(통과한 시행을 모두 판정기가 봄)의 결과는 따로 표시합니다.
--judged 는 eng_agent_judge.py 결과입니다. 없으면 판정기가 정하는 문항은 대기로 남습니다.
--leak-check 는 이미지 검사를 넣기 전(12/19)에 돌린 시행용입니다. slotagent.engine.eng_image_check 결과의 이미지와 설정 파일 이름이 같을 때만 씁니다.
--experiment 는 풀이가 다 끝난 실험만 봅니다(중간 성적을 미리 보지 않게). held 문항이 섞일 수 있어 문항 코드 대신 풀이 번호만 냅니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from psycopg.rows import dict_row  # noqa: E402

from slotagent.common.checks import condition_gate, requires_truth_judge  # noqa: E402
from slotagent.common.db import connect  # noqa: E402
from slotagent.common.hashing import canonical_hash  # noqa: E402

PASS, FAIL, JUDGE, HELD, ENV = "통과", "실패", "판정기 대기", "보류", "환경 오류"
UNDECIDED = "판정 불가"   # 판정기가 근거가 모자란다고 답함
UNGRADED = "채점 안 됨"   # DB 결과만: 채점기 오류이거나 이 채점에 없는 풀이
NOT_RUN = "끝까지 실행 안 됨"   # DB 결과만: 멈춘 실험에서 취소된 풀이
HELD_REASONS = {"rule_undecidable", "data_not_frozen"}
METHOD = "rules_first_1220"   # 판정 파일에 남는 채점 방법. 없으면 예전 방법
RULES_FIRST_GRADER = (0, 6, 0)   # DB 채점은 채점기 버전으로 가름 (engine/advance.py)
BY_RULES, BY_JUDGE = "규칙", "판정기"


def decided_by(conditions: list[dict] | None) -> str | None:
    """문항의 성공을 무엇이 정하나. 문항 조건으로만 나누고 풀이 결과는 안 봅니다."""
    return None if not conditions else BY_JUDGE if requires_truth_judge(conditions) else BY_RULES


def pack_groups(pack_sha256: str) -> dict[str, str | None]:
    """시행에 쓴 평가팩의 문항별 묶음. 저장소에 없는 팩이면 비어 있습니다."""
    for path in (ROOT / "packs/it_ops").glob("*/pack.json"):
        if hashlib.sha256(raw := path.read_bytes()).hexdigest() == pack_sha256:
            return {t["code"]: decided_by(t["conditions"]) for t in json.loads(raw)["tasks"]}
    return {}


def outcome(row: dict) -> str:
    if row["run_outcome"] == "env_error":   # 답이 없어 submission_missing 으로도 적히므로 먼저 봄
        return ENV
    reason = row["failure_reason"]
    if reason is None:
        if row["rule_success"] is not True:
            raise ValueError("실패 이유 없이 실패한 시행이 있습니다.")
        return PASS
    return HELD if reason in HELD_REASONS else JUDGE if reason == "truth_judge_required" else FAIL


def read_rows(paths: list[Path], *, whole: bool = False) -> list[dict]:
    """JSONL 의 줄들. whole 이면 파일 하나가 JSON 하나."""
    texts = [p.read_text(encoding="utf-8") for p in paths]
    return [json.loads(t) for t in texts] if whole else [json.loads(x) for t in texts for x in t.splitlines() if x.strip()]


def judged_outcome(row: dict, judged: dict[str, dict] | None, rules_first: bool = True) -> str:
    """판정까지 붙인 결과. 규칙만으로 통과한 시행은 예전 방법일 때만 판정을 봅니다. 판정을 주었으면 판정할 시행이 모두 있어야 합니다(일부만 판정한 성공률을 막음)."""
    found = outcome(row)
    if judged is None or found not in ((JUDGE,) if rules_first else (PASS, JUDGE)):
        return found
    line = judged.get(row["trial_id"])
    if line is None or line["trace_hash"] != canonical_hash(row["trace"]):
        raise ValueError("판정이 없거나 다른 기록으로 낸 판정인 시행이 있습니다. eng_agent_judge.py 를 끝까지 실행하세요.")
    verdict = line["verdict"]
    return UNDECIDED if verdict["judge_status"] != "ok" else PASS if verdict["result_class"] == "correct" else FAIL


def excluded(row: dict, checks: list[dict]) -> str | None:
    """성공률에 못 넣는 이유. 넣어도 되면 None."""
    if row["practice_environment"] == "customer_http":
        return "고객 주소 서버"
    isolation = row.get("isolation", {})
    if isolation.get("kind") != "container":
        return "격리 안 함"
    if row["observation_scope"] != "gateway_tools_and_relay_models":
        return "모델 중계 안 씀"
    leak = isolation.get("leak_check") or next(
        (c for c in checks if set(isolation.get("files", [])) <= set(c.get("agent_files", []))
         and c["image_id"] == isolation["image_id"]), None)
    if leak is None:
        return "이미지 검사 기록 없음"
    if leak["image_id"] != isolation["image_id"]:
        return "검사한 이미지와 다름"
    return None if leak["clean"] is True else "이미지에 팩 흔적이 있거나 다 못 봄"


def _cut_short(row: dict, rejected: list[dict]) -> bool:
    """단계 한도로 도구 호출이 거절된 뒤에도 답을 낸 시행. 우리 엔진이라면 그 호출을 실행했을 수 있습니다(설계 문서 12/20 제한)."""
    return row["run_outcome"] == "completed" and any(c["reason"] == "agent_max_steps" for c in rejected)


def _one(rows: list[dict], name: str, value) -> object:
    found = {value(row) for row in rows}
    if len(found) != 1:
        raise ValueError(f"{name} 이(가) 다른 시행이 섞여 있어 같이 요약하지 않습니다.")
    return found.pop()


def _rate(counts: Counter) -> dict | None:
    total = sum(counts[k] for k in (PASS, FAIL, JUDGE, UNDECIDED, HELD, UNGRADED))
    return {"trials": total, "low": counts[PASS] / total, "high": (total - counts[FAIL]) / total} if total else None


def summarize(rows: list[dict], checks: list[dict] = (), judged: list[dict] | None = None) -> dict:
    if not rows:
        raise ValueError("요약할 시행이 없습니다.")
    for row in rows:
        if row.get("grading_mode") != "dev_rules_only":
            raise ValueError("관문의 규칙 채점 결과만 요약합니다.")
    keys = Counter((r["candidate"], r["task_code"], r["rep"]) for r in rows)
    if repeated := [k for k, n in keys.items() if n > 1]:
        raise ValueError(f"같은 후보·문항·반복이 두 번 이상 있습니다({len(repeated)}건). 어느 것을 쓸지 정한 파일만 주세요.")
    premise = {"pack_sha256": _one(rows, "평가팩", lambda r: r["pack_sha256"]),
               "practice_environment": _one(rows, "자료 서버", lambda r: r["practice_environment"]),
               "strict_tools": _one(rows, "--strict-tools 설정", lambda r: r.get("strict_tools", False))}
    rules_first = not judged or judged[0]["judge"].get("method") == METHOD
    if judged is not None:
        if len({json.dumps(line["judge"], sort_keys=True) for line in judged}) > 1:
            raise ValueError("채점 방법이나 판정기 설정이 다른 판정이 섞여 있습니다.")
        judged = {line["trial_id"]: line for line in judged}
    premise |= {"judged": judged is not None, "rules_first": rules_first}
    groups = pack_groups(premise["pack_sha256"])
    trials = []
    for r in rows:
        why = excluded(r, checks)
        first = outcome(r)
        final = first if why else judged_outcome(r, judged, rules_first)
        trials.append({
            "candidate": r["candidate"], "task_code": r["task_code"], "rep": r["rep"], "excluded": why, "outcome": final,
            "decided_by": groups.get(r["task_code"]),
            "fail_reason": r["failure_reason"] if first == FAIL else "judge_failed",
            # 판정기도 틀립니다(12/19 DEPLOY_RECOVERY-X001). 규칙은 다 맞았는데 떨어진 시행은 사람이 기록을 봐야 합니다.
            "overturned": f"{r['task_code']}#{r['rep']}" if first in (PASS, JUDGE) and final == FAIL else None,
            "models": [c["model"] for c in r.get("model_calls", []) if c.get("model")],
            "memo_calls": r.get("memo_tools", {}).get("calls", 0), "refused_model_calls": len(r.get("model_rejections", [])),
            "cut_short": _cut_short(r, r.get("rejected_calls", [])),
            "cost_krw": r["cost_krw"], "seconds": r["elapsed_sec"]})
    return _compare(premise, trials)


def _compare(premise: dict, trials: list[dict]) -> dict:
    """파일 결과와 DB 결과를 같은 모양으로 바꾼 뒤의 공통 계산."""
    groups, scored = {}, defaultdict(dict)
    for name in sorted({t["candidate"] for t in trials}):
        mine = [t for t in trials if t["candidate"] == name]
        used, out = [t for t in mine if t["excluded"] is None], [t for t in mine if t["excluded"] is not None]
        for t in used:
            scored[name][t["task_code"], t["rep"]] = t["outcome"]
        counts, costs = Counter(t["outcome"] for t in used), [t["cost_krw"] for t in used]
        groups[name] = {
            "trials": len(mine), "scored": len(used), "counts": dict(counts), "rate": _rate(counts),
            "by_group": {g: {"counts": dict(c), "rate": _rate(c)} for g in (BY_RULES, BY_JUDGE)
                         if (c := Counter(t["outcome"] for t in used if t["decided_by"] == g))},
            "group_unknown": sum(t["decided_by"] is None for t in used),
            "fail_reasons": dict(Counter(t["fail_reason"] for t in used if t["outcome"] == FAIL)),
            "overturned": sorted(t["overturned"] for t in used if t["overturned"]),
            "excluded": dict(Counter(t["excluded"] for t in out)), "excluded_counts": dict(Counter(t["outcome"] for t in out)),
            "models": sorted({m for t in mine for m in t["models"]}),
            "memo_calls": sum(t["memo_calls"] for t in used),
            "refused_model_calls": sum(t["refused_model_calls"] for t in used),
            "cut_short": dict(Counter(t["outcome"] for t in used if t["cut_short"])),
            # 하나라도 모르면 평균을 내지 않음(모르는 비용을 0 으로 보이지 않게)
            "cost_krw_mean": sum(costs) / len(costs) if costs and None not in costs else None,
            "seconds_median": median(s) if (s := [t["seconds"] for t in used if t["seconds"] is not None]) else None}
    pairs = []
    names = [n for n in groups if scored[n]]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = [(scored[a][k], scored[b][k]) for k in scored[a].keys() & scored[b].keys()]
            sure = Counter((x, y) for x, y in both if {x, y} <= {PASS, FAIL})
            pairs.append({"a": a, "b": b, "common": len(both), "same_trials": scored[a].keys() == scored[b].keys(),
                          "both_pass": sure[PASS, PASS], "only_a": sure[PASS, FAIL], "only_b": sure[FAIL, PASS],
                          "both_fail": sure[FAIL, FAIL], "undecided": len(both) - sum(sure.values())})
    return {"kind": "external_agent_summary", "premise": premise, "candidates": groups, "pairs": pairs}


def _db_outcome(row: dict) -> str:
    if row["run_outcome"] is None:
        return NOT_RUN
    if row["run_outcome"] == "env_error":
        return ENV
    if row["grade_status"] != "graded":
        return UNGRADED
    return UNDECIDED if row["judge_status"] != "ok" else PASS if row["success"] else FAIL


def _db_overturned(row: dict) -> str | None:
    """규칙은 다 통과했는데 판정기 표로 떨어진 풀이. 판정기는 규칙에서 떨어진 풀이에도 표를 내므로 관문 조건·정책을 먼저 봅니다.
    판정 불가는 결과 줄이 없으므로(eng_pipeline) 통과한 줄이 없는 관문 조건은 통과로 세지 않습니다.
    끝까지 실행한 범위 안 풀이만, 관문 조건이 하나라도 있을 때만 셉니다(채점 팩에서 문항을 못 찾은 경우를 통과로 세지 않게, Codex 12/20).
    shortcut: 관문인 과정 정책의 판정 불가는 저장되지 않아 구분 못 함, 정책을 관문으로 쓰는 실험을 할 때 저장하도록 고칠 것."""
    gates = [c["passed"] for c in row["conditions"] or [] if condition_gate(c["kind"], c["spec"])]
    rules_passed = bool(gates) and all(gates) and not row["policy_failed"]
    by_judge = _db_outcome(row) == FAIL and row["run_outcome"] == "completed" and not row["out_of_scope"] and row["judge_voted"]
    return f"풀이 {row['trial_id']}" if by_judge and rules_passed else None


def _db_excluded(row: dict) -> str | None:
    if row["run_outcome"] is None:
        return NOT_RUN
    if row["run_by"] == "engine" or row["run_outcome"] == "env_error":   # 우리 엔진은 세 칸이 비어 있는 것이 정상
        return None
    if row["container_used"] is not True:
        return "격리 안 함"
    if row["relay_used"] is not True:
        return "모델 중계 안 씀"
    if row["leak_check_clean"] is None:
        return "이미지 검사 기록 없음"
    return None if row["leak_check_clean"] else "이미지에 팩 흔적이 있거나 다 못 봄"


def summarize_experiment(conn, experiment_id: int, grading_run_id: int | None = None) -> dict:
    """워커로 돌린 에이전트 전체 비교 실험 하나. 계획한 풀이에서 시작해 마지막 실행과 채점 한 번을 붙입니다."""
    with conn.cursor(row_factory=dict_row) as cur:
        runs = cur.execute(
            """SELECT g.grading_run_id, g.grader_version, g.judge_model, g.judge_settings->>'rubric_version' AS rubric_version,
                      p.pack_code || ' ' || p.version AS pack
                 FROM sa_grading_runs g JOIN sa_pack_versions p USING (pack_version_id)
                WHERE g.experiment_id=%(e)s AND g.finished_at IS NOT NULL AND g.purpose IN ('initial','regrade')
                  AND (%(g)s::bigint IS NULL OR g.grading_run_id=%(g)s)
                  AND (g.upto_batch_no IS NULL OR g.upto_batch_no >= (SELECT max(batch_no) FROM sa_trials WHERE experiment_id=%(e)s))
                ORDER BY g.finished_at DESC, g.grading_run_id DESC LIMIT 1""", {"e": experiment_id, "g": grading_run_id}).fetchone()
        if runs is None:
            raise ValueError("이 실험에 전체 풀이를 다 채점한 실행이 없습니다.")
        if cur.execute("SELECT 1 FROM sa_trials WHERE experiment_id=%s AND status IN ('pending','running') LIMIT 1",
                       (experiment_id,)).fetchone():
            raise ValueError("아직 안 끝난 풀이가 있습니다. 중간 성적은 요약하지 않습니다.")
        rows = cur.execute(
            """SELECT ec.label || ' ' || c.name AS candidate, ec.config_snapshot->'whole_agent'->>'run_by' AS run_by,
                      k.code AS task_code, p.rep, t.run_outcome, t.outcome_reason, t.cost_krw::float, t.wall_sec::float,
                      t.container_used, t.relay_used, t.leak_check_clean,
                      t.trial_id,
                      (SELECT jsonb_agg(jsonb_build_object('kind', a.kind, 'spec', a.spec, 'passed', EXISTS (
                           SELECT 1 FROM sa_condition_results r WHERE r.grading_run_id=g.grading_run_id
                            AND r.trial_id=t.trial_id AND r.answer_condition_id=a.answer_condition_id AND r.passed)))
                         FROM sa_answer_conditions a JOIN sa_tasks gk USING (task_id) JOIN sa_templates gt USING (template_id)
                        WHERE gt.pack_version_id=gr.pack_version_id AND gt.code=tp.code AND gk.code=k.code) AS conditions,
                      coalesce((e.prereg->'process_policy'->>'gate')::boolean, false) AND EXISTS (SELECT 1 FROM sa_policy_results r
                        WHERE r.grading_run_id=g.grading_run_id AND r.trial_id=t.trial_id AND NOT r.passed) AS policy_failed,
                      EXISTS (SELECT 1 FROM sa_llm_votes v
                        WHERE v.grading_run_id=g.grading_run_id AND v.trial_id=t.trial_id) AS judge_voted,
                      g.grade_status, g.success, g.judge_status, g.first_fail_type, g.out_of_scope, s.models, s.gateway
                 FROM sa_trials p JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
                 JOIN sa_experiments e ON e.experiment_id=p.experiment_id
                 JOIN sa_experiment_candidates ec USING (experiment_candidate_id) JOIN sa_candidates c USING (candidate_id)
                 LEFT JOIN sa_effective_trials t
                   ON t.experiment_candidate_id=p.experiment_candidate_id AND t.task_id=p.task_id AND t.rep=p.rep
                 JOIN sa_grading_runs gr ON gr.grading_run_id=%s
                 LEFT JOIN sa_trial_grades g ON g.trial_id=t.trial_id AND g.grading_run_id=gr.grading_run_id
                 LEFT JOIN LATERAL (
                   SELECT array_agg(DISTINCT coalesce(attributes->>'model.resolved', name)) FILTER (WHERE kind='llm') AS models,
                          (array_agg(attributes ORDER BY seq DESC) FILTER (WHERE kind='plan' AND name='gateway'))[1] AS gateway
                     FROM sa_spans WHERE trial_id=t.trial_id AND attempt=t.attempt) s ON true
                WHERE p.experiment_id=%s AND p.run_no=1 ORDER BY p.trial_id""",
            (runs["grading_run_id"], experiment_id)).fetchall()
    if any(r["run_by"] is None for r in rows):
        raise ValueError("에이전트 전체를 비교한 실험이 아닙니다.")
    trials = [{
        "candidate": r["candidate"], "task_code": r["task_code"], "rep": r["rep"], "excluded": _db_excluded(r),
        "outcome": _db_outcome(r), "decided_by": decided_by(r["conditions"]), "overturned": _db_overturned(r),
        "fail_reason": "out_of_scope" if r["out_of_scope"] else r["outcome_reason"] or r["first_fail_type"] or r["run_outcome"],
        "models": r["models"] or [], "memo_calls": sum(((r["gateway"] or {}).get("gateway.memo_calls") or {}).values()),
        "refused_model_calls": len((r["gateway"] or {}).get("gateway.model_rejections") or []),
        "cut_short": _cut_short(r, (r["gateway"] or {}).get("gateway.rejected_calls") or []),
        "cost_krw": r["cost_krw"], "seconds": r["wall_sec"]} for r in rows]
    rules_first = tuple(map(int, runs["grader_version"].split("."))) >= RULES_FIRST_GRADER
    return _compare({"experiment_id": experiment_id, **runs, "judged": True, "rules_first": rules_first}, trials)


def render(result: dict) -> str:
    def counted(values):
        return ", ".join(f"{k} {v}" for k, v in sorted(values.items())) or "없음"

    def rate(r):
        if r is None:
            return "내지 않음"
        low, high = (f"{v:.0%}" for v in (r["low"], r["high"]))
        return low if r["low"] == r["high"] else f"{low} ~ {high}"

    def part(group, name):
        if (found := group["by_group"].get(name)) and found["rate"]:
            return f"{rate(found['rate'])} ({found['rate']['trials']}건)"
        return "모름" if group["group_unknown"] else "-"

    premise = result["premise"]
    if "experiment_id" in premise:
        source = (f"- 실험 {premise['experiment_id']}, 채점 {premise['grading_run_id']}(채점기 {premise['grader_version']}, "
                  f"판정기 {premise['judge_model'] or '없음'} {premise['rubric_version'] or ''}), 평가팩 `{premise['pack']}`")
    else:
        source = (f"- 평가팩 `{premise['pack_sha256'][:12]}`, 자료 서버 `{premise['practice_environment']}`, "
                  f"strict 도구 모양 {'켬' if premise['strict_tools'] else '끔'}")
    lines = ["# 외부 에이전트 결과 요약", "", source,
             "- **예전 채점 방법의 결과입니다(규칙을 통과한 시행도 모두 판정기가 봄). 새 방법의 성공률과 비교하거나 섞지 마세요.**"
             if not premise["rules_first"] else
             "- 규칙으로 다 확인되는 문항은 규칙만으로, 글 내용까지 봐야 하는 문항은 판정기(②)가 정했습니다." if premise["judged"] else
             "- **규칙 채점만 했습니다. 판정기가 정하는 문항은 아직 확정이 아닙니다.**",
             "- 순위와 통계 판정이 아닙니다. 규칙 묶음과 판정 묶음은 문항 조건으로만 나눴습니다.",
             "- 외부 에이전트는 격리 컨테이너, 모델 중계, 깨끗한 이미지를 모두 갖춘 시행만 성공률에 넣었습니다. "
             "범위는 보류·판정기 대기·판정 불가·채점 안 됨이 모두 실패일 때와 모두 통과일 때입니다.", "",
             "| 에이전트 | 모델 | 전체 성공률 | 규칙 묶음 | 판정 묶음 | 통과 | 실패 | 판정기 대기 | 판정 불가 | 보류 | 채점 안 됨 | 환경 오류 | 평균 비용(원) | 시간 중앙값(초) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, g in result["candidates"].items():
        cost = "모름" if g["cost_krw_mean"] is None else f"{g['cost_krw_mean']:,.0f}"
        seconds = "-" if g["seconds_median"] is None else f"{g['seconds_median']:.0f}"
        lines.append(f"| {name} | {', '.join(g['models']) or '모름'} | {rate(g['rate'])} | {part(g, BY_RULES)} | {part(g, BY_JUDGE)} | "
                     + " | ".join(str(g["counts"].get(k, 0)) for k in (PASS, FAIL, JUDGE, UNDECIDED, HELD, UNGRADED, ENV)) + f" | {cost} | {seconds} |")
    lines.append("")
    for name, g in result["candidates"].items():
        if g["group_unknown"]:
            lines.append(f"- {name} 어느 묶음인지 모르는 시행 {g['group_unknown']}건: 저장소에서 이 평가팩의 문항 조건을 못 찾음")
        if g["fail_reasons"]:
            lines.append(f"- {name} 실패 이유: {counted(g['fail_reasons'])}")
        if g["overturned"]:
            lines.append(f"- {name} 규칙은 통과했으나 판정기가 떨어뜨린 시행(판정 근거를 사람이 확인할 것): {', '.join(g['overturned'])}")
        if g["excluded"]:
            lines.append(f"- {name} 성공률에서 뺀 시행 {g['trials'] - g['scored']}건: {counted(g['excluded'])} "
                         f"(결과: {counted(g['excluded_counts'])})")
        if g["memo_calls"]:
            lines.append(f"- {name} 메모 도구 사용 {g['memo_calls']}회(확인한 도구라 실패로 세지 않음)")
        if g["refused_model_calls"]:
            lines.append(f"- {name} 중계가 거절한 모델 호출 {g['refused_model_calls']}건. 실패가 우리 제한 때문인지 기록을 확인하세요.")
        if g["cut_short"]:
            lines.append(f"- {name} 단계 한도로 도구 호출이 거절된 뒤 답을 낸 시행 {sum(g['cut_short'].values())}건"
                         f"(결과: {counted(g['cut_short'])}). 거절된 호출이 채점을 바꿨을 수 있으니 기록을 확인하세요.")
    for p in result["pairs"]:
        lines.append(f"- {p['a']} 와 {p['b']}, 같은 문항·반복 {p['common']}건: 둘 다 통과 {p['both_pass']}, {p['a']} 만 {p['only_a']}, "
                     f"{p['b']} 만 {p['only_b']}, 둘 다 실패 {p['both_fail']}, 미정 {p['undecided']}"
                     + ("" if p["same_trials"] else ". **푼 문항이 달라 위 성공률끼리 바로 비교하면 안 됩니다.**"))
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, nargs="*")
    parser.add_argument("--experiment", type=int)
    parser.add_argument("--grading-run", type=int)
    parser.add_argument("--judged", type=Path, action="append")
    parser.add_argument("--leak-check", type=Path, action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.results) == (args.experiment is not None):
        parser.error("결과 파일과 --experiment 중 하나만 주세요.")
    if args.experiment is not None and (args.judged or args.leak_check):
        parser.error("--judged 와 --leak-check 는 결과 파일에만 씁니다.")
    if args.experiment is None and args.grading_run is not None:
        parser.error("--grading-run 은 --experiment 와 함께 씁니다.")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.experiment is not None:
            with connect() as conn:
                conn.read_only = True
                result = summarize_experiment(conn, args.experiment, args.grading_run)
        else:
            result = summarize(read_rows(args.results), read_rows(args.leak_check, whole=True),
                               read_rows(args.judged) if args.judged else None)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result))


if __name__ == "__main__":
    main()
