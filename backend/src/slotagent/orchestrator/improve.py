"""① 진단·개선(GEPA) 1단계: dev 문항의 실패 기록을 읽어 도구 설명을 고친 후보 초안을 만듭니다.

- 판정·통계에는 들어가지 않습니다. 초안은 사람이 확인한 뒤에만 후보로 등록합니다 (AGENTS 3: 초안 → 사람 확인 → 고정판).
- held 문항 기록은 읽지 않습니다. 고친 후보의 효과는 held 문항으로 따로 판정합니다 (② dev/held 나누기 대기).
- 모델에게는 실패한 조건의 종류·key 만 주고 기대값은 주지 않습니다. 도구 설명에 dev 정답이 새지 않게 합니다.
- 바꾸는 것은 도구 description 뿐입니다. 이름·인자 스키마·권한·이름표는 그대로라 같은 MCP 서버에서 그대로 돕니다.
- draft_from_run: dev 갈림 진단(diagnose) → 진 후보의 원인 도구만 → 설명 제안 → 초안. 저장·등록은 하지 않습니다.
"""

from __future__ import annotations

import copy
import json

from psycopg.rows import dict_row

from slotagent.common.llm import ModelError, Price
from slotagent.grading.eng_rules import single_fence
from slotagent.orchestrator import diagnose

MAX_DESCRIPTION = 1000
RESULT_PREVIEW = 300
EDITABLE_KINDS = ("tool_bundle", "tool_search")  # 둘 다 tools[].description 을 그대로 씀

SYSTEM = (
    "너는 에이전트 도구 설명을 고치는 도우미다. 실패한 풀이 기록을 보고, 모델이 도구를 더 잘 고르고 쓰도록 "
    "도구 description 만 고쳐라. 도구 이름·인자는 바꿀 수 없다. 특정 문항의 정답이나 값을 설명에 넣지 마라. "
    "기존 설명에 있는 사실(데이터 범위, 필드, 필터·정렬 지원 여부, 번호 형식)은 빼지 말고 그대로 두거나 더 분명히 하라. "
    "실패와 관계없는 도구는 답에 넣지 마라. "
    "diagnosis 가 있으면 거기 적힌 도구만 고쳐라. diagnosis 는 성공한 풀이와의 도구 사용 차이일 뿐 원인 확정이 아니다. "
    "not_found_by_search 는 도구 검색에 안 걸렸다는 뜻이니 이 도구가 언제 필요한지 사용자가 쓸 만한 낱말로 설명하고, "
    "not_called·found_not_called·not_searched 는 언제 이 도구를 불러야 하는지 분명히 하라. "
    # 12/03 실측: 이 두 문장 없이는 문항 채점 규칙(횟수 세는 법·상태 값)을 설명에 옮겨 적음 (dev 에서만 확인)
    "설명에는 도구가 무엇을 돌려주는지와 어떤 요청에서 다른 도구 대신 이 도구를 불러야 하는지만 1~3문장으로 써라. "
    "실패 풀이의 답 형식·필드 이름·상태 값·횟수 세는 법·보고 방법 같은 문항의 채점 규칙은 설명에 넣지 마라. "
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
    """후보 component_spec(tool_bundle·tool_search)에 설명만 바꿔 새 초안을 만듭니다. 원본은 바꾸지 않습니다."""
    if component.get("kind") not in EDITABLE_KINDS:
        raise ValueError("도구 묶음·도구 검색 후보만 고칠 수 있습니다.")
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


def causes(diagnosis: dict, loser: str) -> dict[str, list[dict]]:
    """진단에서 loser 가 진 원인 도구만 (이긴 쪽만 쓴 도구). {도구: [{code, count}]}. 증상(진 쪽 오류·헛호출)은 뺍니다."""
    out: dict[str, list[dict]] = {}
    for row in diagnosis["tools"]:
        items = [{"code": r["code"], "count": r["count"]} for r in row["reasons"]
                 if r["code"] in diagnose.WINS and r["winner"] != loser]
        if items:
            out[row["tool"]] = items
    return out


def draft_from_run(conn, model, *, grading_run_id: int, label: str, baseline: str, provider: str, model_name: str,
                   price: Price | None = None, limit: int = 20) -> dict:
    """채점 실행 하나에서 label 후보의 개선 초안. dev 문항만 읽습니다. 저장·등록하지 않습니다 (사람 확인 뒤 등록).

    status: no_cause(dev 에서 label 이 진 짝이 없음) · empty_proposal(원인 도구 설명 제안이 없음) · draft."""
    component = _component(conn, grading_run_id, label)
    diag = diagnose.diagnose(diagnose.load_trials(conn, grading_run_id, split="dev"), baseline=baseline, candidate=label)
    own = {t["name"] for t in component["tools"]}
    focus = {name: items for name, items in causes(diag, label).items() if name in own}
    out = {"label": label, "diagnosis": diag, "focus": sorted(focus)}
    if not focus:
        return {**out, "status": "no_cause"}
    digest = failure_digest(conn, grading_run_id, label, limit=limit)
    digest["diagnosis"] = [{"tool": name, "reasons": focus[name]} for name in sorted(focus)]
    proposal = propose(model, provider=provider, model_name=model_name, digest=digest, price=price)
    kept = {name: text for name, text in proposal["descriptions"].items() if name in focus}
    proposal = {**proposal, "dropped": sorted(set(proposal["descriptions"]) - set(kept))}
    if not kept:
        return {**out, "status": "empty_proposal", "proposal": proposal}
    try:
        draft = apply_proposal(component, kept)
    except ValueError:
        return {**out, "status": "empty_proposal", "proposal": proposal}
    return {**out, "status": "draft", "proposal": proposal, "draft": draft,
            "leaked_keys": leaked_keys(digest, component, kept)}


def leaked_keys(digest: dict, component: dict, descriptions: dict) -> dict[str, list[str]]:
    """사람 확인용 경고: 실패 조건 key 가 새 설명에 새로 나타났는지 (원래 설명에 있던 것은 뺌). 막지는 않습니다.

    shortcut: 글자 일치만 봄 — 번역·바꿔 쓴 채점 지시는 못 잡고 status 같은 흔한 낱말은 오탐. 사람 검토를 대신하지 않음."""
    keys = {c["key"] for f in digest["failures"] for c in f["failed_conditions"] if c.get("key")}
    before = {t["name"]: t["description"] for t in component["tools"]}
    return {name: sorted(k for k in keys if k in text and k not in before[name]) for name, text in descriptions.items()}


def _component(conn, grading_run_id: int, label: str) -> dict:
    with conn.cursor() as cur:
        row = cur.execute(
            """SELECT c.component_spec FROM sa_grading_runs r
               JOIN sa_experiment_candidates ec ON ec.experiment_id=r.experiment_id
               JOIN sa_candidates c USING(candidate_id) WHERE r.grading_run_id=%s AND ec.label=%s""",
            (grading_run_id, label),
        ).fetchone()
    if row is None:
        raise ValueError("채점 실행이나 후보가 없습니다.")
    if row[0].get("kind") not in EDITABLE_KINDS:
        raise ValueError("도구 묶음·도구 검색 후보만 고칠 수 있습니다.")
    return row[0]


# 진 쪽에 그 도구가 한 번도 안 보인 이유. 처음부터 보여 주면(always_loaded) 바로 닿는 것만.
HIDDEN = ("not_searched", "not_found_by_search")


def promote(component: dict, diagnosis: dict, loser: str) -> dict:
    """LLM 없는 기준선: tool_search 후보에서 진 쪽에 안 보인 원인 도구를 always_loaded 로 올린 초안.

    설명은 안 바꿉니다. LLM 설명 초안과 비교할 기준입니다. status: no_cause · all_loaded(검색할 도구가 안 남아
    도구 묶음과 같아짐, 초안 없음) · draft."""
    if component.get("kind") != "tool_search":
        raise ValueError("도구 검색 후보만 올릴 수 있습니다.")
    always = set(component["search"].get("always_loaded", []))
    names = {t["name"] for t in component["tools"]}
    up = sorted(name for name, items in causes(diagnosis, loser).items()
                if name in names - always and any(i["code"] in HIDDEN for i in items))
    out = {"label": loser, "focus": up}
    if not up:
        return {**out, "status": "no_cause"}
    if not names - always - set(up):
        return {**out, "status": "all_loaded"}
    draft = copy.deepcopy(component)
    draft["search"]["always_loaded"] = sorted(always | set(up))
    return {**out, "status": "draft", "draft": draft}


def promote_from_run(conn, *, grading_run_id: int, label: str, baseline: str) -> dict:
    """채점 실행 하나(dev 만)에서 promote. 모델을 부르지 않고 저장·등록하지 않습니다."""
    component = _component(conn, grading_run_id, label)
    diag = diagnose.diagnose(diagnose.load_trials(conn, grading_run_id, split="dev"), baseline=baseline, candidate=label)
    return {**promote(component, diag, label), "diagnosis": diag}


def drafts_for_experiment(conn, model, *, experiment_id: int, provider: str, model_name: str,
                          price: Price | None = None) -> list[dict]:
    """오케스트레이터 Backend.drafts 본체. 비교 후보마다 기준선(promote, tool_search 만)·설명 초안(describe).

    status 가 draft 가 아닌 것도 그대로 돌려줌(사람이 왜 없는지 보게). 저장·등록하지 않습니다."""
    with conn.cursor() as cur:
        # shortcut: 실험의 마지막 채점 실행을 씀. 다시 채점한 실행을 골라야 하면 최종 분석의 grading_run_id 로 바꿈
        run = cur.execute("SELECT max(grading_run_id) FROM sa_grading_runs WHERE experiment_id=%s",
                          (experiment_id,)).fetchone()[0]
        rows = cur.execute("SELECT label, candidate_id, role FROM sa_experiment_candidates WHERE experiment_id=%s "
                           "ORDER BY label", (experiment_id,)).fetchall()
    if run is None:
        raise ValueError("채점 실행이 없습니다.")
    base = next(label for label, _, role in rows if role == "baseline")
    out = []
    for label, cid, role in rows:
        if role != "candidate" or _component(conn, run, label).get("kind") not in EDITABLE_KINDS:
            continue
        head = {"source_id": cid, "label": label}
        if _component(conn, run, label)["kind"] == "tool_search":
            r = promote_from_run(conn, grading_run_id=run, label=label, baseline=base)
            out.append({**head, "method": "promote", "status": r["status"], "focus": r["focus"],
                        "component_spec": r.get("draft"), "reason": "검색에 안 보인 원인 도구를 처음부터 보이게"})
        r = draft_from_run(conn, model, grading_run_id=run, label=label, baseline=base, provider=provider,
                           model_name=model_name, price=price)
        out.append({**head, "method": "describe", "status": r["status"], "focus": r["focus"],
                    "component_spec": r.get("draft"), "reason": r.get("proposal", {}).get("reason", "")})
    return out
