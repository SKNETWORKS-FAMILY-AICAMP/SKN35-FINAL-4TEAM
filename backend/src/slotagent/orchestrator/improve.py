"""① 진단·개선(GEPA) 1단계: dev 문항의 실패 기록을 읽어 도구 설명을 고친 후보 초안을 만듭니다.

- 판정·통계에는 들어가지 않습니다. 초안은 사람이 확인한 뒤에만 후보로 등록합니다 (AGENTS 3: 초안 → 사람 확인 → 고정판).
- held 문항 기록은 읽지 않습니다. 고친 후보의 효과는 held 문항으로 따로 판정합니다 (② dev/held 나누기 대기).
- 모델에게는 실패한 조건의 종류·key 만 주고 기대값은 주지 않습니다. 도구 설명에 dev 정답이 새지 않게 합니다.
- 바꾸는 것은 도구 description 뿐입니다. 이름·인자 스키마·권한·이름표는 그대로라 같은 MCP 서버에서 그대로 돕니다.
- draft_from_run: dev 갈림 진단(diagnose) → 진 후보의 원인 도구만 → 설명 제안 → 초안. 저장·등록은 하지 않습니다.
- dev 안에서도 유형을 고치는 쪽(fit)·고르는 쪽(select)으로 나눕니다(fold). 같은 문항으로 고치고 재면 표본 안 효과라
  (12/03 B″), 초안은 fit 만 보고 만듭니다. 등록한 초안은 select 문항만 다시 돌려(select_plan) 고치기 전 후보보다 성공이
  많을 때만(select_result) held 계획으로 갑니다. 거르기일 뿐 판정이 아니고, held 는 여전히 마지막 판정만.
  유형을 코드 해시 순으로 줄 세워 FOLD_K 겹에 돌아가며 배정하고(겹 크기가 같음), holdout 번째 겹이 select 입니다. holdout 을 0·1·2 로 돌리면 초안 셋이 각자 자기
  겹에서 평가돼 dev 전부가 표본 밖 평가에 쓰입니다. 셋을 합친 성적은 절차의 평가이지 최종 후보 하나의 성적이 아닙니다.
  기본 holdout=0. 결과의 fold 칸(holdout·유형 목록 sha)으로 어떤 배정인지 남깁니다.
- 진 짝 중 도구 이름 차이로 설명 못 한 짝(uncovered)은 prompt_side 로 따로 셉니다 (12/10 실측: 대부분 final_answer).
  원인 도구가 없고 그런 짝만 있으면 모델을 부르지 않고 status=prompt_side. 관찰 분류일 뿐 "지시문이 원인"·"도구
  설명으로 못 고침"의 판정이 아닙니다 (Codex 12/10).
"""

from __future__ import annotations

import copy
import hashlib
import json

from psycopg.rows import dict_row

from slotagent.common.llm import ModelError, Price
from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.grading.eng_rules import single_fence
from slotagent.orchestrator import diagnose

MAX_DESCRIPTION = 1000
RESULT_PREVIEW = 300
EDITABLE_KINDS = ("tool_bundle", "tool_search")  # 둘 다 tools[].description 을 그대로 씀
FOLDS = ("fit", "select")
FOLD_K = 3


def folds(templates) -> dict[str, int]:
    """dev 유형 → 겹 번호. 코드 해시 순으로 줄 세워 돌아가며 배정 (v0.3 dev 30 → 10·10·10).
    배정은 넘긴 유형 집합에 따라 정해지므로 같은 채점 실행의 dev 유형 전체를 넘겨야 합니다 (유형이 늘면 바뀜)."""
    order = sorted({t for t in templates if t}, key=lambda t: hashlib.sha256(t.encode()).hexdigest())
    return {t: i % FOLD_K for i, t in enumerate(order)}


def fold_meta(templates, which: str | None, holdout: int) -> dict:
    """어떤 배정으로 만든 결과인지. templates_sha = 정렬한 유형 코드 목록의 sha256 (유형이 바뀌면 배정도 바뀜)."""
    codes = sorted({t for t in templates if t})
    return {"which": which, "holdout": holdout, "templates": len(codes),
            "templates_sha": "sha256:" + hashlib.sha256("\n".join(codes).encode()).hexdigest()}


def _in_fold(trials: list[dict], which: str | None, holdout: int = 0, templates=None) -> list[dict]:
    """which 쪽 풀이만. templates 를 안 주면 trials 의 유형 전체로 배정. 유형 모르는 풀이는 fit (고르는 데 못 씀)."""
    if which not in (None, *FOLDS):
        raise ValueError(f"fold 는 {FOLDS} 중 하나여야 합니다.")
    if not 0 <= holdout < FOLD_K:
        raise ValueError(f"holdout 은 0~{FOLD_K - 1} 입니다.")
    if which is None:
        return trials
    index = folds(templates if templates is not None else (t.get("template") for t in trials))
    return [t for t in trials if ("select" if index.get(t.get("template")) == holdout else "fit") == which]


def select_score(trials: list[dict], labels: list[str], templates, holdout: int = 0) -> dict:
    """diagnose 모양 풀이(dev)에서 select 유형만 후보별 성공 수. 초안 고르기용이지 판정이 아닙니다.
    templates = 초안을 만들 때 쓴 dev 유형 전체 (평가 실행이 일부 유형만 가져도 같은 배정을 쓰게, Codex 12/10 2번).
    단순 합계라 후보별 graded 가 다르면 그대로 비교하지 말 것. by_template 은 유형별 성공 수 (나중 파레토 고르기용)."""
    codes = [] if templates is None or isinstance(templates, str) else list(templates)  # iterator 도 한 번만 읽음
    if not any(codes):
        raise ValueError("초안을 만들 때 쓴 dev 유형 목록이 필요합니다 (평가 풀이로 다시 배정하지 않음).")
    selected = _in_fold(trials, "select", holdout, codes)
    out = {}
    for label in labels:
        mine = [t for t in selected if t["label"] == label and t["success"] is not None]
        by: dict[str, int] = {}
        for t in mine:
            by[t["template"]] = by.get(t["template"], 0) + bool(t["success"])
        out[label] = {"success": sum(by.values()), "graded": len(mine), "by_template": dict(sorted(by.items()))}
    return out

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


def _shareable(trials: list[dict]) -> list[dict]:
    """held 취급·요약만 보일 유형은 개선 입력(실패 근거·진단 집계)에 넣지 않습니다. 겹 배정은 거르기 전 dev 전체로."""
    return [t for t in trials if t.get("template") not in TREAT_AS_HELD | PUBLIC_ONLY]


def failure_digest(conn, grading_run_id: int, label: str, *, limit: int = 20, fold_: str | None = None,
                   holdout: int = 0) -> dict:
    """채점 실행 하나에서 후보(label)의 dev 실패 풀이를 모읍니다. 성공·held 풀이는 넣지 않습니다.
    fold_ 를 주면 그 쪽 유형만 (고칠 때는 fit)."""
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
            """SELECT t.trial_id, t.attempt, tp.code AS template, k.prompt, t.final_answer, t.run_outcome,
                      t.outcome_reason
               FROM sa_trial_grades g JOIN sa_trials t USING(trial_id)
               JOIN sa_experiment_candidates ec USING(experiment_candidate_id)
               JOIN sa_tasks k ON k.task_id=t.task_id JOIN sa_templates tp ON tp.template_id=k.template_id
               WHERE g.grading_run_id=%s AND ec.label=%s AND g.success IS FALSE AND tp.split='dev'
               ORDER BY t.trial_id""",
            (grading_run_id, label),
        ).fetchall()
        # 겹 배정은 실패 풀이가 아니라 그 채점 실행의 dev 유형 전체로 (draft_from_run 의 진단과 같은 배정)
        dev = [r["code"] for r in cur.execute(
            """SELECT DISTINCT tp.code FROM sa_trial_grades g JOIN sa_trials t USING(trial_id)
               JOIN sa_tasks k ON k.task_id=t.task_id JOIN sa_templates tp ON tp.template_id=k.template_id
               WHERE g.grading_run_id=%s AND tp.split='dev'""", (grading_run_id,)).fetchall()]
        trials = _shareable(_in_fold(trials, fold_, holdout, dev))[:limit]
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
                   price: Price | None = None, limit: int = 20, fold_: str | None = None, holdout: int = 0) -> dict:
    """채점 실행 하나에서 label 후보의 개선 초안. dev 문항만 읽습니다(fold_ 를 주면 그 쪽 유형만). 저장·등록하지
    않습니다 (사람 확인 뒤 등록).

    status: no_cause(dev 에서 label 이 진 짝이 없음) · prompt_side(원인 도구는 없고 도구로 설명 못 한 진 짝만 있음,
    모델 안 부름) · empty_proposal(원인 도구 설명 제안이 없음) · draft.
    prompt_side 칸 = label 이 진 짝 중 uncovered 를 진 쪽 실패 유형별로 센 것 (draft 여도 같이 둠, 사람 확인용)."""
    component = _component(conn, grading_run_id, label)
    loaded = diagnose.load_trials(conn, grading_run_id, split="dev")
    trials = _shareable(_in_fold(loaded, fold_, holdout))
    diag = diagnose.diagnose(trials, baseline=baseline, candidate=label)
    own = {t["name"] for t in component["tools"]}
    focus = {name: items for name, items in causes(diag, label).items() if name in own}
    side = [{"fail_type": f["fail_type"], "pairs": f["uncovered"], "same_calls": f["same_calls"]} for f in diag["fail_types"]
            if f["winner"] != label and f["uncovered"]]
    out = {"label": label, "fold": fold_meta((t.get("template") for t in loaded), fold_, holdout), "diagnosis": diag, "focus": sorted(focus), "prompt_side": side}
    if not focus:
        return {**out, "status": "prompt_side" if side else "no_cause"}
    digest = failure_digest(conn, grading_run_id, label, limit=limit, fold_=fold_, holdout=holdout)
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


def promote_from_run(conn, *, grading_run_id: int, label: str, baseline: str, fold_: str | None = None,
                     holdout: int = 0) -> dict:
    """채점 실행 하나(dev 만, fold_ 를 주면 그 쪽 유형만)에서 promote. 모델을 부르지 않고 저장·등록하지 않습니다."""
    component = _component(conn, grading_run_id, label)
    loaded = diagnose.load_trials(conn, grading_run_id, split="dev")
    diag = diagnose.diagnose(_shareable(_in_fold(loaded, fold_, holdout)), baseline=baseline, candidate=label)
    return {**promote(component, diag, label), "diagnosis": diag,
            "fold": fold_meta((t.get("template") for t in loaded), fold_, holdout)}


def _last_run(conn, experiment_id: int) -> int:
    """끝난 채점 실행 중 최신. 채점 도중인 실행을 쓰면 일부 풀이로만 고르게 됩니다."""
    # shortcut: 실험의 마지막 채점 실행을 씀. 다시 채점한 실행을 골라야 하면 최종 분석의 grading_run_id 로 바꿈
    row = conn.execute(
        """SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s AND finished_at IS NOT NULL
              AND purpose IN ('initial','regrade') ORDER BY finished_at DESC, grading_run_id DESC LIMIT 1""",
        (experiment_id,)).fetchone()
    if row is None:
        raise ValueError("끝난 채점 실행이 없습니다.")
    return row[0]


def _same_criteria_run(conn, experiment_id: int, like: int) -> int:
    """실험 전체를 채점한 끝난 실행 중 like 와 채점 기준(팩·채점기·판정기)이 같은 최신. 기준이 다르면 성공 수를 견줄 수 없습니다."""
    row = conn.execute(
        """SELECT r.grading_run_id FROM sa_grading_runs r JOIN sa_grading_runs b ON b.grading_run_id=%s
            WHERE r.experiment_id=%s AND r.finished_at IS NOT NULL AND r.purpose IN ('initial','regrade')
              AND (r.pack_version_id, r.grader_version, r.judge_settings) = (b.pack_version_id, b.grader_version, b.judge_settings)
              AND r.judge_model IS NOT DISTINCT FROM b.judge_model
              AND (r.upto_batch_no IS NULL
                   OR r.upto_batch_no >= (SELECT max(batch_no) FROM sa_trials WHERE experiment_id=r.experiment_id))
            ORDER BY r.finished_at DESC, r.grading_run_id DESC LIMIT 1""", (like, experiment_id)).fetchone()
    if row is None:
        raise ValueError("고치기 전과 같은 기준(팩·채점기·판정기 설정)으로 실험 전체를 채점한 실행이 없습니다.")
    return row[0]


def _select_trials(conn, experiment_id: int, basis: dict) -> tuple[list[dict], list[str]]:
    """(dev 실험의 select 유형 풀이, dev 유형 전체). basis = 초안을 만든 {grading_run_id, templates_sha}.
    그 뒤 재채점해도 초안이 본 채점을 그대로 쓰고, 유형 목록이 다르면 배정도 달라져 fit 이 섞이므로 거절."""
    run_id = basis["grading_run_id"]
    if conn.execute("SELECT 1 FROM sa_grading_runs WHERE grading_run_id=%s AND experiment_id=%s", (run_id, experiment_id)).fetchone() is None:
        raise ValueError("초안을 만든 채점 실행이 이 실험 것이 아닙니다.")
    loaded = diagnose.load_trials(conn, run_id, split="dev")
    codes = sorted({t["template"] for t in loaded if t.get("template")})
    if fold_meta(codes, None, 0)["templates_sha"] != basis["templates_sha"]:
        raise ValueError("초안을 만들 때와 dev 유형 목록이 다릅니다.")
    return _shareable(_in_fold(loaded, "select", 0, codes)), codes


def select_plan(conn, *, experiment_id: int, basis: dict) -> list[dict]:
    """초안을 고를 실험의 plan.tasks: dev 실험에서 돌린 문항 중 select 유형만 (같은 문항이라야 고치기 전과 비교됨)."""
    trials, _ = _select_trials(conn, experiment_id, basis)
    rows = conn.execute(
        """SELECT DISTINCT t.task_id FROM sa_trials t JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
            WHERE t.experiment_id=%s AND tp.split='dev' AND tp.code=ANY(%s) ORDER BY t.task_id""",
        (experiment_id, sorted({t["template"] for t in trials}))).fetchall()
    if not rows:
        raise ValueError("초안을 고를 select 문항이 없습니다.")
    return [{"task_id": task_id, "batch_no": 1} for (task_id,) in rows]


def select_result(conn, *, dev_experiment_id: int, experiment_id: int, sources: dict[int, int], basis: dict) -> dict:
    """고친 후보가 select 문항에서 고치기 전보다 나은지. sources = {고친 후보: 고치기 전 후보}. 모델 안 부름.

    고치기 전 성적은 dev 실험 것을 그대로 써 다시 돌리지 않습니다. 두 실험에서 모두 채점된 같은 문항·반복만 셉니다.
    실행한 때가 달라 생긴 흔들림은 두 실험에 다 있는 기준 후보의 성적(baseline)으로 사람이 봅니다."""
    before, codes = _select_trials(conn, dev_experiment_id, basis)
    run_id = _same_criteria_run(conn, experiment_id, basis["grading_run_id"])
    after = _in_fold(diagnose.load_trials(conn, run_id, split="dev"), "select", 0, codes)
    ids = {}
    for eid in (dev_experiment_id, experiment_id):
        ids[eid] = conn.execute("SELECT candidate_id, label, role FROM sa_experiment_candidates WHERE experiment_id=%s",
                                (eid,)).fetchall()
    label = {eid: {cid: name for cid, name, _ in rows} for eid, rows in ids.items()}
    base = next(cid for cid, _, role in ids[experiment_id] if role == "baseline")

    def row(new: int, old: int) -> dict:
        def graded(trials, eid, cid):
            mine = [t for t in trials if t["label"] == label[eid][cid] and t["success"] is not None]
            out = {(t["task_id"], t["rep"]): t for t in mine}
            if len(out) != len(mine):   # 어느 것을 셀지 순서에 맡기지 않음
                raise ValueError("같은 문항·반복의 채점 결과가 둘 이상입니다.")
            return out
        a, b = graded(before, dev_experiment_id, old), graded(after, experiment_id, new)
        both = a.keys() & b.keys()
        was, now = (next(iter(select_score([side[k] for k in both], [name], codes).values()))
                    for side, name in ((a, label[dev_experiment_id][old]), (b, label[experiment_id][new])))
        return {"candidate_id": new, "source_id": old, "pairs": len(both), "unpaired": len(a.keys() ^ b.keys()),
                "before": was["success"], "after": now["success"],
                "by_template": {t: [n, now["by_template"][t]] for t, n in was["by_template"].items()}}

    rows = [row(new, old) for new, old in sources.items()]
    return {"grading_runs": {"before": basis["grading_run_id"], "after": run_id}, "baseline": row(base, base), "drafts": [{**r, "passed": r["after"] > r["before"]} for r in rows]}


def drafts_for_experiment(conn, model, *, experiment_id: int, provider: str, model_name: str,
                          price: Price | None = None) -> list[dict]:
    """오케스트레이터 Backend.drafts 본체. 비교 후보마다 기준선(promote, tool_search 만)·설명 초안(describe).
    둘 다 dev 의 fit 유형만 보고 만듭니다 (select 유형은 초안 고르기용으로 남김).

    status 가 draft 가 아닌 것도 그대로 돌려줌(사람이 왜 없는지 보게). 저장·등록하지 않습니다."""
    with conn.cursor() as cur:
        rows = cur.execute("SELECT label, candidate_id, role FROM sa_experiment_candidates WHERE experiment_id=%s "
                           "ORDER BY label", (experiment_id,)).fetchall()
    run = _last_run(conn, experiment_id)
    base = next(label for label, _, role in rows if role == "baseline")
    out = []
    for label, cid, role in rows:
        if role != "candidate" or _component(conn, run, label).get("kind") not in EDITABLE_KINDS:
            continue
        head = {"source_id": cid, "label": label, "grading_run_id": run}
        if _component(conn, run, label)["kind"] == "tool_search":
            r = promote_from_run(conn, grading_run_id=run, label=label, baseline=base, fold_="fit")
            out.append({**head, "method": "promote", "status": r["status"], "focus": r["focus"], "fold": r["fold"],
                        "component_spec": r.get("draft"), "reason": "검색에 안 보인 원인 도구를 처음부터 보이게"})
        r = draft_from_run(conn, model, grading_run_id=run, label=label, baseline=base, provider=provider,
                           model_name=model_name, price=price, fold_="fit")
        out.append({**head, "method": "describe", "status": r["status"], "focus": r["focus"], "fold": r["fold"],
                    "prompt_side": r["prompt_side"], "component_spec": r.get("draft"), "leaked_keys": r.get("leaked_keys", {}),
                    "reason": r.get("proposal", {}).get("reason", "")})
    return out
