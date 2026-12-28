"""① 시행 하나의 실패 근거. 본체는 grading.eng_explain, 여기서는 볼 수 있는 범위만 정합니다.

GET /api/experiments/{id}/trials/{trial_id}/explain?analysis_id=<선택>
GET /api/experiments/{id}/trials/compare?passed_trial_id=&failed_trial_id=&analysis_id=<선택>   같은 문항의 성공·실패 나란히 보기

full(정답·원시 근거 포함)은 로그인을 켜지 않은 서버의 dev 문항만(아래 두 목록 제외), 나머지는 public 입니다. 요청으로 고를 수 없습니다.
public 은 full 에서 지우지 않고 허용한 칸만 새로 만듭니다. 찾은 값·도구 응답·최종 답·판정 인용에도 정답이 들어갈 수 있습니다.
나란히 보기도 같은 규칙이지만 held·공개 제한 문항은 줄여 보이지 않고 거절합니다(호출 인자가 들어가고, 갈린 조건 수만으로도 정답 조건이 드러남).
실험을 만든 사람만. 남의 실험과 없는 실험은 같은 404 입니다.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Query, Request

from slotagent.api.eng_experiments import ExperimentId, _check_owner
from slotagent.api.eng_limits import check_result_access
from slotagent.common import contracts, session
from slotagent.common.checks import CheckError
from slotagent.common.hashing import canonical_json
from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD, explain_trial
from slotagent.grading.eng_items import CONDITION_ITEMS, PairMismatch, compare_pair, item_scores
from slotagent.grading.eng_pipeline import TAG

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/experiments")
TrialId = ExperimentId
RESULT_LIMIT = 4000
NOTICE = "진단용입니다. 두 풀이가 갈린 조건을 보여 줄 뿐, 실패 원인을 확정하지 않습니다."   # 계약의 const 와 같아야 함


def _grade(grade: dict | None) -> dict | None:
    """이름 규칙에 맞지 않는 옛 태그는 원문에 무엇이 들었는지 몰라 있다는 것만 알립니다."""
    return grade and {**grade, **{key: [tag if tag and TAG.fullmatch(tag) else "unrecognized_tag" for tag in grade[key]]
                                  for key in ("fail_tags", "unmeasurable")}}


def _items(x: dict, hide: bool) -> dict | None:
    """항목별 점수(12/18). 채점 전이거나 held·공개 제한 유형이면 없음 — 헛걸음 같은 행동 신호도 숨김(Codex 12/18 검토, 사용자 결정)."""
    if x["grading_run_id"] is None or hide:
        return None
    scores = item_scores(x)
    return {key: scores[key] for key in (*CONDITION_ITEMS, "waste")}


def respond(x: dict, template_code: str, *, held: bool, full: bool, limited: bool = False) -> dict:
    """explain_trial 의 결과를 계약 모양으로 바꿉니다. held 는 full 일 수 없고 조건 개수도 주지 않습니다."""
    recheck = x["recheck"]
    stage = recheck and recheck["unreadable"] and recheck["unreadable"]["stage"]
    body = {"view": "public", "template_code": template_code, "grade": _grade(x["grade"]),
            **{key: x[key] for key in ("trial_id", "grading_run_id", "grader_version", "ending")}}
    if (items := _items(x, held or limited)) is not None:
        body["items"] = items
    if full and not held:
        if x.get("suspects"):
            body["suspects"] = x["suspects"]
        return body | {
            "view": "full",
            "task_code": x["task_code"],
            "final_answer": x["final_answer"],
            # read_after_approval 은 계약에 아직 없는 칸이라 빼고 보냅니다 (내부 진단만).
            "conditions": [{k: v for k, v in c.items() if k != "read_after_approval"} for c in x["conditions"]],
            "policy": x["policy"],
            "judge": [{"question": question, **{key: vote.get(key) for key in ("state", "answer", "model", "vote_no", "quote")}}
                      for question, vote in x["judge"].items()],
            # role·role_source 는 계약에 아직 없는 칸이라 빼고 보냅니다 (P-18 역할별 보기는 내부 함수만).
            "tools": [{**{k: v for k, v in tool.items() if k not in ("role", "role_source")}, "result": tool["result"] and tool["result"][:RESULT_LIMIT],
                       "result_chars": None if tool["result"] is None else len(tool["result"])} for tool in x["tools"]],
            "recheck": recheck and {"unreadable_stage": stage, "differs": recheck["differs"],
                                    "policy_differs": recheck["policy_differs"]},
        }
    counts: dict[tuple[str, bool], dict[str, int]] = {}
    for c in x["conditions"]:
        row = counts.setdefault((c["kind"], c["gate"]), {"passed_count": 0, "failed_count": 0, "undecided_count": 0})
        row["undecided_count" if c["passed"] is None else "passed_count" if c["passed"] else "failed_count"] += 1
    return body | {
        "conditions": None if held else [{"kind": kind, "gate": gate, **n} for (kind, gate), n in sorted(counts.items())],
        "policy": [{"rule": p["rule"], "passed": p["passed"]} for p in x["policy"]],
        "judge": [{"question": question, "state": vote["state"]} for question, vote in x["judge"].items()],
        "recheck": recheck and {
            "unreadable_stage": stage,
            "changed": None if recheck["differs"] is None else bool(recheck["differs"] or recheck["policy_differs"])},
    }


def _held(conn, code: str) -> bool:
    """실행·채점한 팩만이 아니라 DB 의 어느 팩에서든 held 인 유형 코드인가. 같은 유형 코드는 같은 유형 (② 12/17 확인)."""
    return code in TREAT_AS_HELD or conn.execute(
        "SELECT EXISTS (SELECT 1 FROM sa_templates WHERE code=%s AND split='held')", (code,)).fetchone()[0]


def explain(conn, experiment_id: int, trial_id: int, analysis_id: int | None = None) -> dict:
    """conn 은 앱 연결처럼 autocommit 이고 거래 중이 아니어야 합니다."""
    # 실행 중인 시행도 상태와 호출 기록이 같은 순간의 것이게 한 시점으로 읽음
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        code, x = _read(conn, experiment_id, trial_id, analysis_id)
    if x["recheck"] and (unreadable := x["recheck"]["unreadable"]):
        # 예외 문구에는 기록 값이 섞일 수 있어 종류만 남김
        log.warning("시행 %s 근거를 다시 읽지 못함: %s %s", trial_id, unreadable["stage"], unreadable["error"])
    # 근거를 읽는 사이 held 가 된 것도 막으려고 위 시점 밖에서, 응답을 만들기 직전에 봅니다.
    body = respond(x, code, held=_held(conn, code), full=not session.public_url() and code not in PUBLIC_ONLY,
                   limited=code in PUBLIC_ONLY)
    return contracts.validate("api", body, part="trial_explain_response")


def _read(conn, experiment_id: int, trial_id: int, analysis_id: int | None) -> tuple[str, dict]:
    row = conn.execute(
        """SELECT tp.code FROM sa_trials t JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
            WHERE t.trial_id=%s AND t.experiment_id=%s""",
        (trial_id, experiment_id),
    ).fetchone()
    if row is None:
        raise CheckError("not_found", ["시행이 없습니다."])
    code, grading_run_id = row[0], None
    if analysis_id is not None:
        run = conn.execute(
            """SELECT a.grading_run_id FROM sa_analyses a JOIN sa_trial_grades g USING (grading_run_id)
                WHERE a.analysis_id=%s AND a.experiment_id=%s AND g.trial_id=%s""",
            (analysis_id, experiment_id, trial_id),
        ).fetchone()
        if run is None:
            raise CheckError("not_found", ["이 분석에 이 시행의 채점 결과가 없습니다."])
        grading_run_id = run[0]
    x = explain_trial(conn, trial_id, grading_run_id)
    row = None
    # 0019 를 아직 적용하지 않은 DB 에서도 나머지 근거는 보이게 함
    if conn.execute("SELECT to_regclass('sa_trial_suspects')").fetchone()[0]:
        row = conn.execute("""SELECT s.source, s.model, s.items FROM sa_trial_suspects s JOIN sa_trial_grades g USING (trial_grade_id)
                               WHERE g.grading_run_id=%s AND g.trial_id=%s""", (x["grading_run_id"], trial_id)).fetchone()
    return code, {**x, "suspects": row and dict(zip(("source", "model", "items"), row, strict=True))}


def compare(conn, experiment_id: int, passed_id: int, failed_id: int, analysis_id: int | None = None) -> dict:
    """같은 실험·같은 문항의 성공 시행과 실패 시행. conn 은 explain 과 같은 조건."""
    found = _pair_tasks(conn, experiment_id, [passed_id, failed_id])

    def refuse_restricted():
        if any(code in PUBLIC_ONLY or _held(conn, code) for code, _ in found.values()):
            raise CheckError("invalid_spec", ["나란히 보기를 제공하지 않는 문항입니다."])

    # 채점·분석·기록을 읽기 전에 거절해, 오류 코드로도 held 문항의 상태가 드러나지 않게 함 (Codex 12/20)
    refuse_restricted()
    try:
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            run_id = _pair_run(conn, experiment_id, [passed_id, failed_id], analysis_id)
            pair = [explain_trial(conn, trial_id, run_id) for trial_id in (passed_id, failed_id)] if run_id else None
    finally:
        # 읽는 사이 held 로 바뀌었으면 읽기가 실패했어도 같은 거절. 분류는 이 검사 시점 기준(explain 과 같음): 그 뒤에 바뀐 것은 다음 요청부터
        refuse_restricted()
    if found[passed_id][1] != found[failed_id][1]:
        raise CheckError("invalid_spec", ["서로 다른 문항의 풀이는 비교할 수 없습니다."])
    if pair is None:
        raise CheckError("invalid_spec", ["두 풀이를 함께 채점한 결과가 아직 없습니다."])
    passed, failed = pair
    if [(x["grade"] or {}).get("success") for x in pair] != [True, False]:
        raise CheckError("invalid_spec", ["성공으로 채점된 풀이와 실패로 채점된 풀이를 골라 주세요."])
    try:
        out = compare_pair(passed, failed)
    except PairMismatch:
        raise CheckError("invalid_spec", ["채점 조건이 다른 풀이는 비교할 수 없습니다."]) from None
    full = not session.public_url()
    body = {
        "view": "full" if full else "public", "notice": NOTICE, "template_code": found[passed_id][0],
        "passed_trial_id": passed_id, "failed_trial_id": failed_id, "grading_run_id": run_id,
        "passed_items": _items(passed, hide=False), "failed_items": _items(failed, hide=False),
        # splits 가 비어도 어디서 떨어졌는지 알 수 있게. 보류(None)가 있으면 통과로 치지 않음
        "failed_reason": {"first_fail_type": failed["grade"]["first_fail_type"], "result_class": failed["grade"]["result_class"],
                          "rules_passed": all(c["passed"] is True for c in failed["conditions"] if c["gate"] or c["kind"] == "forbidden")},
    }
    if full:
        ours, theirs = ({c["seq"]: c for c in x["conditions"]} for x in pair)
        # 성공한 쪽 값은 사실상 정답이라 full 에만 (같은 조건에서 explain 이 이미 보여 주는 값)
        body |= {"task_code": out["task_code"], "splits": [
            s if s["kind"] != "info" else {**s, "key": theirs[s["condition"]]["expected"].get("key"),
                                           "passed_value": ours[s["condition"]]["found"], "failed_value": theirs[s["condition"]]["found"]}
            for s in out["splits"]],
            # 규칙 조건으로 안 갈린 짝도 설명되게: 판정기 답이 다른 질문, 실패 쪽만 규칙 판정이 보류된 조건
            "judge_splits": [{"question": q, "passed_answer": a["answer"], "failed_answer": b["answer"],
                              "passed_quote": a["quote"], "failed_quote": b["quote"]}
                             for q, a in sorted(passed["judge"].items()) if "quote" in a and "quote" in (b := failed["judge"].get(q, {}))   # 채택한 표가 있는 것만
                             and a["answer"] != b["answer"]],
            "undecided": [{"condition": seq, "kind": c["kind"], "key": c["expected"].get("key"), "reason": c["undecided"]}
                          for seq, c in sorted(theirs.items()) if c["passed"] is None and ours[seq]["passed"] is True],
            "same_answer": _same_answer(passed["final_answer"], failed["final_answer"])}
    else:   # 호출 인자·도구 이름·몇 번째 조건인지는 주지 않음 (explain 의 public 과 같음)
        counts = Counter((s["kind"], s["gate"]) for s in out["splits"])
        body["splits"] = [{"kind": kind, "gate": gate, "count": n} for (kind, gate), n in sorted(counts.items())]
    return contracts.validate("api", body, part="trial_compare_response")


def _same_answer(a: str | None, b: str | None) -> bool:
    """최종 답이 같은가. JSON 이면 띄어쓰기·칸 순서는 안 봄."""
    if a is None or b is None:
        return False
    try:
        return canonical_json(json.loads(a)) == canonical_json(json.loads(b))
    except (ValueError, RecursionError, OverflowError):   # JSON 이 아니거나 너무 깊거나 무한대(1e999)인 답은 원문끼리
        return a.strip() == b.strip()


def _pair_tasks(conn, experiment_id: int, trial_ids: list[int]) -> dict:
    """{시행: (유형 코드, 문항 번호)}"""
    found = {row[0]: row[1:] for row in conn.execute(
        """SELECT t.trial_id, tp.code, t.task_id FROM sa_trials t JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
            WHERE t.trial_id=ANY(%s) AND t.experiment_id=%s""", (trial_ids, experiment_id))}
    if set(found) != set(trial_ids):
        raise CheckError("not_found", ["시행이 없습니다."])
    return found


def _pair_run(conn, experiment_id: int, trial_ids: list[int], analysis_id: int | None) -> int | None:
    """두 시행을 모두 채점한 끝난 실행 중 최신. 기준이 섞이지 않게 채점 실행은 하나만 씁니다."""
    chosen = None
    if analysis_id is not None:
        chosen = conn.execute("SELECT grading_run_id FROM sa_analyses WHERE analysis_id=%s AND experiment_id=%s",
                              (analysis_id, experiment_id)).fetchone()
        if chosen is None:
            raise CheckError("not_found", ["분석이 없습니다."])
    run = conn.execute(
        """SELECT r.grading_run_id FROM sa_grading_runs r JOIN sa_trial_grades g USING (grading_run_id)
            WHERE r.experiment_id=%s AND r.finished_at IS NOT NULL AND g.trial_id=ANY(%s)
              AND CASE WHEN %s::bigint IS NULL THEN r.purpose IN ('initial','regrade') ELSE r.grading_run_id=%s END
            GROUP BY r.grading_run_id, r.finished_at HAVING count(DISTINCT g.trial_id)=%s
            ORDER BY r.finished_at DESC, r.grading_run_id DESC LIMIT 1""",
        (experiment_id, trial_ids, chosen and chosen[0], chosen and chosen[0], len(set(trial_ids))),
    ).fetchone()
    return run and run[0]


@router.get("/{experiment_id}/trials/compare")
def compare_route(
    request: Request,
    experiment_id: ExperimentId,
    passed_trial_id: Annotated[int, Query(ge=1, le=2**63 - 1)],
    failed_trial_id: Annotated[int, Query(ge=1, le=2**63 - 1)],
    analysis_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    with request.app.state.connect() as conn:
        check_result_access(conn, _check_owner(conn, experiment_id), experiment_id)
        return compare(conn, experiment_id, passed_trial_id, failed_trial_id, analysis_id)


@router.get("/{experiment_id}/trials/{trial_id}/explain")
def explain_route(
    request: Request,
    experiment_id: ExperimentId,
    trial_id: TrialId,
    analysis_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    with request.app.state.connect() as conn:
        check_result_access(conn, _check_owner(conn, experiment_id), experiment_id)
        return explain(conn, experiment_id, trial_id, analysis_id)
