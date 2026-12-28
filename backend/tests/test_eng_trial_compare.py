"""① 성공·실패 나란히 보기 API: 무엇을 거절하고 무엇을 안 내보내는지. 실제 임시 DB 에서 실행 → 규칙 채점 → HTTP 조회."""

import pytest
from test_eng_api import client as client
from test_eng_api import draft as draft
from test_eng_api import ok, refused
from test_eng_api import owner as owner
from test_eng_explain import new_run
from test_eng_pipeline import answer, by_rules, info, prepare
from test_eng_trial_explain import PUBLIC, analyze, set_split, unlocked
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api import eng_trial_explain
from slotagent.api.eng_trial_explain import NOTICE, PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.common import session
from slotagent.common.llm import ToolCall
from slotagent.grading.eng_pipeline import Verdict, grade

EXPECTED, WRONG, ARG = "SECRET-EXPECTED-71", "WRONG-ANSWER-42", "SECRET-REPO-93"
CALL = ToolCall("c", "list_issues", f'{{"owner":"acme","repo":"{ARG}","state":"open"}}')
USES = ("uses", {"schema_version": 1, "call": {"tool": "list_issues"}})
SECRETS = (EXPECTED, WRONG, ARG)


@pytest.fixture
def ran(experiment):
    """실행만 끝난 dev 문항의 두 시행. (conn, 실험, 성공할 시행, 실패할 시행, 채점 실행)"""
    conn, data, run_id = prepare(experiment, info(EXPECTED), USES,
                                 deps=[answer(f'{{"answer":"{WRONG}"}}'), answer(f'{{"answer":"{EXPECTED}"}}', CALL)])
    set_split(conn, "dev")
    bad, good = data["trials"]
    return conn, data["experiment"], good, bad, run_id


@pytest.fixture
def pair(ran):
    grade(ran[0], ran[4], classify=by_rules)
    return ran


def path(exp, good, bad, query=""):
    return f"/api/experiments/{exp}/trials/compare?passed_trial_id={good}&failed_trial_id={bad}{query}"


def names(conn, trial):
    return conn.execute("""SELECT tp.code, k.code FROM sa_trials t JOIN sa_tasks k USING (task_id)
                             JOIN sa_templates tp USING (template_id) WHERE t.trial_id=%s""", (trial,)).fetchone()


def refuses(response, *hidden):
    """거절 응답에는 오류 코드와 정해 둔 문구만. 정답·인자·문항 코드가 없음."""
    refused(response, 422, "invalid_spec")
    assert set(response.json()) == {"code", "message"}
    assert not [word for word in (*SECRETS, *hidden) if word in response.text]
    return response.json()["message"]


def test_dev_pair_shows_split_conditions_and_items(pair, client):
    conn, exp, good, bad, run_id = pair
    r = ok(client.get(path(exp, good, bad)), "trial_compare_response")
    assert (r["view"], r["passed_trial_id"], r["failed_trial_id"], r["grading_run_id"]) == ("full", good, bad, run_id)
    assert (r["template_code"], r["task_code"]) == names(conn, good)
    said, used = r["splits"]
    assert (said["kind"], said["gate"], said["passed_calls"], said["failed_calls"]) == ("info", True, [], [])
    assert (used["kind"], used["gate"]) == ("uses", False)
    assert [(c["name"], c["args"]["repo"], c["in_failed"]) for c in used["passed_calls"]] == [("list_issues", ARG, "not_called")]
    assert (r["passed_items"]["answer"]["rate"], r["failed_items"]["answer"]["rate"]) == (1.0, 0.0)
    assert (r["passed_items"]["waste"]["tool_calls"], r["failed_items"]["waste"]["tool_calls"]) == (1, 0)
    # 답에서 갈리면 어느 항목이 어떻게 달랐는지 (로그인 없는 서버에서만, 12/20)
    assert (said["key"], said["passed_value"], said["failed_value"]) == ("answer", EXPECTED, WRONG) and "key" not in used
    assert r["failed_reason"] == {"first_fail_type": "final_answer", "result_class": "wrong_assertion", "rules_passed": False}
    # 진단용이라고 밝히고, 원인이나 처음 틀린 곳을 단정하는 칸은 없음
    assert r["notice"] == NOTICE and "확정하지 않습니다" in NOTICE
    assert set(r) == {"view", "notice", "template_code", "task_code", "passed_trial_id", "failed_trial_id", "grading_run_id",
                      "passed_items", "failed_items", "failed_reason", "splits", "judge_splits", "undecided", "same_answer"}
    assert (r["judge_splits"], r["undecided"], r["same_answer"]) == ([], [], False)


def test_empty_splits_still_tell_where_it_failed(experiment, client, monkeypatch):
    """규칙은 둘 다 통과했고 판정에서만 갈린 짝."""
    conn, data, run_id = prepare(experiment, info("same"), deps=[answer('{"answer":"same"}'), answer('{"answer":"same"}')])
    set_split(conn, "dev")
    bad, good = data["trials"]
    grade(conn, run_id, classify=lambda _, item: Verdict("correct") if item.trial_id == good else Verdict("wrong_assertion", "final_answer"))
    r = ok(client.get(path(data["experiment"], good, bad)), "trial_compare_response")
    assert r["splits"] == [] and r["failed_reason"] == {
        "first_fail_type": "final_answer", "result_class": "wrong_assertion", "rules_passed": True}
    assert r["same_answer"] is True and r["judge_splits"] == []   # 판정기 표가 없으면 빈 배열
    with unlocked(conn):
        for trial, answers in ((good, {"grounded": "yes", "plan_steps": "yes"}), (bad, {"grounded": "no", "plan_steps": "yes"})):
            for question, said in answers.items():
                for vote in (1, 2, 3):
                    conn.execute("""INSERT INTO sa_llm_votes(grading_run_id,trial_id,question_kind,vote_no,model,answer,quote)
                                    VALUES (%s,%s,%s,%s,'m',%s,%s)""", (run_id, trial, question, vote, said, f"QUOTE-{said}"))
    url = path(data["experiment"], good, bad)
    assert client.get(url).json()["judge_splits"] == [{
        "question": "grounded", "passed_answer": "yes", "failed_answer": "no", "passed_quote": "QUOTE-yes", "failed_quote": "QUOTE-no"}]
    monkeypatch.setattr(eng_trial_explain.session, "public_url", lambda: PUBLIC)   # 로그인 서버 보기에는 판정기 글이 없음
    body = eng_trial_explain.compare(conn, data["experiment"], good, bad)
    assert body["view"] == "public" and "QUOTE" not in str(body) and not {"judge_splits", "undecided", "same_answer"} & set(body)


def test_undecided_rules_are_told_apart_from_failed(experiment, client):
    """답이 JSON 이 아니면 규칙은 떨어뜨리지 않고 보류함."""
    conn, data, run_id = prepare(experiment, info("same"), deps=[answer('```json\n{"answer":"same"}\n```'), answer('{"answer":"same"}')])
    set_split(conn, "dev")
    bad, good = data["trials"]
    grade(conn, run_id, classify=by_rules)
    r = ok(client.get(path(data["experiment"], good, bad)), "trial_compare_response")
    assert r["splits"] == [] and r["failed_reason"]["rules_passed"] is False
    assert r["undecided"] == [{"condition": 1, "kind": "info", "key": "answer", "reason": "answer_not_json_object"}]


@pytest.mark.parametrize("split", ["dev", "held"])
def test_restricted_type_is_refused_before_reading(pair, client, monkeypatch, split):
    """기록이 깨졌거나 없는 분석을 주어도 held 는 늘 같은 거절. 읽는 도중 held 로 바뀌고 읽기가 실패해도 같음 (Codex 12/20)."""
    conn, exp, good, bad, _ = pair
    set_split(conn, split)

    def broken(*_):
        set_split(conn, "held")
        raise RuntimeError(EXPECTED)

    monkeypatch.setattr(eng_trial_explain, "explain_trial", broken)
    message = refuses(client.get(path(exp, good, bad)), *names(conn, good))
    assert message == refuses(client.get(path(exp, good, bad, f"&analysis_id={2**62}")), *names(conn, good))


def test_different_conditions_are_refused_without_values(pair, client, monkeypatch):
    conn, exp, good, bad, _ = pair
    original = eng_trial_explain.explain_trial

    def other_spec(conn_, trial, run):
        x = original(conn_, trial, run)
        if trial == bad:
            x["conditions"][0]["expected"] = {"expected": "SECRET-OTHER"}
        return x

    monkeypatch.setattr(eng_trial_explain, "explain_trial", other_spec)
    assert "채점 조건이 다른" in refuses(client.get(path(exp, good, bad)), "SECRET-OTHER")

    def bug(*_):
        raise ValueError("SECRET-OTHER")

    monkeypatch.setattr(eng_trial_explain, "compare_pair", bug)   # 다른 오류를 조건 차이로 덮지 않음
    with pytest.raises(ValueError):
        eng_trial_explain.compare(conn, exp, good, bad)


def test_judge_split_without_tiebreak_is_left_out(pair, client):
    """표 셋이 갈리고 결선표가 없으면 채택한 답이 없음 (Codex 12/20)."""
    conn, exp, good, bad, run_id = pair
    with unlocked(conn):
        for trial, said in ((good, ("yes",) * 3), (bad, ("yes", "no", "no"))):
            for vote, word in enumerate(said, 1):
                conn.execute("""INSERT INTO sa_llm_votes(grading_run_id,trial_id,question_kind,vote_no,model,answer,quote)
                                VALUES (%s,%s,'grounded',%s,'m',%s,'q')""", (run_id, trial, vote, word))
    assert ok(client.get(path(exp, good, bad)), "trial_compare_response")["judge_splits"] == []


def test_same_answer_ignores_json_spacing_only():
    same = eng_trial_explain._same_answer
    assert same('{"a": 1, "b": [1, 2]}', '{"b":[1,2],"a":1}') and same("그냥 글 ", "그냥 글")
    deep = "[" * 5000 + "]" * 5000
    for odd in ('{"x":Infinity}', '{"x":1e999}', '{"x":NaN}', deep):   # 정규화할 수 없는 답은 원문 비교
        assert same(odd, odd) and not same(odd, '{"x":1}')
    assert not same('{"a": [1, 2]}', '{"a": [2, 1]}') and not same('{"a": 1}', '{"a": "1"}') and not same(None, None)


def test_held_is_refused_before_anything_else_is_told(ran, client):
    conn, exp, good, bad, run_id = ran
    set_split(conn, "held")
    before = refuses(client.get(path(exp, good, bad)), *names(conn, good))
    grade(conn, run_id, classify=by_rules)
    # 채점 전이든, 짝이 맞든 뒤바뀌었든 같은 문구라 채점 결과를 짐작할 수 없음
    assert {before} == {refuses(client.get(path(exp, *ids)), *names(conn, good)) for ids in [(good, bad), (bad, good), (good, good)]}


def test_held_in_any_other_pack_is_refused(pair, client):
    conn, exp, good, bad, _ = pair
    pack = conn.execute(
        """INSERT INTO sa_pack_versions(domain_code,pack_code,version)
           SELECT domain_code,pack_code,gen_random_uuid()::text FROM sa_pack_versions LIMIT 1 RETURNING pack_version_id""").fetchone()[0]
    conn.execute("INSERT INTO sa_templates(pack_version_id,code,question_pattern,split) VALUES (%s,%s,'x','held')",
                 (pack, names(conn, good)[0]))
    refuses(client.get(path(exp, good, bad)), *names(conn, good))


@pytest.mark.parametrize("code", sorted(TREAT_AS_HELD | PUBLIC_ONLY))
def test_listed_types_are_refused(pair, client, code):
    conn, exp, good, bad, _ = pair
    with unlocked(conn):
        conn.execute("UPDATE sa_templates SET code=%s WHERE code=%s", (code, names(conn, good)[0]))
    refuses(client.get(path(exp, good, bad)), *names(conn, good))


def test_type_held_while_reading_is_refused(pair, client, monkeypatch):
    conn, exp, good, bad, _ = pair
    original = eng_trial_explain.explain_trial

    def held_meanwhile(*args):
        x = original(*args)
        set_split(conn, "held")
        return x

    monkeypatch.setattr(eng_trial_explain, "explain_trial", held_meanwhile)
    refuses(client.get(path(exp, good, bad)), *names(conn, good))


def test_login_mode_gives_counts_only(pair, client, owner, monkeypatch):
    conn, exp, good, bad, _ = pair
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", PUBLIC)
    refused(client.get(path(exp, good, bad)), 401, "invalid_spec")
    token = f"compare-{owner}"
    conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                 (owner, session.token_hash(token)))
    login = {"headers": {"Cookie": f"{session.cookie_name()}={token}"}}
    r = ok(client.get(path(exp, good, bad), **login), "trial_compare_response")
    assert r["view"] == "public" and "task_code" not in r and r["notice"] == NOTICE
    assert r["splits"] == [{"kind": "info", "gate": True, "count": 1}, {"kind": "uses", "gate": False, "count": 1}]
    assert r["failed_reason"]["rules_passed"] is False
    assert not [word for word in (*SECRETS, "list_issues", names(conn, good)[1]) if word in str(r)]
    set_split(conn, "held")
    refuses(client.get(path(exp, good, bad), **login), *names(conn, good))


def test_only_owner_and_only_trials_of_this_experiment(pair, draft, client, monkeypatch):
    conn, exp, good, bad, _ = pair
    missing = client.get(path(exp, good, 2**62))
    refused(missing, 404, "not_found")
    with unlocked(conn):   # 같은 사람의 다른 실험으로 한 시행만 옮김
        conn.execute("UPDATE sa_trials SET experiment_id=%s WHERE trial_id=%s", (draft[1], bad))
    for a, b in [(good, bad), (bad, good)]:
        assert client.get(path(exp, a, b)).json() == missing.json()
        assert client.get(path(draft[1], a, b)).json() == missing.json()
    stranger = conn.execute("INSERT INTO sa_users(name) VALUES ('남') RETURNING user_id").fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
    blocked = client.get(path(exp, good, bad))
    refused(blocked, 404, "not_found")
    assert blocked.json() == client.get(path(2**62, good, bad)).json()


def test_ungraded_and_wrong_pairs_are_refused(ran, client):
    conn, exp, good, bad, run_id = ran
    assert "채점한 결과가 아직 없습니다" in refuses(client.get(path(exp, good, bad)))
    grade(conn, run_id, classify=by_rules)
    for ids in [(bad, good), (good, good), (bad, bad)]:
        assert "골라 주세요" in refuses(client.get(path(exp, *ids)))
    with unlocked(conn):   # 한쪽만 채점된 상태
        conn.execute("DELETE FROM sa_trial_grades WHERE trial_id=%s", (bad,))
    assert "채점한 결과가 아직 없습니다" in refuses(client.get(path(exp, good, bad)))
    refused(client.get(f"/api/experiments/{exp}/trials/compare?passed_trial_id={good}"), 422, "invalid_spec")


def test_other_task_is_refused(pair, client):
    conn, exp, good, bad, _ = pair
    with unlocked(conn):
        other = conn.execute("""INSERT INTO sa_tasks(template_id,code,prompt,seed) SELECT template_id,'OTHER-TASK',prompt,seed FROM sa_tasks
                                  WHERE task_id=(SELECT task_id FROM sa_trials WHERE trial_id=%s) RETURNING task_id""", (bad,)).fetchone()[0]
        conn.execute("UPDATE sa_trials SET task_id=%s WHERE trial_id=%s", (other, bad))
    assert "서로 다른 문항" in refuses(client.get(path(exp, good, bad)), "OTHER-TASK")


def test_both_trials_use_one_grading_run(pair, draft, client):
    conn, exp, good, bad, first = pair
    again = new_run(conn, first, "regrade")
    grade(conn, again, classify=by_rules)
    assert client.get(path(exp, good, bad)).json()["grading_run_id"] == again
    picked = client.get(path(exp, good, bad, f"&analysis_id={analyze(conn, exp, first)}"))
    assert ok(picked, "trial_compare_response")["grading_run_id"] == first
    for analysis in (analyze(conn, draft[1], again), 2**62):   # 다른 실험의 분석, 없는 분석
        refused(client.get(path(exp, good, bad, f"&analysis_id={analysis}")), 404, "not_found")
    with unlocked(conn):   # 새 실행에는 한쪽만 있으면 둘 다 있는 실행으로
        conn.execute("DELETE FROM sa_trial_grades WHERE grading_run_id=%s AND trial_id=%s", (again, bad))
    assert client.get(path(exp, good, bad)).json()["grading_run_id"] == first
