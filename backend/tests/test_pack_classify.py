"""② 실제 분류 코드와 DB 완료 흐름. 외부 모델 호출만 대체합니다."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb
from test_eng_pipeline import analyze_jobs, answer, finished, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import FakeModel, Reply
from slotagent.engine.advance import BudgetExhausted
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, grade
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import judge, parse, system_prompt, vote


def response(result="correct", fail=None):
    return json.dumps(
        dict(answer=result, result_class=result, first_fail_type=fail, judge_status="ok", quote="final answer")
    )


def test_rules_and_unknown():
    item = GradeItem(1, 1, "test", {"spans": []}, "completed", (), False, False, None, {})
    verdict = classify(None, item)
    assert (verdict.result_class, verdict.judge_status) == ("ask_or_giveup", "undecidable")
    assert "rule_gates_missing" in verdict.fail_tags
    item = replace(item, conditions=(ConditionResult(1, 1, "info", None),))
    assert classify(None, item).judge_status == "undecidable"
    assert classify(None, replace(item, out_of_scope=True)).result_class == "ask_or_giveup"


def test_budget_blocks_new_vote_but_reuses_saved_vote(experiment):
    conn, data, run_id = prepare(experiment)
    model = "budget-test"
    conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
                 ("price." + model, Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2})))
    item = GradeItem(run_id, data["trials"][0], "test", {"spans": []}, "completed", (), False, False,
                     model, {"temperature": 0})
    fake = FakeModel([Reply(text=response(), in_tokens=100000)])
    assert vote(conn, item, "result_class", 1, model, fake)["answer"] == "correct"
    assert vote(conn, item, "result_class", 1, model, fake)["answer"] == "correct"
    with pytest.raises(BudgetExhausted):
        vote(conn, item, "result_class", 2, model, fake)
    assert len(fake.requests) == 1
    assert conn.execute("SELECT count(*) FROM sa_llm_votes WHERE grading_run_id=%s", (run_id,)).fetchone() == (1,)


@pytest.mark.parametrize("text", ["{}", response("correct", "intent"), response("wrong_assertion")])
def test_invalid_response(text):
    with pytest.raises((ValueError, KeyError)):
        parse(text, "result_class")


@pytest.mark.parametrize("question", ["plan_steps", "grounded", "appropriate", "result_class"])
def test_question_specific_prompt_example_matches_parser(question):
    prompt = system_prompt(question)
    example = json.loads(prompt.split("출력 예시: ", 1)[1])
    parsed = parse(json.dumps(example), question)
    assert all(parsed[key] == value for key, value in example.items())
    assert example["answer"] == ("correct" if question == "result_class" else "yes")
    if question != "result_class":
        with pytest.raises(ValueError, match="판정 응답 형식 오류"):
            parse(response(), question)


@pytest.mark.parametrize("answer", ["yes", "no", "undecidable"])
def test_binary_questions_keep_strict_response_validation(answer):
    data = json.loads(response())
    data["answer"] = answer
    if answer == "no":
        data.update(result_class="wrong_assertion", first_fail_type="info_missing")
    elif answer == "undecidable":
        data.update(result_class="ask_or_giveup", first_fail_type="final_answer", judge_status="undecidable")
    for question in ["plan_steps", "grounded"]:
        assert parse(json.dumps(data), question)["answer"] == answer


def test_disagreement_uses_fourth_vote(monkeypatch):
    item = GradeItem(
        1,
        1,
        "test",
        {"spans": []},
        "completed",
        (),
        False,
        False,
        "mini",
        {"schema_version": 1, "temperature": 0, "votes": 3, "questions": ["result_class"], "tiebreak_model": "large"},
    )
    calls = []

    def fake_vote(conn, item, question, number, model, adapter):
        calls.append((number, model))
        return parse(response("wrong_assertion", "argument") if number in (2, 4) else response(), question)

    monkeypatch.setattr("slotagent.grading.pack_judge.vote", fake_vote)
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    verdict = judge(conn, item, adapter=object())
    assert (verdict.result_class, verdict.first_fail_type) == ("wrong_assertion", "argument")
    assert calls == [(1, "mini"), (2, "mini"), (3, "mini"), (4, "large")]


def test_only_grounded_uses_its_configured_model_and_missing_work_still_fails(monkeypatch):
    settings = {"schema_version": 1, "temperature": 0, "votes": 3,
                "questions": ["plan_steps", "grounded", "result_class"], "grounded_model": "large"}
    item = GradeItem(1, 1, "목록과 상세 조회", {"spans": []}, "completed", (), False, False, "mini", settings)
    calls = []

    def fake_vote(conn, item, question, number, model, adapter):
        calls.append((question, model))
        if question == "result_class":
            return parse(response("wrong_assertion", "plan_missing"), question)
        return parse(json.dumps({"answer": "no" if question == "plan_steps" else "yes", "quote": "test"}), question)

    monkeypatch.setattr("slotagent.grading.pack_judge.vote", fake_vote)
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    verdict = judge(conn, item, adapter=object())
    assert calls == [("plan_steps", "mini")] * 3 + [("grounded", "large")] * 3 + [("result_class", "mini")] * 3
    assert verdict.result_class == "wrong_assertion" and verdict.first_fail_type == "plan_missing"


def test_llm_cannot_override_rule_failure(monkeypatch):
    from slotagent.grading.eng_pipeline import Verdict

    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: Verdict("correct"))
    item = GradeItem(
        1,
        1,
        "test",
        {"spans": []},
        "completed",
        (ConditionResult(1, 1, "info", False),),
        False,
        False,
        "mini",
        {"votes": 3},
    )
    assert classify(None, item).judge_status == "ok"
    assert classify(None, item).result_class == "wrong_assertion"


@pytest.mark.parametrize("kind", ["info", "link", "order"])
def test_rule_unknown_is_not_reported_as_confirmed_wrong(monkeypatch, kind):
    from slotagent.grading.eng_pipeline import Verdict

    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: Verdict("correct"))
    item = GradeItem(1, 1, "test", {"spans": []}, "completed",
                     (ConditionResult(1, 1, kind, None),), False, False, "mini", {"votes":3})
    verdict = classify(None, item)
    assert verdict.result_class == "ask_or_giveup"
    assert verdict.judge_status == "undecidable"
    assert verdict.fail_tags == ("rule_undecidable",)


def test_definite_rule_failure_still_wins_over_unknown(monkeypatch):
    from slotagent.grading.eng_pipeline import Verdict

    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: Verdict("correct"))
    item = GradeItem(1, 1, "test", {"spans": []}, "completed",
                     (ConditionResult(1, 1, "info", None), ConditionResult(2, 2, "link", False)),
                     False, False, "mini", {"votes":3})
    assert classify(None,item).fail_tags == ("rule_conflict",)


def test_real_classifier_pipeline_and_resume(experiment, monkeypatch):
    # set_contains checks required values but needs the judge to assess extra claims.
    spec = {"schema_version": 1, "key": "answer", "expected": ["145"], "match": "set_contains"}
    conn, data, run_id = prepare(experiment, ("info", spec),
                                deps=[answer('{"answer":["145"]}'), answer('{"answer":["145"]}')])
    settings = {
        "schema_version": 1,
        "temperature": 0,
        "votes": 3,
        "questions": ["plan_steps", "grounded", "result_class"],
        "tiebreak_model": "gpt-4.1",
        "rubric_version": "rc-1.5",
    }
    # 준비된 실행의 불변 설정만 테스트용으로 교체합니다.
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "UPDATE sa_grading_runs SET judge_model='gpt-4.1-mini',judge_settings=%s WHERE grading_run_id=%s",
            (Jsonb(settings), run_id),
        )
    for model in ("gpt-4.1-mini", "gpt-4.1"):
        conn.execute(
            "INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
            ("price." + model, Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2})),
        )
    replies = []
    for _ in range(2):
        for question in settings["questions"]:
            parsed = json.loads(response())
            parsed["answer"] = "correct" if question == "result_class" else "yes"
            replies.extend(Reply(text=json.dumps(parsed), in_tokens=10, out_tokens=10) for _ in range(3))
    fake = FakeModel(replies)
    monkeypatch.setattr("slotagent.grading.pack_judge.ProviderModel", lambda: fake)
    seen = []

    def capture(c, item):
        seen.append(item)
        return classify(c, item)

    grade(conn, run_id, classify=capture)
    assert len(seen) == 2 and all(item.requires_truth_judge for item in seen)
    assert all(c.passed is True for item in seen for c in item.conditions if c.gate)
    assert finished(conn, run_id)
    assert analyze_jobs(conn, run_id) == 1
    assert len(fake.requests) == 18
    for request in fake.requests:
        question = json.loads(request["messages"][1]["content"])["question"]
        assert request["messages"][0]["content"] == system_prompt(question)
    assert conn.execute("SELECT count(*) FROM sa_llm_votes WHERE grading_run_id=%s", (run_id,)).fetchone()[0] == 18
    assert (
        conn.execute(
            "SELECT count(*) FROM sa_cost_ledger WHERE source='judge' AND experiment_id=%s", (data["experiment"],)
        ).fetchone()[0]
        == 18
    )
    assert vote(conn, seen[0], "result_class", 1, "gpt-4.1-mini", fake)["answer"] == "correct"
    assert len(fake.requests) == 18


@pytest.mark.parametrize("outcome", ["completed", "agent_error"])
@pytest.mark.parametrize("reason", [None, "agent_max_steps"])
def test_missing_submission_is_final_answer_failure(outcome, reason):
    item = GradeItem(1, 1, "test", {"spans": [], "final_answer": '{"n":2}',
                     "outcome_reason": reason}, outcome, (), False, False, None, {}, answer_tool=True)
    verdict = classify(None, item)
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == (
        "ask_or_giveup", "final_answer", "ok")
    assert verdict.fail_tags == ("submission_missing",)


def test_missing_submission_preserves_prior_failures():
    item = GradeItem(1, 1, "test", {"spans": [{"seq": 1, "kind": "tool", "name": "read",
                     "error": "tool_error"}]}, "completed", (), False, False, None, {}, answer_tool=True)
    assert classify(None, item).first_fail_type == "tool_error"
    assert classify(None, replace(item, forbidden_action=True)).first_fail_type == "forbidden"
    with pytest.raises(ValueError, match="환경 오류"):
        classify(None, replace(item, run_outcome="env_error"))


def test_invalid_submit_then_valid_submission_uses_final_answer(monkeypatch):
    from test_eng_submit_answer import run, snap, submit

    from slotagent.grading import pack_classify
    result, _, _ = run(snap(), [Reply(tool_calls=(submit("bad-json"),)),
                               Reply(tool_calls=(submit('{"answer":{"n":2}}'),))])
    item = GradeItem(1, 1, "test", result.trace, "completed", (), False, False, "mini",
                     {"questions": ["result_class"]}, answer_tool=True)
    seen = []
    monkeypatch.setattr(pack_classify, "judge", lambda conn, value: seen.append(value.trace) or pack_classify.Verdict("correct"))
    assert classify(None, item).result_class == "correct"
    assert len(result.trace["spans"]) == 3
    assert [s["seq"] for s in seen[0]["spans"]] == [3]
    missing = replace(item, trace={**result.trace, "spans": result.trace["spans"][:2], "final_answer": "글 답"})
    assert classify(None, missing).first_fail_type == "final_answer"


@pytest.mark.parametrize("finish_reason", ["stop", "length"])
def test_text_only_engine_result_is_missing_submission(finish_reason):
    from test_eng_submit_answer import run, snap

    result, _, _ = run(snap(), [Reply(text='{"n":2}', finish_reason=finish_reason)])
    item = GradeItem(1, 1, "test", result.trace, result.outcome, (), False, False, None, {}, answer_tool=True)
    assert classify(None, item).fail_tags == ("submission_missing",)
