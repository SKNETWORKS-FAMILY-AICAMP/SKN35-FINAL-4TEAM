"""① 진단·개선(GEPA) 1단계: dev 문항의 실패 기록을 읽어 도구 설명을 고친 후보 초안을 만듭니다.

- 판정·통계에는 들어가지 않습니다. 초안은 사람이 확인한 뒤에만 후보로 등록합니다 (AGENTS 3: 초안 → 사람 확인 → 고정판).
- held 문항 기록은 읽지 않습니다. 고친 후보의 효과는 held 문항으로 따로 판정합니다 (② dev/held 나누기 대기).
- 모델에게는 실패한 조건의 종류·key 만 주고 기대값은 주지 않습니다. 도구 설명에 dev 정답이 새지 않게 합니다.
- 바꾸는 것은 도구 description 뿐입니다. 이름·인자 스키마·권한·이름표는 그대로라 같은 MCP 서버에서 그대로 돕니다.
"""

from __future__ import annotations

import copy
import json

from psycopg.rows import dict_row

from slotagent.common.llm import ModelError, Price
from slotagent.grading.eng_rules import single_fence

MAX_DESCRIPTION = 1000
RESULT_PREVIEW = 300

SYSTEM = (
    "너는 에이전트 도구 설명을 고치는 도우미다. 실패한 풀이 기록을 보고, 모델이 도구를 더 잘 고르고 쓰도록 "
    "도구 description 만 고쳐라. 도구 이름·인자는 바꿀 수 없다. 특정 문항의 정답이나 값을 설명에 넣지 마라. "
    "기존 설명에 있는 사실(데이터 범위, 필드, 필터·정렬 지원 여부, 번호 형식)은 빼지 말고 그대로 두거나 더 분명히 하라. "
    "실패와 관계없는 도구는 답에 넣지 마라. "
    '{"descriptions": {"<도구 이름>": "<새 설명>"}, "reason": "..."} JSON 객체 하나만 답하라.'
)


def failure_digest(conn, grading_run_id: int, label: str, *, limit: int = 20) -> dict:
    """채점 실행 하나에서 후보(label)의 dev 실패 풀이를 모읍니다. 성공·held 풀이는 넣지 않습니다."""
    with conn.cursor(row_factory=dict_row) as cur:
        candidate = cur.execute(
            """SELECT ec.config_snapshot FROM sa_grading_runs r
               JOIN sa_experiment_candidates ec ON ec.experiment_id=r.experiment_id
               WHERE r.grading_run_id=%s AND ec.label=%s""",
            (grading_run_id, label),
        ).fetchone()
        if candidate is None:
            raise ValueError("채점 실행이나 후보가 없습니다.")
        trials = cur.execute(
            """SELECT t.trial_id, t.attempt, k.prompt, t.final_answer, t.run_outcome, t.outcome_reason
               FROM sa_trial_grades g JOIN sa_trials t USING(trial_id)
               JOIN sa_experiment_candidates ec USING(experiment_candidate_id)
               JOIN sa_tasks k ON k.task_id=t.task_id JOIN sa_templates tp ON tp.template_id=k.template_id
               WHERE g.grading_run_id=%s AND ec.label=%s AND g.success IS FALSE AND tp.split='dev'
               ORDER BY t.trial_id LIMIT %s""",
            (grading_run_id, label, limit),
        ).fetchall()
        failures = []
        for t in trials:
            spans = cur.execute(
                # 채점한 시도의 기록만 (load_trace 와 같음). 이전 attempt 의 부분 기록은 섞지 않습니다 (Codex 11/29 F1).
                """SELECT name, tool_args, tool_result, error FROM sa_spans
                   WHERE trial_id=%s AND attempt=%s AND kind='tool' ORDER BY seq""",
                (t["trial_id"], t["attempt"]),
            ).fetchall()
            failed = cur.execute(
                """SELECT c.kind, c.spec->>'key' AS key, r.evidence->'found' AS found FROM sa_condition_results r
                   JOIN sa_answer_conditions c USING(answer_condition_id)
                   WHERE r.grading_run_id=%s AND r.trial_id=%s AND r.passed IS FALSE ORDER BY c.seq""",
                (grading_run_id, t["trial_id"]),
            ).fetchall()
            failures.append({
                "prompt": t["prompt"],
                "final_answer": t["final_answer"],
                "outcome": t["run_outcome"],
                "outcome_reason": t["outcome_reason"],
                "tool_calls": [{"name": s["name"], "args": s["tool_args"], "error": s["error"],
                                "result": (s["tool_result"] or "")[:RESULT_PREVIEW]} for s in spans],
                # 실패 조건만 읽습니다. found 는 실패에서 모델 답·기록에서 찾은 값입니다 (성공한 link 는 기대 토큰을
                # 복사하므로 성공 조건은 넣지 않습니다, Codex 11/29).
                "failed_conditions": [{"kind": f["kind"], "key": f["key"], "found": f["found"]} for f in failed],
            })
    tools = [{"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
             for t in candidate["config_snapshot"]["tools"]]
    return {"tools": tools, "failures": failures}


def propose(model, *, provider: str, model_name: str, digest: dict, price: Price | None = None) -> dict:
    """모델에게 고친 설명을 받습니다. 형식이 틀리면 빈 제안을 돌려줍니다. raw 는 사람이 검토할 원문입니다."""
    reply = model.chat(
        provider=provider, model=model_name,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": json.dumps(digest, ensure_ascii=False, default=str)}],
        tools=[], temperature=0, seed=0, max_tokens=16000, max_api_retries=2, timeout_sec=300, price=price or Price(),
    )
    if not isinstance(reply.text, str):
        raise ModelError("bad_reply")
    empty = {"descriptions": {}, "reason": "", "raw": reply.text}
    count, inner = single_fence(reply.text)  # 채점이 아니라 초안 받기라 코드 블록 하나는 받아 줍니다.
    if count and inner is None:
        return empty  # 블록이 둘 이상이거나 json 이 아닌 블록 (Codex 11/29 F3)
    try:
        out = json.loads(inner if inner is not None else reply.text)
    except ValueError:
        return empty
    if not isinstance(out, dict) or not isinstance(out.get("descriptions"), dict):
        return empty
    return {"descriptions": out["descriptions"], "reason": str(out.get("reason", "")), "raw": reply.text}


def apply_proposal(component: dict, descriptions: dict) -> dict:
    """후보 component_spec(tool_bundle)에 설명만 바꿔 새 초안을 만듭니다. 원본은 바꾸지 않습니다."""
    if component.get("kind") != "tool_bundle":
        raise ValueError("도구 묶음 후보만 고칠 수 있습니다.")
    names = {t["name"] for t in component["tools"]}
    if not descriptions or not set(descriptions) <= names:
        raise ValueError("후보에 있는 도구의 설명만 고칠 수 있습니다.")
    for text in descriptions.values():
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_DESCRIPTION:
            raise ValueError(f"설명은 1~{MAX_DESCRIPTION}자 문자열이어야 합니다.")
    draft = copy.deepcopy(component)
    for tool in draft["tools"]:
        if tool["name"] in descriptions:
            tool["description"] = descriptions[tool["name"]].strip()
    return draft
