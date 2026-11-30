"""① 진단·개선(GEPA) 1단계: 실제 엔진·채점 기록(near_miss 골든)으로 실패 요약 → 설명만 고친 후보 초안."""

import json

import psycopg
import pytest
from test_eng_pilot import GOLDEN, SERVED, calls, create_experiment, run_experiment
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.common.llm import FakeModel, Reply
from slotagent.engine.write_proxy import BUILTIN_NAMES
from slotagent.orchestrator import improve


def near_miss(template):
    return next(g for g in GOLDEN if (g["template"], g["kind"]) == (template, "near_miss"))


@pytest.fixture(scope="module")
def failed_run(engine_db, pack_id):
    goldens = [near_miss(t) for t in SERVED[:3]]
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
