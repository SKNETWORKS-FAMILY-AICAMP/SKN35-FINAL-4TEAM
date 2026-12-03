"""① 진단·개선(GEPA) 1단계: 실제 엔진·채점 기록(near_miss 골든)으로 실패 요약 → 설명만 고친 후보 초안."""

import json

import psycopg
import pytest
from test_eng_pilot import DEV, GOLDEN, calls, create_experiment, run_experiment
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.common.llm import FakeModel, Reply
from slotagent.engine.write_proxy import BUILTIN_NAMES
from slotagent.orchestrator import improve


def near_miss(template):
    return next(g for g in GOLDEN if (g["template"], g["kind"]) == (template, "near_miss"))


@pytest.fixture(scope="module")
def failed_run(engine_db, pack_id):
    goldens = [near_miss(t) for t in DEV[:3]]
    names = {s["name"] for g in goldens for s in calls(g)} - BUILTIN_NAMES
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp = create_experiment(conn, pack_id, goldens, names)
    return run_experiment(engine_db, exp, goldens), goldens


def test_digest_has_failures_without_expected_values(engine_db, failed_run):
    run_id, goldens = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        digest = improve.failure_digest(conn, run_id, "A")
    assert len(digest["failures"]) == len(goldens)
    assert all(f["failed_conditions"] for f in digest["failures"])
    assert all(set(c) == {"kind", "key", "found"} for f in digest["failures"] for c in f["failed_conditions"])
    assert all("outcome_reason" in f for f in digest["failures"])
    assert "expected" not in json.dumps(digest, ensure_ascii=False)  # dev 정답이 모델에 가지 않음
    assert {t["name"] for t in digest["tools"]} >= names_used(goldens)


def test_held_trials_are_not_read(engine_db, failed_run):
    run_id, goldens = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        template = goldens[0]["template"]
        conn.execute("SET session_replication_role = replica")  # 임시 DB 에서만: 잠긴 팩 트리거를 이 연결에서 끔
        conn.execute("UPDATE sa_templates SET split='held' WHERE code=%s", (template,))
        try:
            digest = improve.failure_digest(conn, run_id, "A")
        finally:
            conn.execute("UPDATE sa_templates SET split='dev' WHERE code=%s", (template,))
    assert len(digest["failures"]) == len(goldens) - 1


def names_used(goldens):
    return {s["name"] for g in goldens for s in calls(g)} - BUILTIN_NAMES


def test_propose_and_apply_only_change_descriptions(engine_db, failed_run):
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        digest = improve.failure_digest(conn, run_id, "A")
        component = conn.execute(
            """SELECT c.component_spec FROM sa_candidates c JOIN sa_experiment_candidates ec USING(candidate_id)
               JOIN sa_grading_runs r ON r.experiment_id=ec.experiment_id
               WHERE r.grading_run_id=%s AND ec.label='A'""", (run_id,)).fetchone()[0]
    name = component["tools"][0]["name"]
    text = json.dumps({"descriptions": {name: "  종료 시각 기준으로 정렬해 확인하세요.  "}, "reason": "정렬 기준"})
    model = FakeModel([Reply(text=text, in_tokens=1, out_tokens=1)])
    proposal = improve.propose(model, provider="openai", model_name="m", digest=digest)
    draft = improve.apply_proposal(component, proposal["descriptions"])
    assert draft["tools"][0]["description"] == "종료 시각 기준으로 정렬해 확인하세요."
    for before, after in zip(component["tools"], draft["tools"], strict=True):
        assert {k: v for k, v in before.items() if k != "description"} == {k: v for k, v in after.items()
                                                                          if k != "description"}
    assert component["tools"][0]["description"] != draft["tools"][0]["description"]  # 원본 그대로
    assert "dev" not in json.dumps(model.requests[0]["messages"][0], ensure_ascii=False)


@pytest.mark.parametrize("text", ["설명 아님", "[]", '{"descriptions": []}'])
def test_bad_model_reply_is_empty_proposal(text):
    model = FakeModel([Reply(text=text, in_tokens=1, out_tokens=1)])
    out = improve.propose(model, provider="openai", model_name="m", digest={})
    assert out == {"descriptions": {}, "reason": "", "raw": text}  # 원문은 사람이 볼 수 있게 남김


def test_single_fenced_reply_is_read():
    text = '```json\n{"descriptions": {"list_issues": "이슈 조회"}, "reason": "r"}\n```'
    model = FakeModel([Reply(text=text, in_tokens=1, out_tokens=1)])
    out = improve.propose(model, provider="openai", model_name="m", digest={})
    assert out["descriptions"] == {"list_issues": "이슈 조회"} and out["reason"] == "r"


COMPONENT = {"schema_version": 1, "kind": "tool_bundle", "service": "github", "access": "read",
             "tools": [{"name": "list_issues", "description": "이슈 조회", "parameters": {"type": "object"}}]}


@pytest.mark.parametrize("descriptions", [{}, {"other": "x"}, {"list_issues": ""}, {"list_issues": 3},
                                          {"list_issues": "x" * 1001}])
def test_apply_rejects_bad_proposals(descriptions):
    with pytest.raises(ValueError):
        improve.apply_proposal(COMPONENT, descriptions)


def test_apply_rejects_other_component_kinds():
    with pytest.raises(ValueError):
        improve.apply_proposal({**COMPONENT, "kind": "custom_tool"}, {"list_issues": "x"})


def test_two_fences_with_different_languages_is_empty_proposal():
    text = '```json\n{"descriptions": {"list_issues": "a"}}\n```\n```JSON\n{"descriptions": {"list_issues": "b"}}\n```'
    model = FakeModel([Reply(text=text, in_tokens=1, out_tokens=1)])
    assert improve.propose(model, provider="openai", model_name="m", digest={})["descriptions"] == {}


def test_digest_reads_only_the_graded_attempt(engine_db, failed_run):
    # 이전 attempt 의 부분 기록이 실패 요약에 섞이면 안 됩니다 (Codex F1). 임시 DB 에서만 트리거를 끄고 넣습니다.
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        conn.execute("SET session_replication_role = replica")
        trial = conn.execute(
            """SELECT t.trial_id FROM sa_trial_grades g JOIN sa_trials t USING(trial_id)
               JOIN sa_experiment_candidates ec USING(experiment_candidate_id)
               WHERE g.grading_run_id=%s AND ec.label='A' AND g.success IS FALSE LIMIT 1""", (run_id,)).fetchone()[0]
        conn.execute(
            """INSERT INTO sa_spans(trial_id, attempt, seq, kind, name, started_at, duration_sec, tool_args, tool_result)
               SELECT trial_id, attempt + 100, seq, kind, 'OLD_ATTEMPT', started_at, duration_sec, tool_args, 'OLD_RESULT'
               FROM sa_spans WHERE trial_id=%s AND kind='tool' LIMIT 1""", (trial,))
        try:
            digest = improve.failure_digest(conn, run_id, "A")
        finally:
            conn.execute("DELETE FROM sa_spans WHERE trial_id=%s AND name='OLD_ATTEMPT'", (trial,))
    assert "OLD_ATTEMPT" not in json.dumps(digest, ensure_ascii=False)


# ---- draft_from_run: dev 갈림 진단 → 원인 도구만 → 초안 ------------------------------------------
def component_of(conn, run_id, label="A"):
    return conn.execute(
        """SELECT c.component_spec FROM sa_candidates c JOIN sa_experiment_candidates ec USING(candidate_id)
           JOIN sa_grading_runs r ON r.experiment_id=ec.experiment_id
           WHERE r.grading_run_id=%s AND ec.label=%s""", (run_id, label)).fetchone()[0]


def test_causes_keep_only_tools_the_winner_used():
    diag = {"tools": [
        {"tool": "q", "reasons": [{"code": "not_found_by_search", "winner": "A", "count": 2, "tasks": ["T"]},
                                  {"code": "error_in_loser", "winner": "A", "count": 1, "tasks": ["T"]}]},
        {"tool": "z", "reasons": [{"code": "extra_in_loser", "winner": "A", "count": 3, "tasks": ["T"]}]},
        {"tool": "w", "reasons": [{"code": "not_called", "winner": "B", "count": 1, "tasks": ["U"]}]},
    ]}
    assert improve.causes(diag, "B") == {"q": [{"code": "not_found_by_search", "count": 2}]}
    assert improve.causes(diag, "A") == {"w": [{"code": "not_called", "count": 1}]}


def test_draft_without_divergence_is_no_cause(engine_db, failed_run):
    """같은 대본이라 A·B 가 같음 → 모델을 부르지 않고 no_cause."""
    run_id, _ = failed_run
    model = FakeModel([])
    with psycopg.connect(engine_db, autocommit=True) as conn:
        out = improve.draft_from_run(conn, model, grading_run_id=run_id, label="B", baseline="A",
                                     provider="openai", model_name="m")
    assert (out["status"], out["focus"], out["diagnosis"]["diverging"]) == ("no_cause", [], 0)
    assert model.requests == []


def test_draft_fixes_only_cause_tools(engine_db, failed_run, monkeypatch):
    """A 가 진 짝: B 만 쓴 도구(A 묶음 안)가 원인. 원인 아닌 도구 제안은 버리고, 진단은 모델 입력에 들어감."""
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        component = component_of(conn, run_id)
        tool = component["tools"][0]["name"]
        seen = {}

        def fake_load(conn_, run, *, split=None):
            seen["split"] = split
            return [{"label": "A", "task": "T1", "rep": 0, "success": False, "deferred": [], "calls": []},
                     {"label": "B", "task": "T1", "rep": 0, "success": True, "deferred": [],
                      "calls": [{"name": tool, "error": False, "found": None},
                                {"name": "not_in_bundle", "error": False, "found": None}]}]

        monkeypatch.setattr(improve.diagnose, "load_trials", fake_load)
        text = json.dumps({"descriptions": {tool: "이럴 때 부르세요.", "other": "x"}, "reason": "r"})
        model = FakeModel([Reply(text=text, in_tokens=1, out_tokens=1)])
        out = improve.draft_from_run(conn, model, grading_run_id=run_id, label="A", baseline="B",
                                     provider="openai", model_name="m")
    assert seen["split"] == "dev"
    assert (out["status"], out["focus"], out["proposal"]["dropped"]) == ("draft", [tool], ["other"])
    assert [t["description"] for t in out["draft"]["tools"] if t["name"] == tool] == ["이럴 때 부르세요."]
    sent = json.loads(model.requests[0]["messages"][1]["content"])
    assert sent["diagnosis"] == [{"tool": tool, "reasons": [{"code": "not_called", "count": 1}]}]


def test_draft_warns_new_failed_condition_keys(engine_db, failed_run, monkeypatch):
    """새 설명에 실패 조건 key 가 새로 나타나면 경고로 남김 (막지 않음). 원래 설명에 있던 key 는 경고 안 함."""
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        component = component_of(conn, run_id)
        tool = component["tools"][0]["name"]
        key = next(c["key"] for f in improve.failure_digest(conn, run_id, "A")["failures"]
                   for c in f["failed_conditions"] if c["key"] and c["key"] not in component["tools"][0]["description"])
        monkeypatch.setattr(improve.diagnose, "load_trials", lambda *_a, **_k: [
            {"label": "A", "task": "T1", "rep": 0, "success": False, "deferred": [], "calls": []},
            {"label": "B", "task": "T1", "rep": 0, "success": True, "deferred": [],
             "calls": [{"name": tool, "error": False, "found": None}]}])
        model = FakeModel([Reply(text=json.dumps({"descriptions": {tool: f"{key} 를 세어 답하세요."}}),
                                 in_tokens=1, out_tokens=1)])
        out = improve.draft_from_run(conn, model, grading_run_id=run_id, label="A", baseline="B",
                                     provider="openai", model_name="m")
    assert out["status"] == "draft" and out["leaked_keys"] == {tool: [key]}
    assert "채점 규칙은 설명에 넣지 마라" in model.requests[0]["messages"][0]["content"]
    assert improve.leaked_keys({"failures": [{"failed_conditions": [{"key": "status"}]}]},
                               {"tools": [{"name": "t", "description": "status 를 돌려줌"}]},
                               {"t": "status 와 목록"}) == {"t": []}


def test_draft_with_only_non_cause_proposals_is_empty(engine_db, failed_run, monkeypatch):
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        tool = component_of(conn, run_id)["tools"][0]["name"]
        monkeypatch.setattr(improve.diagnose, "load_trials", lambda *_a, **_k: [
            {"label": "A", "task": "T1", "rep": 0, "success": False, "deferred": [], "calls": []},
            {"label": "B", "task": "T1", "rep": 0, "success": True, "deferred": [],
             "calls": [{"name": tool, "error": False, "found": None}]}])
        model = FakeModel([Reply(text='{"descriptions": {"other": "x"}}', in_tokens=1, out_tokens=1)])
        out = improve.draft_from_run(conn, model, grading_run_id=run_id, label="A", baseline="B",
                                     provider="openai", model_name="m")
    assert out["status"] == "empty_proposal" and "draft" not in out and out["proposal"]["dropped"] == ["other"]


def test_apply_accepts_tool_search_component():
    comp = {**COMPONENT, "kind": "tool_search", "search": {"method": "bm25", "top_k": 5}}
    draft = improve.apply_proposal(comp, {"list_issues": "검색어: 이슈 목록"})
    assert draft["search"] == comp["search"] and draft["tools"][0]["description"] == "검색어: 이슈 목록"


def test_not_searched_reaches_prompt_as_cause(engine_db, failed_run, monkeypatch):
    """진 쪽이 검색을 한 번도 안 한 검색 대상 도구 → not_searched 로 모델에 가고, 프롬프트가 그 코드를 설명함."""
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        tool = component_of(conn, run_id)["tools"][0]["name"]
        monkeypatch.setattr(improve.diagnose, "load_trials", lambda *_a, **_k: [
            {"label": "A", "task": "T1", "rep": 0, "success": False, "deferred": [tool],
             "calls": [{"name": "other", "error": False, "found": None}]},
            {"label": "B", "task": "T1", "rep": 0, "success": True, "deferred": [],
             "calls": [{"name": tool, "error": False, "found": None}]}])
        model = FakeModel([Reply(text=json.dumps({"descriptions": {tool: "검색할 낱말: 이슈"}}), in_tokens=1, out_tokens=1)])
        out = improve.draft_from_run(conn, model, grading_run_id=run_id, label="A", baseline="B",
                                     provider="openai", model_name="m")
    assert (out["status"], out["focus"]) == ("draft", [tool])
    system, user = model.requests[0]["messages"][0]["content"], model.requests[0]["messages"][1]["content"]
    assert json.loads(user)["diagnosis"] == [{"tool": tool, "reasons": [{"code": "not_searched", "count": 1}]}]
    assert "not_searched" in system and "원인 확정이 아니다" in system


SEARCH_COMP = {"schema_version": 1, "kind": "tool_search", "service": "github", "access": "read",
               "search": {"method": "bm25", "top_k": 2, "always_loaded": ["a"]},
               "tools": [{"name": n, "description": n, "parameters": {"type": "object"}} for n in ("a", "b", "c", "d")]}


def diag_of(*rows):
    return {"tools": [{"tool": t, "reasons": [{"code": c, "winner": "A", "count": 1, "tasks": ["T"]}]} for t, c in rows]}


def test_promote_loads_only_tools_hidden_from_loser():
    """안 보였던 원인 도구(b·c)만 올림. 보였는데 안 부른 것(d)·이미 올린 것(a)·없는 도구는 그대로. 설명은 안 바꿈."""
    diag = diag_of(("b", "not_found_by_search"), ("c", "not_searched"), ("d", "found_not_called"),
                   ("a", "not_searched"), ("zz", "not_searched"))
    out = improve.promote(SEARCH_COMP, diag, "B")
    assert (out["status"], out["focus"]) == ("draft", ["b", "c"])
    assert out["draft"]["search"] == {"method": "bm25", "top_k": 2, "always_loaded": ["a", "b", "c"]}
    assert out["draft"]["tools"] == SEARCH_COMP["tools"] and SEARCH_COMP["search"]["always_loaded"] == ["a"]


def test_promote_statuses():
    assert improve.promote(SEARCH_COMP, diag_of(("d", "found_not_called")), "B")["status"] == "no_cause"
    assert improve.promote(SEARCH_COMP, diag_of(("b", "not_searched")), "A")["status"] == "no_cause"  # A 가 이긴 쪽
    hidden = diag_of(("b", "not_searched"), ("c", "not_searched"), ("d", "not_found_by_search"))
    assert improve.promote(SEARCH_COMP, hidden, "B") == {"label": "B", "focus": ["b", "c", "d"], "status": "all_loaded"}
    with pytest.raises(ValueError):
        improve.promote(COMPONENT, hidden, "B")


def test_promote_from_run_reads_dev_only(engine_db, failed_run, monkeypatch):
    run_id, _ = failed_run
    seen = {}

    def fake_load(conn_, run, *, split=None):
        seen["split"] = split
        return []

    monkeypatch.setattr(improve.diagnose, "load_trials", fake_load)
    with psycopg.connect(engine_db, autocommit=True) as conn:
        with pytest.raises(ValueError):  # 실험의 A 는 tool_bundle 이라 올릴 수 없음
            improve.promote_from_run(conn, grading_run_id=run_id, label="A", baseline="B")
    assert seen == {"split": "dev"}


def test_drafts_for_experiment_lists_each_compared_candidate(engine_db, failed_run):
    """같은 대본이라 갈림 없음 → 비교 후보(B)마다 describe 가 no_cause, 모델 안 부름. 기준(A)은 안 고침."""
    run_id, _ = failed_run
    model = FakeModel([])
    with psycopg.connect(engine_db, autocommit=True) as conn:
        eid = conn.execute("SELECT experiment_id FROM sa_grading_runs WHERE grading_run_id=%s", (run_id,)).fetchone()[0]
        out = improve.drafts_for_experiment(conn, model, experiment_id=eid, provider="openai", model_name="m")
    assert [(d["label"], d["method"], d["status"], d["component_spec"]) for d in out] == [
        ("B", "describe", "no_cause", None)]
    assert model.requests == []
