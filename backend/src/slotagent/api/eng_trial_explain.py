"""① 시행 하나의 실패 근거. 본체는 grading.eng_explain, 여기서는 볼 수 있는 범위만 정합니다.

GET /api/experiments/{id}/trials/{trial_id}/explain?analysis_id=<선택>

full(정답·원시 근거 포함)은 로그인을 켜지 않은 서버의 dev 문항만(아래 두 목록 제외), 나머지는 public 입니다. 요청으로 고를 수 없습니다.
public 은 full 에서 지우지 않고 허용한 칸만 새로 만듭니다. 찾은 값·도구 응답·최종 답·판정 인용에도 정답이 들어갈 수 있습니다.
실험을 만든 사람만. 남의 실험과 없는 실험은 같은 404 입니다.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Query, Request

from slotagent.api.eng_experiments import ExperimentId, _check_owner
from slotagent.common import contracts, session
from slotagent.common.checks import CheckError
from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD, explain_trial
from slotagent.grading.eng_items import CONDITION_ITEMS, item_scores
from slotagent.grading.eng_pipeline import TAG

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/experiments")
TrialId = ExperimentId
RESULT_LIMIT = 4000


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


def explain(conn, experiment_id: int, trial_id: int, analysis_id: int | None = None) -> dict:
    """conn 은 앱 연결처럼 autocommit 이고 거래 중이 아니어야 합니다."""
    # 실행 중인 시행도 상태와 호출 기록이 같은 순간의 것이게 한 시점으로 읽음
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        code, x = _read(conn, experiment_id, trial_id, analysis_id)
    if x["recheck"] and (unreadable := x["recheck"]["unreadable"]):
        # 예외 문구에는 기록 값이 섞일 수 있어 종류만 남김
        log.warning("시행 %s 근거를 다시 읽지 못함: %s %s", trial_id, unreadable["stage"], unreadable["error"])
    # held 는 실행·채점한 팩만이 아니라 DB 의 어느 팩에서든. 같은 유형 코드는 같은 유형 (② 12/17 확인).
    # 근거를 읽는 사이 held 가 된 것도 막으려고 위 시점 밖에서, 응답을 만들기 직전에 봅니다.
    held = conn.execute("SELECT EXISTS (SELECT 1 FROM sa_templates WHERE code=%s AND split='held')", (code,)).fetchone()[0]
    body = respond(x, code, held=held or code in TREAT_AS_HELD, full=not session.public_url() and code not in PUBLIC_ONLY,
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


@router.get("/{experiment_id}/trials/{trial_id}/explain")
def explain_route(
    request: Request,
    experiment_id: ExperimentId,
    trial_id: TrialId,
    analysis_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    with request.app.state.connect() as conn:
        _check_owner(conn, experiment_id)
        return explain(conn, experiment_id, trial_id, analysis_id)
