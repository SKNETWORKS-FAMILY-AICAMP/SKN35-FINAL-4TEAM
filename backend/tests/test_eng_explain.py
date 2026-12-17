"""① 시행 하나의 실패 근거(eng_explain): 실제 임시 DB 에서 실행 → 규칙 채점 → 조회."""

import json
from dataclasses import replace

import pytest
from test_eng_pipeline import answer, by_rules, info, prepare, set_policy
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import ToolCall
from slotagent.grading import eng_explain, eng_pipeline, pack_judge
from slotagent.grading.eng_explain import explain_trial
from slotagent.grading.eng_pipeline import Verdict, grade

DIAG = ("info", {"schema_version": 1, "key": "answer", "expected": "ok", "match": "exact", "gate": False})


def test_failed_condition_shows_expected_found_and_gate(experiment):
    conn, data, run_id = prepare(
        experiment, info("ok"), DIAG, deps=[answer('{"answer":"no"}'), answer('{"answer":"ok"}')]
    )
    grade(conn, run_id, classify=by_rules)
    bad, good = data["trials"]
    r = explain_trial(conn, bad)
    assert r["grading_run_id"] == run_id and r["ending"]["submitted"] and r["grade"]["success"] is False
    first, diag = r["conditions"]
    assert (first["passed"], first["gate"], first["expected"]["expected"], first["found"]) == (False, True, "ok", "no")
    assert (diag["passed"], diag["gate"]) == (False, False)
    assert r["recheck"] == {"unreadable": None, "differs": [], "policy_differs": []}
    assert explain_trial(conn, good)["grade"]["success"] is True


def test_undecided_condition_gets_reason_from_recheck(experiment):
    conn, _, run_id = prepare(experiment, info("ok"))  # 답이 JSON 이 아니라 규칙으로 못 정함
    grade(conn, run_id, classify=lambda *_: Verdict("ask_or_giveup", "final_answer", judge_status="undecidable"))
    trial = conn.execute("SELECT trial_id FROM sa_trial_grades WHERE grading_run_id=%s LIMIT 1", (run_id,)).fetchone()[0]
    (c,) = explain_trial(conn, trial)["conditions"]
    assert c["passed"] is None and c["undecided"]


def test_changed_rules_show_in_recheck_without_touching_saved(experiment):
    conn, data, run_id = prepare(experiment, info("ok"), deps=[answer('{"answer":"ok"}'), answer('{"answer":"ok"}')])
    grade(conn, run_id, classify=by_rules)
    trial = data["trials"][0]
    conn.execute("SET session_replication_role = replica")  # 결과는 추가만 되는 테이블이라 시험용으로 트리거만 잠시 끔
    conn.execute("UPDATE sa_condition_results SET passed=false WHERE grading_run_id=%s AND trial_id=%s", (run_id, trial))
    conn.execute("SET session_replication_role = DEFAULT")
    r = explain_trial(conn, trial)
    assert r["conditions"][0]["passed"] is False and r["recheck"]["differs"] == [1]


def test_before_grading_only_run_record(experiment):
    conn, data, _ = prepare(experiment, info("ok"))
    r = explain_trial(conn, data["trials"][0])
    assert r["grading_run_id"] is None and r["grade"] is None and r["conditions"] == [] and r["recheck"] is None
    assert r["tools"] == [] or all("seq" in s for s in r["tools"])


def test_missing_trial():
    with pytest.raises(LookupError):
        explain_trial(_NoRows(), 999)


class _NoRows:
    """시행이 없을 때 DB 없이 확인하는 최소 연결."""

    def cursor(self, **_):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, *_):
        return self

    def fetchone(self):
        return None


# ---- Codex 12/17 검증(trial_explain_1217) 지적을 고친 뒤의 기대값 ----

def ready(experiment):
    return prepare(experiment, info("ok"), deps=[answer('{"answer":"ok"}'), answer('{"answer":"ok"}')])


def new_run(conn, run_id, purpose):
    return conn.execute(
        """INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose)
           SELECT experiment_id,pack_version_id,'test-v2',%s FROM sa_grading_runs WHERE grading_run_id=%s
           RETURNING grading_run_id""",
        (purpose, run_id),
    ).fetchone()[0]


def test_saved_undecided_now_decided_is_reported(experiment, monkeypatch):
    conn, data, run_id = ready(experiment)
    actual = eng_pipeline.check_conditions

    def old_rules(*args):
        return tuple(replace(r, passed=None, evidence={}, undecided="old_limit") for r in actual(*args))

    monkeypatch.setattr(eng_pipeline, "check_conditions", old_rules)
    grade(conn, run_id, classify=by_rules)
    monkeypatch.setattr(eng_pipeline, "check_conditions", actual)
    r = explain_trial(conn, data["trials"][0])
    assert r["conditions"][0]["passed"] is None and r["recheck"]["differs"] == [1]


def test_default_run_is_latest_product_run_not_calibration(experiment):
    conn, data, initial = ready(experiment)
    trial = data["trials"][0]
    grade(conn, initial, classify=by_rules)
    regrade = new_run(conn, initial, "regrade")
    with pytest.raises(LookupError):  # 끝나지 않은 실행은 명시해도 안 됨
        explain_trial(conn, trial, regrade)
    grade(conn, regrade, classify=by_rules)
    calibration = new_run(conn, initial, "calibration")
    grade(conn, calibration, classify=lambda *_: Verdict("wrong_assertion", "final_answer"))
    assert explain_trial(conn, trial)["grading_run_id"] == regrade
    assert explain_trial(conn, trial, calibration)["grade"]["success"] is False


def test_run_from_other_experiment_is_refused(experiment):
    conn, data, initial = ready(experiment)
    other = conn.execute(
        """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
           SELECT kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by
           FROM sa_experiments WHERE experiment_id=%s RETURNING experiment_id""",
        (data["experiment"],),
    ).fetchone()[0]
    run = conn.execute(
        """INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose)
           SELECT %s,pack_version_id,'x','calibration' FROM sa_grading_runs WHERE grading_run_id=%s
           RETURNING grading_run_id""",
        (other, initial),
    ).fetchone()[0]
    conn.execute("UPDATE sa_grading_runs SET finished_at=now() WHERE grading_run_id=%s", (run,))
    with pytest.raises(LookupError):
        explain_trial(conn, data["trials"][0], run)


@pytest.mark.parametrize("votes,tiebreak,state,vote_no,answer_", [
    (["correct", "correct", "correct"], False, "agreed", 1, "correct"),
    (["correct", "wrong_assertion", "correct"], True, "tiebreak", 4, "wrong_assertion"),
    (["correct", "wrong_assertion", "correct"], False, "split_no_tiebreak", None, "undecidable"),
])
def test_chosen_vote_matches_judge(experiment, monkeypatch, votes, tiebreak, state, vote_no, answer_):
    conn, data, run_id = ready(experiment)

    def offline_vote(conn, item, question, number, model, adapter):
        label = "wrong_assertion" if number == 4 else votes[number - 1]
        payload = {"answer": label, "result_class": label, "judge_status": "ok",
                   "first_fail_type": None if label == "correct" else "final_answer", "quote": f"q{number}"}
        conn.execute(
            """INSERT INTO sa_llm_votes(grading_run_id,trial_id,question_kind,vote_no,model,answer,quote)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (item.grading_run_id, item.trial_id, question, number, model, label, json.dumps(payload)),
        )
        return payload

    def classify(conn, item):
        settings = {"schema_version": 1, "temperature": 0, "votes": 3, "questions": ["result_class"]}
        if tiebreak:
            settings["tiebreak_model"] = "offline-tiebreak"
        return pack_judge.judge(conn, replace(item, judge_model="offline", judge_settings=settings), adapter=object())

    monkeypatch.setattr(pack_judge, "vote", offline_vote)
    grade(conn, run_id, classify=classify)
    picked = explain_trial(conn, data["trials"][0])["judge"]["result_class"]
    assert (picked["state"], picked.get("vote_no"), picked["answer"]) == (state, vote_no, answer_)


def test_policy_change_is_reported(experiment, monkeypatch):
    set_policy(*experiment, {"approved_tools": []})
    call = ToolCall("c", "list_issues", '{"owner":"acme","repo":"ops-service","state":"open"}')
    conn, data, run_id = prepare(experiment, info("ok"), deps=[answer('{"answer":"ok"}', call), answer('{"answer":"ok"}')])
    grade(conn, run_id, classify=by_rules)
    original = eng_explain.check_policy
    monkeypatch.setattr(eng_explain, "check_policy", lambda policy, trace, **ctx: original(
        {"approved_tools": [{"source": "mcp", "server": "github", "tool": "*"}]}, trace, **ctx))
    r = explain_trial(conn, data["trials"][0])
    assert r["policy"][0]["passed"] is False and r["recheck"]["policy_differs"] == ["approved_tools"]
