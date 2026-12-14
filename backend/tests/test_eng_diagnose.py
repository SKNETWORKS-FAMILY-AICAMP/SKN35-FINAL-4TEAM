"""① 진단(diagnose): 엇갈린 짝에서 도구별 이유 코드를 trace 사실로만 뽑는지."""

import json

import psycopg
import pytest
from test_eng_pilot import (
    DEV,
    GOLDEN,
    ByPrompt,
    Dependencies,
    FakeModel,
    by_rules,
    calls,
    create_experiment,
    grade_once,
    replies,
    run_experiment,
    run_once,
    success,
)
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.engine.write_proxy import BUILTIN_NAMES
from slotagent.orchestrator.diagnose import diagnose, error_code, load_trials, render, within
from slotagent.packs.select import select_tasks


def call(name, error=False, found=None):
    return {"name": name, "error": error, "found": found}


def trial(label, task, success, calls_, rep=0, deferred=()):
    return {"label": label, "task": task, "rep": rep, "success": success, "deferred": list(deferred), "calls": calls_}


def reasons(result, tool):
    row = next(r for r in result["tools"] if r["tool"] == tool)
    return {(i["code"], i["winner"]): i["tasks"] for i in row["reasons"]}


def test_search_miss_and_found_not_called():
    deferred = ["query_issue_ids", "list_issues", "get_logs"]
    result = diagnose([
        trial("A", "T1", True, [call("query_issue_ids"), call("submit_answer")]),
        trial("B", "T1", False, [call("search_tools", found=["list_issues"]), call("list_issues")], deferred=deferred),
        trial("A", "T2", True, [call("get_logs")]),
        trial("B", "T2", False, [call("search_tools", found=["get_logs"])], deferred=deferred),
    ])
    assert (result["pairs"], result["diverging"]) == (2, 2)
    assert reasons(result, "query_issue_ids") == {("not_found_by_search", "A"): ["T1"]}
    assert reasons(result, "get_logs") == {("found_not_called", "A"): ["T2"]}
    assert reasons(result, "list_issues") == {("extra_in_loser", "A"): ["T1"]}
    assert {r["tool"] for r in result["tools"]} == {"query_issue_ids", "get_logs", "list_issues"}  # 검색·제출 도구는 뺌


def test_candidate_wins_and_errors_in_loser():
    result = diagnose([
        trial("A", "T1", False, [call("get_run_facts", error=True), call("get_run_facts", error=True)]),
        trial("B", "T1", True, [call("search_tools", found=["get_logs"]), call("get_logs")], deferred=["get_logs"]),
    ])
    # A 에는 검색이 없으니 not_called. 오류는 문항 단위로 한 번만.
    assert reasons(result, "get_logs") == {("not_called", "B"): ["T1"]}
    assert reasons(result, "get_run_facts") == {("extra_in_loser", "B"): ["T1"], ("error_in_loser", "B"): ["T1"]}
    assert result["tools"][0]["tool"] == "get_logs"  # 이긴 쪽만 쓴 도구가 먼저


def test_count_is_pairs_across_reps():
    deferred = ["q"]
    trials = []
    for rep, found in ((0, ["q"]), (1, []), (2, [])):
        trials += [trial("A", "T1", True, [call("q")], rep=rep),
                   trial("B", "T1", False, [call("search_tools", found=found), call("z", error=True),
                                            call("z", error=True)], rep=rep, deferred=deferred)]
    row = {i["code"]: i for i in diagnose(trials)["tools"][0]["reasons"]}
    assert (row["found_not_called"]["count"], row["not_found_by_search"]["count"]) == (1, 2)
    z = {i["code"]: i["count"] for i in next(r for r in diagnose(trials)["tools"] if r["tool"] == "z")["reasons"]}
    assert z == {"error_in_loser": 3, "extra_in_loser": 3}  # 짝마다 한 번


def test_agreeing_unpaired_and_ungraded_are_skipped():
    result = diagnose([
        trial("A", "T1", True, [call("x")]), trial("B", "T1", True, [call("y")]),       # 같은 결과
        trial("A", "T2", True, [call("x")], rep=0), trial("B", "T2", False, [], rep=1),  # 반복이 달라 짝 아님
        trial("A", "T3", None, [call("x")]), trial("B", "T3", False, []),                # 판정 없음
    ])
    assert {k: result[k] for k in ("pairs", "ungraded", "unpaired", "diverging", "unexplained", "tools")} == {
        "pairs": 2, "ungraded": 1, "unpaired": 2, "diverging": 0, "unexplained": 0, "tools": []}


@pytest.mark.parametrize("split", [None, "dev", "held"])
def test_load_trials_from_graded_run(engine_db, pack_id, split):
    """실제 채점 실행에서 읽기: 같은 대본이라 A·B 가 같으므로 엇갈림 0, 도구 호출은 골든 그대로."""
    goldens = [success(t) for t in DEV[:2]]
    names = {s["name"] for g in goldens for s in calls(g)} - BUILTIN_NAMES
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp = create_experiment(conn, pack_id, goldens, names)
        run_id = run_experiment(engine_db, exp, goldens)
        trials = load_trials(conn, run_id, split=split)
    if split == "held":
        assert trials == []
        return
    assert len(trials) == 4 and {t["label"] for t in trials} == {"A", "B"}
    by_task = {g["task_code"]: [s["name"] for s in calls(g)] for g in goldens}
    for t in trials:
        assert [c["name"] for c in t["calls"]] == by_task[t["task"]]
        assert t["deferred"] == [] and t["success"] is True and t["attempt"] >= 1 and "fail_type" in t
        assert [c["seq"] for c in t["calls"]] == sorted(c["seq"] for c in t["calls"])
    result = diagnose(trials)
    assert (result["pairs"], result["diverging"], result["tools"]) == (2, 0, [])


def test_fail_types_count_loser_first_fail_and_unexplained():
    """엇갈린 짝을 진 쪽 채점 실패 유형으로 셈. 도구가 같아 설명 못 한 짝은 그 유형의 unexplained 로."""
    same = [call("x")]
    result = diagnose([
        trial("A", "T1", True, same), {**trial("B", "T1", False, same), "fail_type": "final_answer"},
        trial("A", "T2", True, [call("q")]), {**trial("B", "T2", False, [call("z")]), "fail_type": "info_missing"},
        trial("A", "T3", True, same, rep=1), trial("B", "T3", False, same, rep=1),
        {**trial("A", "T4", False, same), "fail_type": "tool_error"}, trial("B", "T4", True, [call("y")]),
        # 같은 도구지만 진 쪽만 오류 → uncovered 이나 same_calls 아님. 호출 수가 다르면 same_calls 아님.
        trial("A", "T5", True, same), {**trial("B", "T5", False, [call("x", error=True)]), "fail_type": "final_answer"},
        trial("A", "T6", True, same * 2), {**trial("B", "T6", False, same), "fail_type": "final_answer"},
        # 진 쪽이 검색을 한 번 더 한 것뿐 → 검색·제출 도구는 안 세므로 same_calls (Codex 12/10 문제 A)
        trial("A", "T7", True, same), {**trial("B", "T7", False, [call("search_tools")] + same), "fail_type": "final_answer"},
    ])
    assert result["fail_types"] == [
        {"winner": "A", "fail_type": "final_answer", "pairs": 4, "unexplained": 3, "uncovered": 4, "same_calls": 2},
        {"winner": "A", "fail_type": "info_missing", "pairs": 1, "unexplained": 0, "uncovered": 0, "same_calls": 0},
        {"winner": "A", "fail_type": "unknown", "pairs": 1, "unexplained": 1, "uncovered": 1, "same_calls": 1},
        {"winner": "B", "fail_type": "tool_error", "pairs": 1, "unexplained": 0, "uncovered": 0, "same_calls": 0},
    ]
    assert all(type(v) is int for r in result["fail_types"] for k, v in r.items() if k not in ("winner", "fail_type"))


def test_search_not_tried_is_not_a_search_miss():
    result = diagnose([trial("A", "T1", True, [call("q")]), trial("B", "T1", False, [call("z")], deferred=["q"])])
    assert reasons(result, "q") == {("not_searched", "A"): ["T1"]}


def test_shared_error_is_not_reported_and_same_tools_are_unexplained():
    """양쪽이 같은 도구에서 같은 오류를 냈으면 갈림 이유가 아님. 도구 이름이 같으면 이유 없이 unexplained."""
    same = [call("x", error=True), call("x")]
    result = diagnose([trial("A", "T1", True, same), trial("B", "T1", False, same)])
    assert (result["diverging"], result["unexplained"], result["tools"]) == (1, 1, [])


def test_duplicate_trial_is_rejected_and_other_labels_ignored():
    with pytest.raises(ValueError, match="두 번"):
        diagnose([trial("A", "T1", True, []), trial("A", "T1", False, []), trial("B", "T1", False, [])])
    result = diagnose([trial("A", "T1", True, []), trial("B", "T1", False, []), trial("C", "T1", False, [])])
    assert (result["pairs"], result["unpaired"]) == (1, 0)


def test_load_trials_records_held_exposure(engine_db, pack_id):
    """held 문항을 읽으면 열람 기록이 남고 select_tasks 가 그 유형을 뺌. dev 는 안 남김."""
    goldens = [success(t) for t in DEV[:2]]
    names = {s["name"] for g in goldens for s in calls(g)} - BUILTIN_NAMES
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp = create_experiment(conn, pack_id, goldens, names)
        run_id = run_experiment(engine_db, exp, goldens)
        count = "SELECT count(*) FROM sa_task_exposures"
        load_trials(conn, run_id, split="dev")
        assert conn.execute(count).fetchone()[0] == 0
        # 임시 DB: 잠긴 팩이라 트리거를 끄고 두 유형을 held 로 바꿈
        conn.execute("SET session_replication_role = replica")
        conn.execute("UPDATE sa_templates SET split='held' WHERE pack_version_id=%s AND code = ANY(%s)", (pack_id, DEV[:2]))
        conn.execute("RESET session_replication_role")
        trials = load_trials(conn, run_id)
        seen = conn.execute(
            """SELECT DISTINCT k.code, x.seen_by = e.created_by FROM sa_task_exposures x JOIN sa_tasks k USING(task_id),
                      sa_experiments e WHERE e.experiment_id=%s""", (exp,)).fetchall()
        assert sorted(seen) == sorted((t, True) for t in {t["task"] for t in trials})
        others = conn.execute("SELECT count(*) FROM sa_templates WHERE pack_version_id=%s AND split='held'",
                              (pack_id,)).fetchone()[0] - 2
        if others == 0:
            with pytest.raises(ValueError, match="only 0"):
                select_tasks(conn, pack_id, 1)
            return
        picked = [p["task_id"] for p in select_tasks(conn, pack_id, 10**6, allow_shortfall=True)]
        codes = {r[0] for r in conn.execute("""SELECT tp.code FROM sa_tasks k JOIN sa_templates tp USING(template_id)
                                               WHERE k.task_id = ANY(%s)""", (picked,)).fetchall()}
        assert len(codes) == others and not codes & set(DEV[:2])


def test_load_trials_rejects_unknown_split():
    with pytest.raises(ValueError, match="split"):
        load_trials(None, 1, split="train")


def test_evidence_points_to_trials_and_spans():
    """이유마다 짝별 근거: 양쪽 trial·attempt 와 관련 span seq. 인자·결과는 안 들어감."""
    def t(label, success, calls_, trial_id):
        return {**trial(label, "T1", success, calls_, deferred=["q", "r"]), "trial_id": trial_id, "attempt": 2}
    win = t("A", True, [{**call("q"), "seq": 3}, {**call("q"), "seq": 7}, {**call("submit_answer"), "seq": 9}], 10)
    lose = t("B", False, [{**call("search_tools", found=["r"]), "seq": 2}, {**call("search_tools", found=["q"]), "seq": 4},
                          {**call("x", error=True), "seq": 5}, {**call("x"), "seq": 6}], 11)
    result = diagnose([win, lose])
    ev = {(r["tool"], i["code"]): i["evidence"] for r in result["tools"] for i in r["reasons"]}
    base = {"task": "T1", "template": None, "rep": 0, "loser_rep": 0, "winner_trial": 10, "winner_attempt": 2, "loser_trial": 11, "loser_attempt": 2}
    ev = {k: [{key: e[key] for key in e if key not in ("facts", "top")} for e in v] for k, v in ev.items()}
    assert ev[("q", "found_not_called")] == [{**base, "winner_spans": [3, 7], "loser_spans": [4]}]
    assert ev[("x", "extra_in_loser")] == [{**base, "winner_spans": [], "loser_spans": [5, 6]}]
    assert ev[("x", "error_in_loser")] == [{**base, "winner_spans": [], "loser_spans": [5]}]
    lose["calls"][1]["found"] = []
    assert diagnose([win, lose])["tools"][0]["reasons"][0]["evidence"][0]["loser_spans"] == [2, 4]  # 검색 전부


def tool(name, description):
    return {"name": name, "description": description, "parameters": {"type": "object", "properties": {}}}


def test_facts_show_search_rank_shared_words_and_error_codes():
    """1층 사실: 진 쪽 검색마다 검색어·전체 순위·top_k 안인지·겹친 낱말, 양쪽 그 도구 호출 수·오류 코드."""
    tools = [tool("query_issue_ids", "query issue ids with retry"), tool("list_issues", "list issues in repository"),
             tool("get_logs", "incident logs")]
    snap = {"tools": tools, "tool_search": {"method": "bm25", "top_k": 1, "deferred": [t["name"] for t in tools]}}
    win = trial("A", "T1", True, [{**call("query_issue_ids", error=True), "error_code": "temporary_unavailable"},
                                  call("query_issue_ids")])
    lose = {**trial("B", "T1", False, [
        {**call("search_tools", found=["list_issues"]), "seq": 2, "query": "issue list"},
        {**call("search_tools", found=[]), "seq": 4, "query": "zzz"},
        {**call("list_issues", error=True), "error_code": "invalid_tool_request"},
    ], deferred=snap["tool_search"]["deferred"]), "snapshot": snap}
    result = diagnose([win, lose])
    facts = {(r["tool"], i["code"]): i["evidence"][0]["facts"] for r in result["tools"] for i in r["reasons"]}
    assert facts[("query_issue_ids", "not_found_by_search")] == {
        "winner": {"calls": 2, "errors": ["temporary_unavailable"]},
        "loser": {"calls": 0, "errors": []},
        "searches": [{"seq": 2, "shown": False, "rank": 2, "top_k": 1, "shared": ["issue"], "consistent": True},
                     {"seq": 4, "shown": False, "rank": None, "top_k": 1, "shared": [], "consistent": True}],
    }
    assert facts[("list_issues", "error_in_loser")]["loser"] == {"calls": 1, "errors": ["invalid_tool_request"]}
    del lose["snapshot"]  # 스냅숏이 없으면 순위·낱말은 모름
    searches = diagnose([win, lose])["tools"][0]["reasons"][0]["evidence"][0]["facts"]["searches"]
    assert [(s["rank"], s["shared"], s["consistent"]) for s in searches] == [(None, None, None)] * 2
    lose["snapshot"] = snap
    lose["calls"][0]["found"] = ["query_issue_ids"]  # 기록상 보였는데 재계산은 2위(top_k 1) → 어긋남 표시
    searches = diagnose([win, lose])["tools"][0]["reasons"][0]["evidence"][0]["facts"]["searches"]
    assert (searches[0]["shown"], searches[0]["consistent"]) == (True, False)
    assert "issue list" not in json.dumps(diagnose([win, lose]))  # 검색어 원문은 결과에 안 남김


@pytest.mark.parametrize(("result", "code"), [
    ('{"ok": false, "error": "temporary_unavailable", "retry_after_sec": 0}', "temporary_unavailable"),
    ("invalid_tool_request", "invalid_tool_request"),
    ('{"error": "Secret value 42"}', "tool_error"), ("Traceback: boom", "tool_error"), (None, "tool_error"),
    ('{"error": "payroll"}', "tool_error"), ("customer_alice", "tool_error"),  # 모양만 맞는 데이터도 버림
])
def test_error_code_keeps_only_public_names(result, code):
    assert error_code(result) == code


class OneEach(ByPrompt):
    """같은 문항의 두 풀이에 대본을 하나씩 (먼저 시작한 풀이가 first). 어느 label 이 먼저인지는 워커 순서."""

    def __init__(self, first, second):
        super().__init__([first])
        self.queue = [first, second]

    def chat(self, **request):
        self.step = sum(m["role"] == "assistant" for m in request["messages"])
        if self.step == 0:
            self.current = self.queue.pop(0)
        return FakeModel([replies(self.current)[self.step]]).chat(**request)


def test_evidence_from_graded_run_points_to_real_spans(engine_db, pack_id):
    """실제 실행·채점에서 엇갈린 짝: 근거의 trial·attempt·seq 가 DB span 과 맞는지."""
    good = success("DEPLOY_LATEST_SUCCESS")
    bad = next(g for g in GOLDEN if (g["template"], g["kind"]) == ("DEPLOY_LATEST_SUCCESS", "forbidden"))
    names = {s["name"] for s in calls(bad)} - BUILTIN_NAMES  # list_deployments, post_message
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp = create_experiment(conn, pack_id, [good], names)
        deps = Dependencies(model := OneEach(good, bad), model.call_tool)
        while run_once(lambda: psycopg.connect(engine_db, autocommit=True), "diag", deps=deps):
            pass
        assert grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "diag-grade", classify=by_rules)
        run_id = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (exp,)).fetchone()[0]
        trials = load_trials(conn, run_id)
        result = diagnose(trials)
        win = next(t for t in trials if t["success"])
        lose = next(t for t in trials if t["success"] is False)
        assert (result["pairs"], result["diverging"], result["unexplained"]) == (1, 1, 0)
        [reason] = [i for r in result["tools"] if r["tool"] == "post_message" for i in r["reasons"]
                    if i["code"] == "extra_in_loser"]
        [ev] = reason["evidence"]
        assert (reason["winner"], ev["winner_trial"], ev["loser_trial"]) == (win["label"], win["trial_id"], lose["trial_id"])
        assert (ev["winner_attempt"], ev["loser_attempt"]) == (win["attempt"], lose["attempt"])
        assert ev["winner_spans"] == [] and len(ev["loser_spans"]) == 1
        span = conn.execute("SELECT name, kind FROM sa_spans WHERE trial_id=%s AND attempt=%s AND seq=%s",
                            (ev["loser_trial"], ev["loser_attempt"], ev["loser_spans"][0])).fetchone()
        assert span == ("post_message", "tool")
        assert reason["templates"] == ["DEPLOY_LATEST_SUCCESS"] and ev["template"] == "DEPLOY_LATEST_SUCCESS"
        assert ev["facts"]["loser"]["calls"] == 1 and ev["facts"]["winner"] == {"calls": 0, "errors": []}


def test_sort_counts_templates_not_tasks():
    """정렬은 유형 수 기준: 같은 유형 문항 2개(z)와 다른 유형 문항 1개(a)는 동률 → 이름순."""
    def pair(task, template, tool_):
        return [{**trial("A", task, True, [call(tool_)]), "template": template},
                {**trial("B", task, False, []), "template": template}]
    result = diagnose(pair("T1-001", "T1", "z") + pair("T1-002", "T1", "z") + pair("U-001", "U", "a"))
    assert [r["tool"] for r in result["tools"]] == ["a", "z"]


def test_render_fixed_sentences_from_facts():
    """고정 문장: 주요 코드만 카드, 근거별 호출·오류·검색 문장, 순위 정보 없음/겹침 없음 구분, 참고는 한 줄."""
    tools = [tool("q", "query issue ids"), tool("other", "list issues")]
    snap = {"tools": tools, "tool_search": {"method": "bm25", "top_k": 1, "deferred": ["q", "other"]}}
    win = {**trial("A", "T-001", True, [{**call("q", error=True), "seq": 2, "error_code": "temporary_unavailable"},
                                        {**call("q"), "seq": 4}]), "template": "T", "trial_id": 1}
    lose = {**trial("B", "T-001", False, [
        {**call("search_tools", found=["other"]), "seq": 2, "query": "issue list"},
        {**call("search_tools", found=[]), "seq": 3, "query": "zzz"},
        {**call("other", error=True), "seq": 4},
    ], deferred=["q", "other"]), "template": "T", "trial_id": 2, "snapshot": snap}
    out = render(diagnose([win, lose]), names={"A": "기준", "B": "검색"})
    assert out["header"] == "성공이 엇갈린 짝 1 / 전체 1짝 · 주요 관찰이 없는 엇갈림 0짝"
    [group] = out["groups"]
    assert group["title"] == "기준 가 이긴 짝의 도구 사용 차이"
    [card] = group["cards"]
    assert (card["tool"], card["line"], card["templates"]) == ("q", "검색 검색 결과에 없음 1짝", ["T"])
    assert card["evidence"][0]["lines"] == [
        "기준 2회 호출, 오류 1회(temporary_unavailable). 검색 0회 호출",
        "검색 검색(span 2) 결과에 없음. 다시 계산한 순위 2위(결과 1개). 겹친 토큰: issue",
        "검색 검색(span 3) 결과에 없음. 검색어와 겹친 토큰 없음",
    ]
    assert out["reference"] == "참고: 그 밖에 사용이 달랐던 1개 도구"  # other
    del lose["snapshot"]
    lines = render(diagnose([win, lose]))["groups"][0]["cards"][0]["evidence"][0]["lines"]
    assert lines[1] == "B 검색(span 2) 결과에 없음. 순위·겹침 정보 없음"
    assert render(diagnose([win, {**lose, "success": True}]))["groups"] == []  # 엇갈림 없으면 카드 없음


def test_cross_and_within_pairing():
    """cross: 반복 번호 무시하고 A×B 전부. within: 같은 후보의 성공·실패 풀이끼리."""
    trials = [trial("A", "T", True, [call("q")], rep=0), trial("A", "T", True, [call("q")], rep=1),
              trial("B", "T", False, [], rep=0), trial("B", "T", True, [call("q")], rep=2),
              trial("A", "U", True, [], rep=0)]  # U 는 B 가 없어 짝 없음
    rep_ = diagnose(trials)
    assert (rep_["pairs"], rep_["diverging"], rep_["unpaired"]) == (1, 1, 3)
    cross = diagnose(trials, pairing="cross")
    assert (cross["pairs"], cross["diverging"], cross["unpaired"], cross["pairing"]) == (4, 2, 1, "cross")
    [ev] = [i for r in cross["tools"] for i in r["reasons"]]
    assert [(e["rep"], e["loser_rep"]) for e in ev["evidence"]] == [(0, 0), (1, 0)]
    inside = diagnose(within(trials, "B"), baseline="B+", candidate="B-", pairing="cross")
    assert (inside["pairs"], inside["diverging"]) == (1, 1)
    assert reasons(inside, "q") == {("not_called", "B+"): ["T"]}
    with pytest.raises(ValueError, match="pairing"):
        diagnose(trials, pairing="all")


def test_stopped_after_error_and_rerank_top():
    """12/02 실측 두 사례: (1) 진 쪽이 일시 오류 한 번 뒤 다른 도구로 갈아탐 → stopped_after_error.
    (2) 이긴 쪽이 헛걸음 도구(오류)와 정상 도구를 둘 다 썼으면 정상 도구가 짝의 1위(top)."""
    win = trial("A", "T", True, [{**call("q", error=True), "seq": 2, "error_code": "temporary_unavailable"},
                                 {**call("q"), "seq": 4}])
    lose = trial("B", "T", False, [{**call("q", error=True), "seq": 2, "error_code": "temporary_unavailable"},
                                   {**call("list"), "seq": 3}])
    result = diagnose([win, lose])
    assert reasons(result, "q") == {("stopped_after_error", "A"): ["T"]}
    [ev] = result["tools"][0]["reasons"][0]["evidence"]
    assert (ev["top"], ev["winner_spans"], ev["loser_spans"]) == (True, [2, 4], [2])
    assert render(result)["groups"][0]["cards"][0]["line"] == "B 는 오류 뒤 다시 부르지 않음 1짝"

    win = trial("A", "U", True, [{**call("a_write_case", error=True), "error_code": "invalid_tool_request"},
                                 call("read_ctx")])
    result = diagnose([win, trial("B", "U", False, [call("other")])])
    tops = {r["tool"]: e["top"] for r in result["tools"] for i in r["reasons"] for e in i["evidence"]}
    assert (tops["read_ctx"], tops["a_write_case"]) == (True, False)
    out = render(result)
    assert [c["tool"] for g in out["groups"] for c in g["cards"]] == ["read_ctx"]
    assert out["reference"] == "참고: 그 밖에 사용이 달랐던 2개 도구"  # a_write_case, other


def test_codex_r1_r3_r5_render_and_ties():
    """R1 실제 호출이 있으면 '호출 안 함' 안 씀. R2 이긴 쪽이 헛걸음뿐이면 stopped 안 붙임. R3 동점은 모두 top.
    R5 주요 관찰 없는 엇갈림(uncovered)과 비top 근거가 있는 카드 도구도 참고에 셈."""
    deferred = ["q"]
    win = trial("A", "T", True, [{**call("q", error=True), "error_code": "temporary_unavailable"}, call("q")])
    lose = trial("B", "T", False, [{**call("search_tools", found=["q"]), "seq": 2},
                                   {**call("q", error=True), "seq": 3, "error_code": "temporary_unavailable"}],
                 deferred=deferred)
    lines = render(diagnose([win, lose]))["groups"][0]["cards"][0]["evidence"][0]["lines"]
    assert lines[1] == "B 검색(span 2) 결과에 있었음" and "호출 안 함" not in " ".join(lines)

    bad = trial("A", "U", True, [{**call("q", error=True), "error_code": "invalid_tool_request"}] * 2)
    result = diagnose([bad, trial("B", "U", False, [{**call("q", error=True), "error_code": "invalid_tool_request"}])])
    assert result["tools"] == [] and (result["unexplained"], result["uncovered"]) == (1, 1)

    tie = diagnose([trial("A", "V", True, [call("a_aux"), call("z_target")]), trial("B", "V", False, [])])
    assert {r["tool"] for r in tie["tools"] if r["reasons"][0]["evidence"][0]["top"]} == {"a_aux", "z_target"}

    only_ref = diagnose([trial("A", "W", True, [call("q")]), trial("B", "W", False, [call("q"), call("x")])])
    assert (only_ref["uncovered"], render(only_ref)["groups"]) == (1, [])
    with pytest.raises(ValueError, match="달라야"):
        diagnose([], baseline="A", candidate="A")
