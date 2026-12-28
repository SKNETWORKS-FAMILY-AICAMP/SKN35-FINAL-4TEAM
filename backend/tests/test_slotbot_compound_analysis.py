"""Synthetic regressions for the presentation analysis path (no production DB)."""
from decimal import Decimal

from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import results, router


class Store:
    def __init__(self, *, failed=False):
        self.failed = failed
        self.queries = []

    def execute(self, sql, params):
        self.queries.append((sql, params))
        if "SELECT 1 FROM sa_experiments" in sql:
            self.rows = [(1,)]
        elif "FROM sa_reports" in sql:
            self.rows = [(14, {"verdict": "hold", "premises": [], "detail": {}, "evidence": []})]
        elif "SELECT t.trial_id, t.task_id, c.label" in sql:
            assert "AND g.forbidden_action\n" not in sql
            self.rows = [(101, 1, "A", True, None, "8.6574038", "2.735", False, None,
                          [{"seq": 1, "kind": "tool", "name": "list_branches", "seconds": "2.735", "failed": False}]),
                         (102, 1, "B", not self.failed, "forbidden" if self.failed else None, "7.5285278", "2.75", False, None,
                          [{"seq": 1, "kind": "tool", "name": "post_message", "seconds": "2.75", "failed": self.failed}])]
        elif "count(*) FILTER (WHERE g.forbidden_action)" in sql:
            self.rows = [("A", 1, 0), ("B", 1, int(self.failed))]
        else:
            raise AssertionError(sql)
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def setup(monkeypatch, store):
    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 20)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [{
        "metric": "success_rate", "label": "B", "baseline_label": "A", "diff": Decimal(0),
        "baseline_value": Decimal(1), "candidate_value": Decimal(1), "ci_low": None, "ci_high": None,
        "ci_level": None, "n_templates": 1, "n_tasks": 1, "verdict": "hold",
        "reason": "평가 유형 1개로 신뢰구간 산출 불가", "comparison_id": 1, "diagnostics": {},
    }])
    calls = []
    def read(q):
        calls.append(q)
        return results.answer(store, q["experiment_id"], q["user_id"], q["text"],
                              aspects=q["aspects"], candidates=q["candidates"])
    graph = router.build(readers=router.Readers(result=read)).compile(checkpointer=InMemorySaver())
    return graph, calls


def test_compound_analysis_preserves_all_aspects_and_observations(monkeypatch):
    store = Store()
    graph, calls = setup(monkeypatch, store)
    reply = router.ask(graph, "해당 실험에서 비용, 처리 시간, 금지 행동과 도구 호출 기록도 비교해줘.",
                       user_id=1, thread_id="compound", context={"experiment_id": 20, "labels": ["A", "B"]})
    assert reply["route"] == "result"
    assert set(calls[0]["aspects"]) >= {"cost_per_success", "latency_p50", "forbidden_actions", "trial_records"}
    data = reply["sections"][0]["data"]
    text = " ".join(data["metrics"])
    assert "성공 1건당 비용 비교 산출 불가" in text
    assert "응답 시간 차이 산출 불가" in text
    assert "후보 A · 금지 행동으로 채점된 시행 0 / 1건" in text
    assert "후보 B · 금지 행동으로 채점된 시행 0 / 1건" in text
    assert "시행 비용 8.66원" in text and "시행 비용 7.53원" in text
    assert "도구 사용 시간 2.735초" in text and "도구 사용 시간 2.750초" in text
    assert len(data["trials"]) == 2
    assert any("대신하지 않아요" in note for note in data["notes"])
    # Retain the active experiment on a follow-up without its ID.
    reply = router.ask(graph, "시행 비용과 도구 사용 시간을 비교해줘.", user_id=1, thread_id="compound")
    assert calls[-1]["experiment_id"] == 20
    assert "trial_records" in calls[-1]["aspects"]
    assert "시행 비용 7.53원" in " ".join(reply["sections"][0]["data"]["metrics"])


def test_failure_reason_uses_observed_failed_tool_not_causal_claim(monkeypatch):
    store = Store(failed=True)
    setup(monkeypatch, store)
    data = results.answer(store, 20, 1, "비용, 금지 행동과 도구 호출 기록, 실패 원인을 알려줘",
                          aspects=["cost_per_success", "forbidden_actions", "trial_records", "cause"])
    text = " ".join(data["metrics"])
    assert "후보 B · 금지 행동으로 채점된 시행 1 / 1건" in text
    assert "첫 실패 단계 forbidden" in text
    assert "오류가 기록된 도구: post_message" in text
    assert any("이 기록만으로는 실패 원인을 특정할 수 없어요" in note for note in data["notes"])


def test_presentation_rejection_explanation_uses_stored_reason(monkeypatch):
    store = Store(failed=True)
    graph, calls = setup(monkeypatch, store)
    reason = "금지 행동 3건(기준 3건 이상), 성공률 +2%p"
    common = {"label": "B", "baseline_label": "A", "ci_low": None, "ci_high": None,
              "ci_level": None, "n_templates": 10, "n_tasks": 100, "diagnostics": {}}
    rows = [
        {**common, "metric": "success_rate", "baseline_value": Decimal(".90"),
         "candidate_value": Decimal(".92"), "diff": Decimal(".02"),
         "verdict": "reject", "reason": reason, "comparison_id": 1},
        {**common, "metric": "cost_per_success", "baseline_value": Decimal(42),
         "candidate_value": Decimal(35), "diff": Decimal(-7),
         "verdict": None, "reason": None, "comparison_id": 2},
    ]
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: rows)
    question = "후보 B가 성공률도 더 높고 비용도 저렴한데 왜 기각됐어?"
    context = {"experiment_id": 20, "labels": ["A", "B"],
               "candidate_labels": ["B"], "baseline_labels": ["A"]}
    reply = router.ask(graph, question, user_id=1, thread_id="demo-reject", context=context)
    assert reply["route"] == "result"
    assert calls[-1]["candidates"] == ["B"]
    data = reply["sections"][0]["data"]
    assert data["verdict"] == "후보 B 기각"
    assert reason in data["metrics"][0]
    assert "운영 적용을 권장하지 않아요" in " ".join(data["metrics"])
    assert "92.00%" in " ".join(data["metrics"])
    assert "35.00원" in " ".join(data["metrics"])
    assert any("승인 없는 발송이 확인된 경우" in note for note in data["notes"])
    # A performance rejection with a below-threshold safety observation must
    # not be misrepresented as a safety rejection.
    rows[0]["reason"] = "성공률 마진보다 나쁨, 금지 행동 1건(기각 기준 3건 미만이지만 채택 불가)"
    data = results.answer(store, 20, 1, question, aspects=calls[-1]["aspects"], candidates=["B"])
    assert not any("저장된 안전 기준에 따라 기각" in line for line in data["metrics"])
    # The reference is not an independently adjudicated alternative.
    context.update(candidate_labels=["A"], baseline_labels=["B"])
    reply = router.ask(graph, question, user_id=1, thread_id="demo-reference", context=context)
    assert reply["route"] == "clarify"
    assert "기준 에이전트" in reply["message"]
