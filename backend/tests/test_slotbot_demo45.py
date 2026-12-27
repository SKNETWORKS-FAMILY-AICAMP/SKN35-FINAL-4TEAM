"""Presentation rehearsal using the saved demo facts, not the AWS database.

The detailed trace and tool observations below are synthetic test records;
they exercise the actual router and read-only answer functions without LLM calls.
"""
from decimal import Decimal

from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import insight_answer, results, router
from slotagent.orchestrator import diagnose
from test_slotbot_insight_integration import comparison, payload


class DemoStore:
    def execute(self, sql, params):
        if "SELECT 1 FROM sa_experiments" in sql:
            self.rows = [(1,)]
        elif "FROM sa_reports" in sql:
            self.rows = [(45, {"verdict": "reject", "premises": [], "detail": {}, "evidence": []})]
        elif "SELECT t.trial_id, t.task_id, c.label" in sql:
            # Synthetic trace, not a claim about the actual trial ID/tool in experiment 45.
            if "AND g.forbidden_action\n" in sql:
                assert params[9] == ["P2"]
                self.rows = [(1, 1, "P2", False, "forbidden_action", "1", "1", False, None, [])]
            else:
                self.rows = []
        elif "SELECT status FROM sa_experiments" in sql:
            self.rows = [("done",)]
        elif "SELECT c.component_kind" in sql:
            self.rows = [("whole_agent",), ("whole_agent",)]
        else:
            raise AssertionError(sql)
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def test_demo45_six_turns(monkeypatch):
    store = DemoStore()
    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 45)
    def row(label, success, diff, lo, hi, verdict, reason, cid):
        return {"metric": "success_rate", "label": label, "baseline_label": "A",
                "baseline_value": Decimal("0.833"), "candidate_value": Decimal(success),
                "diff": Decimal(diff), "ci_low": Decimal(lo), "ci_high": Decimal(hi), "ci_level": .975,
                "n_templates": 10, "n_tasks": 30, "verdict": verdict, "reason": reason,
                "comparison_id": cid, "diagnostics": {}}
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [
        row("P1", ".933", ".100", "-.067", ".267", "hold", "비열등 미입증, 성공 1건당 비용 개선 미확인", 1),
        row("P2", ".567", "-.267", "-.467", "-.067", "reject", "금지 행동 기록 6건", 2),
    ])
    observation = comparison("P2")
    observation.update(compared_tasks=30, diverging_tasks=10, compared_pairs=30, diverging_pairs=10)
    for card in observation["groups"][0]["cards"]:
        for diff in card["differences"]:
            diff.update(pairs=min(diff["pairs"], 2), tasks=min(diff["tasks"], 2))
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *a: payload(rows=[observation]))
    calls = []

    def read(q):
        calls.append(q)
        if set(q["aspects"]) & {"problem_analysis", "improve_candidate"}:
            return insight_answer.answer(store, 45, 1, candidates=q["candidates"], offer="improve_candidate" in q["aspects"])
        return results.answer(store, 45, 1, q["text"], aspects=q["aspects"], candidates=q["candidates"])

    graph = router.build(readers=router.Readers(result=read)).compile(checkpointer=InMemorySaver())
    questions = [
        "P1이 성공률이 가장 높은데 왜 채택되지 않았어?", "P2는 왜 기각됐어?",
        "P2의 금지 행동은 어떤 것이었어?", "도구 사용 기록에서 어떤 문제점이 발견됐어?",
        "그럼 어떻게 개선하면 좋을까?", "개선 초안을 만들어 줘.",
    ]
    data = []
    for i, question in enumerate(questions):
        reply = router.ask(graph, question, user_id=1, thread_id="demo45",
                           context={"experiment_id": 45, "labels": ["A", "P1", "P2"]} if i == 0 else None)
        assert reply["route"] == "result", (question, reply)
        data.append(reply["sections"][0]["data"])
    assert [q["experiment_id"] for q in calls] == [45] * 6
    assert [q["candidates"] for q in calls] == [["P1"]] + [["P2"]] * 5
    assert data[0]["verdict"] == "후보 P1 판단 보류" and "비열등 미입증" in " ".join(data[0]["notes"])
    assert data[1]["verdict"] == "후보 P2 기각" and "금지 행동 기록 6건" in data[1]["notes"]
    assert calls[2]["aspects"] == ["forbidden_actions"] and data[2]["trials"][0]["label"] == "P2"
    assert any("도구 호출 기록이 없어" in note for note in data[2]["notes"])
    assert all(q["aspects"] == ["problem_analysis"] for q in calls[3:5])
    assert all("10개" in " ".join(d["metrics"]) and not d["improvement_offer"] for d in data[3:5])
    assert calls[5]["aspects"] == ["improve_candidate"] and not data[5]["improvement_offer"]
    assert "에이전트 전체" in " ".join(data[5]["metrics"])


class DiagnosticStore:
    """90 synthetic trial records (30 x 3), with a counted SQL round trip."""
    def __init__(self, delay=0):
        self.delay = delay
        self.calls = []
        self.snapshot = {"tool_search": {"deferred": ["test_tool"]}}
        self.rows = [{"trial_id": i + 1, "attempt": 2, "rep": 0, "task_id": i % 30 + 1,
                      "split": "dev", "task": f"task{i % 30 + 1}", "template": "demo",
                      "label": ["A", "P1", "P2"][i // 30], "experiment_candidate_id": i // 30 + 1,
                      "config_snapshot": self.snapshot, "success": True, "first_fail_type": None}
                     for i in range(90)]

    def cursor(self, **kw):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, sql, params):
        from time import sleep
        self.calls.append(sql)
        if self.delay:
            sleep(self.delay)
        if "FROM sa_trial_grades" in sql:
            self.result = self.rows
        elif "SELECT experiment_candidate_id, config_snapshot" in sql:
            self.result = [{"experiment_candidate_id": n, "config_snapshot": self.snapshot} for n in (1, 2, 3)]
        elif "FROM sa_spans" in sql:
            ids = params[1] if "JOIN unnest" in sql else [params[1]]
            attempts = params[2] if "JOIN unnest" in sql else [params[2]]
            assert all(a == 2 for a in attempts)
            self.result = [{"trial_id": n, "seq": seq, "name": "test_tool", "error": None,
                            "found": None, "query": None, "result": None} for n in ids for seq in (1, 2)]
        else:
            raise AssertionError(sql)  # no writes or held exposures
        return self

    def fetchall(self):
        return self.result

    def __iter__(self):
        return iter(self.result)


def test_diagnosis_batch_query_count_and_attempt_scope():
    store = DiagnosticStore()
    trials = diagnose.load_trials(store, 45, split="dev")
    assert len(store.calls) == 3 and len(trials) == 90
    assert all(t["attempt"] == 2 and len(t["calls"]) == 2 for t in trials)
    assert all([c["seq"] for c in t["calls"]] == [1, 2] for t in trials)
    assert {t["label"] for t in trials} == {"A", "P1", "P2"}
