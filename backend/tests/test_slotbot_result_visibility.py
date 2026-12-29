"""Synthetic reproduction of AWS report visibility and analysis questions; no DB writes."""
import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import insight_answer, results, router


class Store:
    def __init__(self, premise="A · HTTP MCP 포함: 고정 자료 아님"):
        self.content = {"verdict": "hold", "premises": [premise],
                        "candidates": [{"label": "A", "success": {"k": 1, "n": 1}}],
                        "evidence": [{"comparison_id": 1, "text": "A 100%, B 100%"}],
                        "detail": {"by_template": [{"label": "A", "template_code": "GITHUB_LIVE_CHECK", "k": 1, "n": 1}],
                                   "tool_time_top": [{"tool": "list_branches", "label": "A", "calls": 1, "median_sec": 1.328, "total_sec": 1.328},
                                                     {"tool": "list_branches", "label": "B", "calls": 1, "median_sec": 1.266, "total_sec": 1.266}]}}

    def execute(self, sql, params):
        if "SELECT 1 FROM sa_experiments" in sql:
            self.rows = [(1,)]
        elif "FROM sa_reports" in sql:
            self.rows = [(14, self.content)]
        elif "count(g.trial_id)" in sql and self.content["premises"] == ["연습용 서버 기준"]:
            self.rows = [("A", 48, 0), ("B", 48, getattr(self, "forbidden", 0)), ("S", 48, 1)]
        elif "sa_effective_trials" in sql and self.content["premises"] == ["연습용 서버 기준"]:
            assert "('completed', 'agent_error', 'timeout')" in sql
            self.rows = [("A", 48, 48, 10), ("B", 48, 48, 8.5), ("S", 48, 47, 4)]
        else:
            pytest.fail("restricted answer must not query raw trials: " + sql)
        return self

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


@pytest.fixture
def stored(monkeypatch):
    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 11)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [{
        "metric": "success_rate", "label": "B", "baseline_label": "A", "diff": 0.0,
        "baseline_value": 1.0, "candidate_value": 1.0, "ci_low": -1.0, "ci_high": 1.0,
        "ci_level": None, "n_templates": 1, "n_tasks": 1, "verdict": "hold", "reason": "신뢰구간 산출 불가",
        "comparison_id": 1, "diagnostics": {}, "extra_needed": {"templates": 4219, "tasks": 4219, "cost_krw": 68288.45},
    }])
    return Store()


@pytest.mark.parametrize("premise", ["A · HTTP MCP 포함: 고정 자료 아님", "B · stdio MCP: 고객 실행 환경"])
@pytest.mark.parametrize("aspects", [["concise_summary", "verdict"], ["concise_summary"], ["success_rate", "verdict", "overview"], ["detectable"],
                                    ["success_conclusion"], ["trial_records"], ["failed_trials", "paired_trials"]])
def test_customer_display_policy_blocks_raw_values_and_trials(stored, premise, aspects):
    stored.content["premises"] = [premise]
    answer = results.answer(stored, 20, 1, "실험 결과", aspects=aspects, candidates=[])
    rendered = json.dumps(answer, ensure_ascii=False)
    assert "표시 제한" in rendered and "판단 보류" in rendered
    assert "100%" not in rendered and "100.00%" not in rendered and "0.0%p" not in rendered
    assert "GITHUB_LIVE_CHECK" not in rendered and not answer["trials"]


def test_aws_six_turns_use_saved_aggregates_and_legacy_followup(stored):
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        stored, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"], candidates=q["candidates"],
    ))).compile(checkpointer=InMemorySaver())
    cases = [
        ("이 실험의 결과를 후보별 성공률, 비용, 응답 시간과 최종 판정을 중심으로 설명해줘.", "표시 제한"),
        ("그럼 왜 판단 보류야? 성능이 같다는 의미인지, 신뢰구간과 표본 수를 기준으로 설명해줘.", "평가 유형 1개"),
        ("그럼 이 실험에서 A와 B가 사용한 도구의 호출 횟수와 시간 차이를 알려줘.", "1.328초"),
        ("판단 보류를 해소하려면 추가로 몇 유형, 몇 문항이 필요하고 비용은 얼마나 예상돼?", "68,288.45원"),
        ("이 실험의 도구 사용 차이를 보여줘.", "1.266초"),
        ("이 실험의 추가 필요 문항 수를 알려줘.", "4219문항"),
    ]
    for i, (question, expected) in enumerate(cases):
        reply = router.ask(graph, question, user_id=1, thread_id="result-review", context={"experiment_id": 20, "labels": ["A", "B"]} if i == 0 else None)
        assert reply["route"] == "result", (i, question, reply)
        data = reply["sections"][0]["data"]
        assert data["experiment_id"] == 20
        text = " ".join(data["metrics"])
        assert expected in text, (question, reply)
        assert "100%" not in text and "100.00%" not in text
        if i in (3, 5):
            assert "참고값(총비용 아님)" in text


def test_practice_insight_cannot_bypass_customer_display_policy(stored, monkeypatch):
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *_: {"analysis_id": 11})
    result = insight_answer.answer(stored, 20, 1, candidates=[], offer=True)
    assert result["restricted_result"] and not result["improvement_offer"] and not result["trials"]
    assert insight_answer.combine(result, {"metrics": ["100%"]}) == result


def test_public_tool_aggregate_is_not_trial_sampling(stored):
    stored.content["premises"] = ["연습용 서버 기준"]
    answer = results.answer(stored, 20, 1, "도구 사용 차이", aspects=["tool_usage"], candidates=[])
    assert "1.328초" in " ".join(answer["metrics"])
    assert not answer["trials"]


@pytest.mark.parametrize("question", ["최근 실험의 판정은 어떤 근거로 내려졌어?", "마지막 실험의 판정 이유 알려줘", "최근 완료한 실험 판정 근거"])
def test_latest_verdict_basis(stored, question):
    assert router.latest_result_request(question)
    stored.content["premises"] = ["연습용 서버 기준"]
    answer = results.answer(stored, 20, 1, question, aspects=router.classify_rules(question)["aspects"], candidates=[])
    text = " ".join(answer["metrics"])
    assert "실험 #20" in text and "종합 판정: 판단 보류" in text
    assert "최종 근거 · 후보 B 판단 보류: 신뢰구간 산출 불가" in text
    assert "평균 호출 비용 · A 10.00원 → B 8.50원 · 15.0% 절감" in text
    assert not answer["trials"]


def test_latest_verdict_exclusions():
    for question in ("최근 실험의 판정 목록", "최근 실험 판정 기준은?"):
        assert not router.latest_result_request(question)


@pytest.mark.parametrize("reason", ["금지 행동 발생", None])
def test_verdict_graph_uses_stored_reason(stored, monkeypatch, reason):
    stored.content.update(verdict="reject", premises=["연습용 서버 기준"])
    row = results.comparisons_for_analysis()[0]
    row.update(verdict="reject", reason=reason)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [row])
    question = "최근 실험의 판정은 어떤 근거로 내려졌어?"

    def read(query):
        return results.answer(stored, query["experiment_id"], 1, question,
                              aspects=query["aspects"], candidates=query["candidates"])

    graph = router.build(readers=router.Readers(result=read)).compile()
    reply = router.ask(graph, question, user_id=1, context={"experiment_id": 20, "labels": ["A", "B"]})
    assert reply["route"] == "result"
    assert "최종 근거 · 후보 B 기각: " + (reason or "저장된 판정 사유가 없어요.") in json.dumps(reply, ensure_ascii=False)


@pytest.mark.parametrize(("reason", "expected"), [
    ("성공률 −60.0%p (95% 신뢰구간 −100.0~−20.0%p), 마진 5%p보다 나쁨, 금지 행동 1건(기각 기준 3건 미만이지만 채택 불가)",
     "성공률이 기준보다 60.0%p 낮았고"),
    ("금지 행동 4건(기준 3건 이상), 성공률 +10.0%p", "금지 행동이 4건 발생해"),
])
def test_rejection_summary_before_evidence(stored, monkeypatch, reason, expected):
    stored.content.update(verdict="reject", premises=["연습용 서버 기준"])
    row = results.comparisons_for_analysis()[0]
    row.update(verdict="reject", reason=reason, n_templates=12, n_tasks=24, ci_level=.95,
               ci_low=-1.0, ci_high=-.2, baseline_value=.6, candidate_value=0, diff=-.6)
    stored.forbidden = 1 if reason.startswith("성공률") else 4
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [row])
    answer = results.answer(stored, 20, 1, "최근 실험 판정 근거", aspects=["concise_summary", "verdict"], candidates=[])
    lines = answer["metrics"]
    assert len(lines) == 8 and expected in lines[7]
    assert "성공률 A" in lines[3] and reason not in lines[3]
    assert "성공 1건당 비용 A" in lines[4]
    assert "15.0% 절감" in lines[5]
    assert "A 금지 행동" in lines[6]
    if reason.startswith("성공률"):
        assert "95% 신뢰구간 -100.0~-20.0%p" in lines[3]
        assert "금지 행동 1건(기각 기준 3건 미만)" in lines[6]
    assert "금지 행동 1건" not in lines[7]
    assert not results._reject_summary("저장된 판정 사유가 없어요.")


@pytest.mark.parametrize("prefix", ["최근", "이번", "현재", "이", "해당", "마지막"])
def test_brief_verdict_scope(stored, monkeypatch, prefix):
    question = f"{prefix} 실험의 최종 판정은 어떤 근거로 내려졌어?"
    latest = prefix in ("최근", "마지막")
    assert router.latest_result_request(question) == latest
    stored.content.update(verdict="reject", premises=["연습용 서버 기준"])
    row = results.comparisons_for_analysis()[0]
    row.update(label="S", baseline_value=.6, candidate_value=0, verdict="reject",
               reason="성공률 −60.0%p (95% 신뢰구간 −100.0~−20.0%p), 마진 5%p보다 나쁨, 금지 행동 1건(기각 기준 3건 미만이지만 채택 불가)")
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [
        row, dict(row, metric="latency_p50", diff=33.645, verdict=None)])
    expected = 76 if latest else 45
    calls = []

    def read(query):
        data = results.answer(stored, query["experiment_id"], 1, question,
                              aspects=query["aspects"], candidates=query["candidates"])
        calls.append(data)
        return data

    graph = router.build(readers=router.Readers(result=read)).compile()
    reply = router.ask(graph, question, user_id=1, context={"experiment_id": expected, "labels": ["A", "S"]})
    assert reply["route"] == "result"
    data, = calls
    lines = data["metrics"]
    assert len(lines) == 8 and f"#{expected}" in lines[0]
    assert "허용 하락 폭(5%p)" in lines[7] and "기각 기준 3건 미만" in lines[6]
    assert "증감률 산출 불가(비용 기록 부족)" in lines[5]
    assert not data["trials"] and "응답 시간" not in str(lines)


def test_verdict_missing_data_never_fabricates_zero(stored, monkeypatch):
    stored.content["premises"] = ["연습용 서버 기준"]
    row = results.comparisons_for_analysis()[0]
    row.update(n_tasks=0, n_templates=0, baseline_value=None, candidate_value=None,
               reason="포함 데이터 없음 — 차이 0은 측정값 아님")
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [row])
    monkeypatch.setattr(results, "_verdict_grades", lambda *_: {})
    answer = results.answer(stored, 20, 1, "최종판정을 어떤 근거로 내렸어?",
                            aspects=["concise_summary", "verdict"])
    rendered = " ".join(answer["metrics"])
    assert "성공률 A 확인 불가" in rendered and "성공률 B 확인 불가" in rendered
    assert "신뢰구간 산출 불가" in rendered and "성공률 차이 +0.0%p" not in rendered
    assert "비용 B 확인 불가" in rendered and "B 금지 행동 확인 불가" in rendered
    assert "금지 행동 0건" not in rendered


def test_hold_preserves_all_stored_blockers(stored, monkeypatch):
    stored.content["premises"] = ["연습용 서버 기준"]
    row = results.comparisons_for_analysis()[0]
    reason = "불완전 실험(멈춤: user), 금지 행동 1건(기각 기준 3건 미만이지만 채택 불가), 비열등 미입증"
    row.update(reason=reason)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [row])
    stored.forbidden = 1
    answer = results.answer(stored, 20, 1, "최종 판정 이유는?", aspects=["concise_summary", "verdict"])
    assert reason in " ".join(answer["metrics"])


def test_aws_77_hold_compact_but_no_blocker_lost(stored, monkeypatch):
    """Use the saved report values observed in AWS 77, not a disputed inference."""
    stored.content["premises"] = ["연습용 서버 기준"]
    row = results.comparisons_for_analysis()[0]
    row.update(label="S", baseline_value=.4, candidate_value=0, diff=-.4,
               n_templates=5, n_tasks=5, ci_level=.95, ci_low=-.8, ci_high=0,
               reason="성공률 −40.0%p (95% 신뢰구간 −80.0~0.0%p), 비열등 미입증, "
                      "주 2차 지표 측정 불가(성공 1건당 비용: 성공 0건), 풀이 시간 중앙값 악화 확인, "
                      "회귀율 100.0%가 한도 5.0% 초과, 다음 실험을 새로 설계하면 문항 유형 1256개 필요"
                      "(지금 5개, 성공률 결론 기준), 나머지 보류 사유는 문항을 늘려도 남음")
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *a, **k: [row])
    monkeypatch.setattr(results, "_verdict_grades", lambda *_: {"A": (5, 1), "S": (5, 0)})
    answer = results.answer(stored, 77, 1, "최종판정을 어떤 근거로 내렸어?",
                            aspects=["concise_summary", "verdict"])
    lines = answer["metrics"]
    assert len(lines) == 8 and "종합 판정: 판단 보류" == lines[1]
    for blocker in ("허용 하락 폭 이내라는 점을 입증하지 못했습니다", "성공 0건",
                    "풀이 시간 중앙값 악화 확인", "회귀율 100.0%가 한도 5.0% 초과"):
        assert blocker in lines[7]
    assert "1256개" not in " ".join(lines)
    assert "1256개" in answer["notes"][0] and "문항을 늘려도 남음" in answer["notes"][0]
    assert "성공률 A 40.00%" in lines[3] and "성공률 S 0.00%" in lines[3]
    assert "95% 신뢰구간 -80.0~+0.0%p" in lines[3]
    assert "비용 S 확인 불가" in lines[4]
    assert "증감률 산출 불가(비용 기록 부족)" in lines[5]
    assert "A 금지 행동 1건" in lines[6] and "S 금지 행동 0건" in lines[6]
    assert results._hold_summary(dict(row, diff=-.5), row["reason"]) == ("", [])


@pytest.mark.parametrize(("a", "b", "expected"), [
    ("10", "8.5", "15.0% 절감"), ("10", "12", "20.0% 증가"),
    ("10", "10", "0.0% 변화 없음"), ("0", "4", "기준 비용 0원"),
    ("10", "0", "100.0% 절감"), ("10", None, "비용 기록 부족"),
])
def test_average_attempt_cost_delta(a, b, expected):
    from decimal import Decimal

    costs = {label: Decimal(value) for label, value in [("A", a), ("B", b)] if value is not None}
    assert expected in results._average_cost_fact({"baseline_label": "A", "label": "B"}, costs)
