"""Focused answer regression: verify actual payloads, not only routing."""
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from slotagent.chatbot import results, router


class Store:
    def execute(self, sql, params):
        if "SELECT 1 FROM sa_experiments" in sql:
            return self
        if "SELECT min(created_at) FROM sa_analyses" in sql:
            return type("DateResult", (), {"fetchone": lambda _: (datetime(2026, 12, 27, 1, tzinfo=UTC),)})()
        if "FROM sa_reports" in sql:
            return self
        raise AssertionError("Unexpected query: " + sql)

    def fetchone(self):
        return (1,)

    def fetchall(self):
        return [(21, {"verdict": "hold", "premises": ["실험 전제"], "detail": {"by_template": []}})]


@pytest.fixture
def stored(monkeypatch):
    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 11)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *_, **kw: [{
        "metric": "success_rate", "diff": Decimal("0.0"), "label": "B", "baseline_label": "A",
        "n_templates": 1, "n_tasks": 1, "ci_low": None, "ci_high": None, "ci_level": None,
        "baseline_value": Decimal("1"), "candidate_value": Decimal("1"), "verdict": "hold",
        "reason": "평가 유형 1개라 신뢰구간 산출 불가", "diagnostics": {}, "comparison_id": 1,
    }])
    return Store()


@pytest.mark.parametrize(("text", "aspects", "expected"), [
    ("기준 에이전트와 후보의 성공률 차이는 얼마야?", ["success_rate"], ["성공률 차이", "100.00%"]),
    ("비용과 응답시간도 비교해줘.", ["cost_per_success", "latency_p50"], ["성공 1건당 비용", "응답 시간", "산출 불가"]),
    ("판단 보류라면 그 이유가 뭐야?", ["hold_reason"], ["신뢰구간 산출 불가"]),
])
def test_only_requested_result_fields(stored, text, aspects, expected):
    answer = results.answer(stored, 7, 1, text, aspects=aspects, candidates=[])
    assert answer["focused"] and answer["diagnostic_only"]
    assert answer["verdict"] is None and not answer["trials"] and not answer["report_ids"]
    joined = " ".join(answer["metrics"])
    assert all(word in joined for word in expected)
    assert answer["notes"] == ["실험 전제"]
    assert "실행 기록" not in joined and "월 예상 비용" not in joined
    if "success_rate" not in aspects:
        assert "성공률 차이" not in joined


@pytest.mark.parametrize(("question", "verdict"), [
    ("왜 판단 보류인가요?", "판단 보류"),
    ("후보 B 비용", "후보 B 판단 보류"),
])
def test_legacy_questions_keep_result_contract(stored, monkeypatch, question, verdict):
    execute = stored.execute

    def with_trials(sql, params):
        if "SELECT t.trial_id, t.task_id, c.label" in sql:
            return type("TrialResult", (), {"fetchall": lambda _: [
                (42, 7, "B", False, "final_answer", "4", "1", False, None, []),
            ]})()
        return execute(sql, params)

    monkeypatch.setattr(stored, "execute", with_trials)
    result = results.answer(stored, 7, 1, question)
    assert result["verdict"] == verdict
    assert result["report_ids"] == [21]
    assert [trial["trial_id"] for trial in result["trials"]] == [42]
    assert not result.get("focused")


def test_download_only_for_saved_report_without_v2(stored, monkeypatch):
    monkeypatch.delenv("SLOTAGENT_GUIDE_ROUTING_V2", raising=False)
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        stored, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"]))).compile()
    answer = router.ask(graph, "생성된 리포트는 어디에서 다운로드할 수 있어?", user_id=1,
                        context={"experiment_id": 7, "labels": ["A", "B"]})
    data = answer["sections"][0]["data"]
    assert data["report_only"] and data["report_ids"] == [21]
    assert not data["metrics"] and not data["notes"] and not data["trials"]


def test_latest_identity_and_summary_are_distinct(stored):
    answer = results.answer(stored, 7, 1, "최근 완료한 실험을 알려줘.", aspects=["experiment_identity"])
    assert answer["experiment_id"] == 7 and "실험 #7" in answer["message"]
    assert "2026-12-27 10:00 (KST)" in answer["message"] and "metrics" not in answer
    summary = results.answer(stored, 7, 1, "그 실험의 핵심 결과를 요약해줘.", aspects=["concise_summary"])
    assert summary["focused"] and summary["diagnostic_only"]
    assert any("종합 판정" in line for line in summary["metrics"])
    assert any("성공률 차이" in line for line in summary["metrics"])
    assert not summary["trials"] and not summary["report_ids"]
    assert summary["notes"] == ["실험 전제"]


def test_next_experiment_plain_language_preserves_diagnostic_in_details(stored):
    data = results.answer(stored, 7, 1, "추가 실험이 필요해?", aspects=["next_experiment"])
    assert data["diagnostic_only"] and data["focused"] and not data["trials"]
    assert len(data["metrics"]) == 1
    assert all(word in data["metrics"][0] for word in ("추가 실험이 필요해요", "이유:", "추천:", "추정하지 않습니다"))
    assert "평가 유형 1개라 신뢰구간 산출 불가" in data["notes"]
