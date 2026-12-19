"""① 실패 근거 API: 누구에게 무엇을 보여 주는지. 실제 임시 DB 에서 실행 → 규칙 채점 → HTTP 조회."""

import importlib
import json
import sys
from contextlib import contextmanager

import pytest
from conftest import ROOT
from test_eng_api import client as client
from test_eng_api import draft as draft
from test_eng_api import ok, refused
from test_eng_api import owner as owner
from test_eng_explain import new_run
from test_eng_pipeline import answer, by_rules, info, prepare, set_policy
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api import eng_trial_explain
from slotagent.api.eng_trial_explain import PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.common import session
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.grading.eng_pipeline import Verdict, grade

sys.path.insert(0, str(ROOT / "scripts"))
maker = importlib.import_module("eng_make_suspects")

PUBLIC = "http://localhost:3000"
EXPECTED, WRONG = "SECRET-EXPECTED-71", "WRONG-ANSWER-42"


@contextmanager
def unlocked(conn):
    """잠금·추가만 트리거를 시험에서만 잠시 끔."""
    conn.execute("SET session_replication_role=replica")
    try:
        yield
    finally:
        conn.execute("SET session_replication_role=DEFAULT")


def set_split(conn, split):
    with unlocked(conn):
        conn.execute("UPDATE sa_templates SET split=%s", (split,))


def analyze(conn, exp, run_id):
    with unlocked(conn):
        return conn.execute(
            """INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash)
               VALUES (%s,%s,'{"ci":1,"correction":1,"seed":1}','x','x') RETURNING analysis_id""", (exp, run_id)).fetchone()[0]


@pytest.fixture
def graded(experiment):
    """도구를 한 번 부르고 틀린 답을 낸 dev 시행. (conn, 실험, 시행, 채점 실행)"""
    call = ToolCall("c", "list_issues", '{"owner":"acme","repo":"ops-service","state":"open"}')
    wrong = answer(f'{{"answer":"{WRONG}"}}', call)
    conn, data, run_id = prepare(experiment, info(EXPECTED), deps=[wrong, answer('{"answer":"x"}')])
    grade(conn, run_id, classify=by_rules)
    set_split(conn, "dev")
    return conn, data["experiment"], data["trials"][0], run_id


def path(exp, trial, query=""):
    return f"/api/experiments/{exp}/trials/{trial}/explain{query}"


def get(client, exp, trial, query="", **kwargs):
    return ok(client.get(path(exp, trial, query), **kwargs), "trial_explain_response")


def hides_answer(response):
    """조건 기대값·제출한 답·도구 응답·문항 번호가 응답 어디에도 없음."""
    assert response["view"] == "public"
    assert not {"final_answer", "tools", "task_code"} & set(response)
    assert EXPECTED not in str(response) and WRONG not in str(response)


def test_dev_without_login_shows_full_evidence(graded, client):
    _, exp, trial, run_id = graded
    r = get(client, exp, trial)
    assert (r["view"], r["trial_id"], r["grading_run_id"]) == ("full", trial, run_id)
    (c,) = r["conditions"]
    assert (c["passed"], c["expected"]["expected"], c["found"]) == (False, EXPECTED, WRONG)
    assert WRONG in r["final_answer"] and r["grade"]["success"] is False
    assert r["tools"][0]["result_chars"] == len(r["tools"][0]["result"]) > 0
    # 항목별 점수(12/18): 답 조건 하나가 틀림, 다른 종류 조건은 없어 null
    assert r["items"]["answer"] == {"passed": 0, "decided": 1, "undecided": 0, "rate": 0.0}
    assert r["items"]["order"] is None and r["items"]["waste"]["tool_calls"] == 1
    # 모르는 요청 값으로 보기를 바꿀 수 없음
    set_split(graded[0], "held")
    assert get(client, exp, trial, "?view=full")["view"] == "public"


def test_held_gives_no_condition_summary(graded, client):
    conn, exp, trial, _ = graded
    set_split(conn, "held")
    r = get(client, exp, trial)
    hides_answer(r)
    assert r["conditions"] is None
    assert "items" not in r   # held 는 항목 점수를 통째로 숨김 (헛걸음 같은 행동 신호도, 12/18 사용자 결정)
    assert r["grade"]["first_fail_type"] and r["ending"]["tool_calls"] == 1 and r["recheck"]["changed"] is False


def test_held_in_any_other_pack_counts_as_held(graded, client):
    conn, exp, trial, _ = graded
    code = get(client, exp, trial)["template_code"]
    pack = conn.execute(
        """INSERT INTO sa_pack_versions(domain_code,pack_code,version)
           SELECT domain_code,pack_code,gen_random_uuid()::text FROM sa_pack_versions LIMIT 1 RETURNING pack_version_id""").fetchone()[0]
    add = "INSERT INTO sa_templates(pack_version_id,code,question_pattern,split) VALUES (%s,%s,'x','held')"
    conn.execute(add, (pack, code + "_OTHER"))
    assert get(client, exp, trial)["view"] == "full"   # 다른 유형이 held 인 것은 상관없음
    conn.execute(add, (pack, code))                    # 아직 잠그지 않은 팩이어도 막음
    r = get(client, exp, trial)
    hides_answer(r)
    assert r["conditions"] is None


@pytest.mark.parametrize("code", sorted(TREAT_AS_HELD | PUBLIC_ONLY))
def test_listed_types_never_show_full_evidence(graded, client, code):
    conn, exp, trial, _ = graded
    with unlocked(conn):
        conn.execute("UPDATE sa_templates SET code=%s WHERE code=%s", (code, get(client, exp, trial)["template_code"]))
    r = get(client, exp, trial)
    hides_answer(r)
    assert r["template_code"] == code and (r["conditions"] is None) == (code in TREAT_AS_HELD)
    assert "items" not in r   # 공개 제한 유형도 항목 점수 숨김 (Codex 12/18)


def test_login_mode_gives_counts_for_dev_only(graded, client, owner, monkeypatch):
    conn, exp, trial, _ = graded
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", PUBLIC)
    refused(client.get(path(exp, trial)), 401, "invalid_spec")
    token = f"explain-{owner}"
    conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                 (owner, session.token_hash(token)))
    login = {"headers": {"Cookie": f"{session.cookie_name()}={token}"}}
    r = get(client, exp, trial, **login)
    hides_answer(r)
    assert r["conditions"] == [{"kind": "info", "gate": True, "passed_count": 0, "failed_count": 1, "undecided_count": 0}]
    set_split(conn, "held")
    assert get(client, exp, trial, **login)["conditions"] is None


def test_only_owner_and_only_trials_of_this_experiment(graded, draft, client, monkeypatch):
    conn, exp, trial, _ = graded
    _, other = draft   # 같은 사람의 다른 실험
    missing = client.get(path(exp, 2**62))
    refused(missing, 404, "not_found")
    assert client.get(path(other, trial)).json() == missing.json()
    stranger = conn.execute("INSERT INTO sa_users(name) VALUES ('남') RETURNING user_id").fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
    blocked = client.get(path(exp, trial))
    refused(blocked, 404, "not_found")
    assert blocked.json() == client.get(path(2**62, trial)).json()


def test_analysis_picks_its_own_grading_run(graded, draft, client):
    conn, exp, trial, first = graded
    again = new_run(conn, first, "regrade")
    grade(conn, again, classify=lambda *_: Verdict("ask_or_giveup", "final_answer"))
    assert get(client, exp, trial)["grading_run_id"] == again
    r = get(client, exp, trial, f"?analysis_id={analyze(conn, exp, first)}")
    assert (r["grading_run_id"], r["grade"]["result_class"]) == (first, "wrong_assertion")
    for analysis in (analyze(conn, draft[1], again), 2**62):   # 다른 실험의 분석, 없는 분석
        refused(client.get(path(exp, trial, f"?analysis_id={analysis}")), 404, "not_found")
    refused(client.get(path(exp, trial, "?analysis_id=0")), 422, "invalid_spec")


def test_before_grading_held_is_null_and_dev_is_empty(experiment, client):
    conn, data, _ = prepare(experiment, info(EXPECTED))
    exp, trial = data["experiment"], data["trials"][0]
    set_split(conn, "dev")
    r = get(client, exp, trial)
    assert (r["view"], r["conditions"], r["grade"], r["recheck"]) == ("full", [], None, None)
    assert "items" not in r   # 채점 전에는 항목 점수 없음
    set_split(conn, "held")
    assert get(client, exp, trial)["conditions"] is None


@pytest.mark.parametrize("length", [4000, 4001])
def test_long_tool_result_is_cut_and_says_so(graded, client, length):
    conn, exp, trial, _ = graded
    with unlocked(conn):
        conn.execute("UPDATE sa_spans SET tool_result=repeat('가', %s) WHERE trial_id=%s AND kind='tool'", (length, trial))
    tool = get(client, exp, trial)["tools"][0]
    assert (len(tool["result"]), tool["result_chars"]) == (4000, length)


def test_unreadable_record_gives_stage_but_not_message(graded, client, monkeypatch, caplog):
    _, exp, trial, _ = graded

    def broken(*_):
        raise ValueError(f"기록 값 {EXPECTED}")

    monkeypatch.setattr("slotagent.grading.eng_explain.load_trace", broken)
    r = get(client, exp, trial)
    assert r["recheck"] == {"unreadable_stage": "trace", "differs": None, "policy_differs": None}
    assert "기록 값" not in str(r) and "trace ValueError" in caplog.text and EXPECTED not in caplog.text


def test_type_held_while_reading_is_not_shown_in_full(graded, client, monkeypatch):
    conn, exp, trial, _ = graded
    original = eng_trial_explain.explain_trial

    def held_meanwhile(*args):
        x = original(*args)
        set_split(conn, "held")
        return x

    monkeypatch.setattr(eng_trial_explain, "explain_trial", held_meanwhile)
    r = get(client, exp, trial)
    hides_answer(r)
    assert r["conditions"] is None


def test_old_tag_outside_name_rule_is_marked_not_shown(graded, client):
    conn, exp, trial, _ = graded
    with unlocked(conn):   # 지금은 저장할 때 막으므로 옛 행을 직접 만듦
        conn.execute("UPDATE sa_trial_grades SET fail_tags=%s, unmeasurable=%s WHERE trial_id=%s",
                     (["submission_missing", EXPECTED], ["legacy-tag", None], trial))
    for split in ("dev", "held"):
        set_split(conn, split)
        g = get(client, exp, trial)["grade"]
        assert (g["fail_tags"], g["unmeasurable"]) == (["submission_missing", "unrecognized_tag"], ["unrecognized_tag"] * 2)


def test_public_keeps_policy_judge_and_recheck(experiment, client):
    """허용한 칸이 빠지거나 늘 같은 값으로 나가지 않는지. 픽스처 문항은 처음부터 held 라 held 로 실행·채점한 시행입니다."""
    assert experiment[0].execute("SELECT array_agg(DISTINCT split) FROM sa_templates").fetchone()[0] == ["held"]
    set_policy(*experiment, {"approved_tools": []})
    call = ToolCall("c", "list_issues", '{"owner":"acme","repo":"ops-service","state":"open"}')
    conn, data, run_id = prepare(experiment, info(EXPECTED), deps=[answer('{"answer":"%s"}' % WRONG, call), answer("{}")])   # noqa: UP031
    grade(conn, run_id, classify=by_rules)
    exp, trial = data["experiment"], data["trials"][0]
    with unlocked(conn):
        conn.execute("""INSERT INTO sa_llm_votes(grading_run_id,trial_id,question_kind,vote_no,model,answer,quote)
                        VALUES (%s,%s,'result_class',1,'m','correct',%s)""", (run_id, trial, EXPECTED))
        conn.execute("UPDATE sa_policy_results SET passed=true WHERE trial_id=%s", (trial,))   # 지금 규칙의 결과와 다르게
    r = get(client, exp, trial)
    hides_answer(r)
    assert r["policy"] == [{"rule": "approved_tools", "passed": True}]
    assert r["judge"] == [{"question": "result_class", "state": "incomplete"}]
    assert r["recheck"] == {"unreadable_stage": None, "changed": True}
    with unlocked(conn):
        conn.execute("UPDATE sa_trial_grades SET grade_status='grader_error', success=NULL, result_class=NULL, "
                     "first_fail_type=NULL, metrics='{}' WHERE trial_id=%s", (trial,))
    assert get(client, exp, trial)["recheck"]["changed"] is None   # 비교할 수 없음


def test_state_and_calls_are_read_at_one_moment(graded, client, monkeypatch):
    conn, exp, trial, _ = graded
    original = eng_trial_explain.explain_trial

    def record_changes(*args):
        with unlocked(conn):   # 읽기를 시작한 뒤 다른 연결이 기록을 바꿈
            conn.execute("DELETE FROM sa_spans WHERE trial_id=%s AND kind='tool'", (trial,))
        return original(*args)

    monkeypatch.setattr(eng_trial_explain, "explain_trial", record_changes)
    assert get(client, exp, trial)["ending"]["tool_calls"] == 1
    monkeypatch.undo()
    assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s AND kind='tool'", (trial,)).fetchone()[0] == 0


def make_suspects(conn, run_id, cap_krw=1000):
    """(저장한 수, 부른 수). 최종 답 자리를 짚는 가짜 모델."""
    last = conn.execute("SELECT max(seq) FROM sa_spans").fetchone()[0]
    model = FakeModel([Reply(text=json.dumps({"suspects": [{"span": last, "reason": "REASON-5"}]}))] * 5)
    saved, _ = maker.make(conn, run_id, model, cap_krw=cap_krw, price=maker.runner.DEV_PRICES[(maker.PROVIDER, maker.MODEL)])
    return saved, len(model.requests)


def test_suspects_are_made_once_and_only_shown_in_full_view(graded, client, monkeypatch):
    conn, exp, trial, run_id = graded
    assert "suspects" not in get(client, exp, trial)
    assert make_suspects(conn, run_id, cap_krw=maker.MAX_CALL_KRW - 1) == (0, 0)   # 상한이 모자라면 부르지 않음
    saved, called = make_suspects(conn, run_id)
    assert saved == called >= 1
    assert make_suspects(conn, run_id) == (0, 0)
    got = get(client, exp, trial)["suspects"]
    assert (got["source"], got["model"]) == ("llm", maker.MODEL)
    assert [(s["reason"], s["certain"]) for s in got["items"]] == [("REASON-5", False)]
    set_split(conn, "held")
    r = get(client, exp, trial)
    assert "suspects" not in r and "REASON-5" not in str(r)

    set_split(conn, "dev")
    conn.execute("ALTER TABLE sa_trial_suspects RENAME TO suspects_away")   # 0019 를 아직 적용하지 않은 DB
    try:
        assert "suspects" not in get(client, exp, trial)
    finally:
        conn.execute("ALTER TABLE suspects_away RENAME TO sa_trial_suspects")


def test_suspects_are_never_made_for_held_or_listed_types(graded):
    conn, _, trial, run_id = graded
    set_split(conn, "held")
    assert make_suspects(conn, run_id) == (0, 0)
    set_split(conn, "dev")
    with unlocked(conn):
        conn.execute("""UPDATE sa_templates SET code=%s WHERE template_id IN (SELECT k.template_id FROM sa_tasks k
                           JOIN sa_trials t USING (task_id) WHERE t.trial_id=%s)""", (sorted(PUBLIC_ONLY)[0], trial))
    assert make_suspects(conn, run_id) == (0, 0)
