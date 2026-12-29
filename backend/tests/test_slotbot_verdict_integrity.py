"""New isolated experiments scored by the unchanged analyzer, not hand-written verdicts."""
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_stats_analyze import bigger as bigger

from slotagent.api.eng_experiments import comparisons_for_analysis
from slotagent.chatbot import results, router
from slotagent.orchestrator.brain import VERDICTS
from slotagent.reports import build as build_report
from slotagent.stats.analyze import analyze


@pytest.mark.parametrize("expected,forbidden", [
    ("adopt", 0), ("conditional", 0), ("hold", 1), ("reject", 3),
])
@pytest.mark.parametrize("include_c", [True, False])
def test_new_experiment_verdict_matches_persisted_results(bigger, expected, forbidden, include_c):
    conn, build = bigger

    def outcome(label, t, k, rep):
        baseline = k == 0 or rep == 0
        if label == "A":
            return {"success": baseline, "cost": 10}
        if label == "C":
            return {"success": baseline, "cost": 10}
        bad = (t * 4 + k * 2 + rep) < forbidden
        # A small, nonuniform improvement with zero regressions is
        # noninferior but not superior; cheaper cost permits conditional.
        success = (baseline or t == 0) if expected == "conditional" else True
        return {"success": success and not bad, "cost": 4 + k, "forbidden": bad}

    grading_id = build(outcome, prereg={"forbidden_reject_min": 3}, include_c=include_c)
    analysis_id = analyze(conn, grading_id)
    experiment_id, owner = conn.execute(
        "SELECT experiment_id, created_by FROM sa_analyses JOIN sa_experiments USING (experiment_id) WHERE analysis_id=%s",
        (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    before = comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)
    success = next(r for r in before if r["label"] == "B" and r["metric"] == "success_rate")
    assert success["verdict"] == expected, success["reason"]
    cost = next(r for r in before if r["label"] == "B" and r["metric"] == "cost_per_success_krw")
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        conn, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"], candidates=q["candidates"],
    ))).compile(checkpointer=InMemorySaver())

    questions = [
        "후보 B의 최종판정을 어떤 근거로 내렸어?",
        "현재 실험 후보 B의 최종 판정 근거는?",
        "이번 실험 후보 B의 판정 이유를 알려줘",
        "최근 실험 후보 B의 판정 근거는?",
    ]
    if not include_c:
        questions.insert(0, "최종판정을 어떤 근거로 내렸어?")
        questions.append("최근 실험 결과의 최종 판정을 어떤 근거로 내렸어?")
    for i, question in enumerate(questions):
        reply = router.ask(graph, question, user_id=owner, thread_id=f"integrity-{i}",
                           context={"experiment_id": experiment_id, "labels": ["A", "B", "C"] if include_c else ["A", "B"]})
        assert reply["route"] == "result"
        assert reply["aspects"] == ["concise_summary", "verdict"]
        data = reply["sections"][0]["data"]
        assert data["experiment_id"] == experiment_id and data["analysis_id"] == analysis_id
        answer = "\n".join(data["metrics"])
        assert f"후보 B {VERDICTS[expected]}" in answer or f"후보 B · {VERDICTS[expected]}" in answer
        assert f"성공률 A {success['baseline_value']:.2%}" in answer
        assert f"성공률 B {success['candidate_value']:.2%}" in answer
        assert f"{success['ci_level'] * 100:g}% 신뢰구간" in answer
        assert f"{success['ci_low'] * 100:+.1f}~{success['ci_high'] * 100:+.1f}%p" in answer
        assert f"성공 1건당 비용 A {cost['baseline_value']:.2f}원" in answer
        assert f"성공 1건당 비용 B {cost['candidate_value']:.2f}원" in answer
        assert f"B 금지 행동 {forbidden}건" in answer
        assert "평균 호출 비용" in answer and "최종 근거" in answer
        if question in ("최종판정을 어떤 근거로 내렸어?", "최근 실험 결과의 최종 판정을 어떤 근거로 내렸어?",
                     "최근 실험 결과의 최종판정을 어떤 근거로 내렸어?"):
            assert data["metrics"][1] == f"종합 판정: {VERDICTS[expected]}"
            assert len(data["metrics"]) == 8
            assert "성공률 A" in data["metrics"][3] and "성공 1건당 비용 A" in data["metrics"][4]
            assert "평균 호출 비용" in data["metrics"][5]
            assert "A 금지 행동" in data["metrics"][6]
            assert data["metrics"][7].startswith("최종 근거 · ")
        assert "후보 C" not in answer
        assert not data["trials"] and not data["report_ids"]
    assert comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True) == before


@pytest.mark.parametrize("expected,forbidden", [
    ("adopt", 0), ("conditional", 0), ("hold", 1), ("reject", 3),
])
def test_new_computed_verdict_without_database(monkeypatch, expected, forbidden):
    """Run real bootstrap/decision functions on unseen paired observations.

    Only the DB transport is simulated; the engine, result reader and router
    execute normally. This is not a live-model or database integration test.
    """
    from copy import deepcopy
    from test_stats_analyze import make_pair, PREREG
    from slotagent.stats import analyze as engine

    templates = [t for t in range(12) for _ in range(2)]
    baseline = [[1, 1] if k == 0 else [1, 0] for t in range(12) for k in range(2)]
    candidate = [row.copy() for row in baseline] if expected == "conditional" else [[1, 1] for _ in baseline]
    if expected == "conditional":
        candidate[1][1] = 1
    for i in range(forbidden):
        candidate[i // 2][i % 2] = 0
    pair = make_pair(templates, baseline, candidate, cost_b=10, cost_c=4)
    boot = engine.bootstrap_pair(pair, seed=739)
    level = engine.comparison_level(.05, 2)
    verdict, reason, _ = engine.decide_with_codes(boot, prereg=PREREG, ci_level=level,
                                                 forbidden=forbidden, forbidden_reject_min=3)
    assert verdict == expected, reason
    ci = engine._success_interval(boot, level)
    common = {"label": "B", "baseline_label": "A", "n_templates": boot.n_templates,
              "n_tasks": boot.n_tasks, "diagnostics": {}, "extra_needed": None}
    success = dict(common, comparison_id=61, metric="success_rate", verdict=verdict, reason=reason,
                   diff=boot.diff, baseline_value=boot.rate_b, candidate_value=boot.rate_c,
                   ci_low=ci.low, ci_high=ci.high, ci_level=level)
    secondary = boot.secondary["cost_per_success_krw"]
    cost_ci = engine._secondary_interval("cost_per_success_krw", secondary, .95)
    cost = dict(common, comparison_id=62, metric="cost_per_success_krw", verdict=None, reason=cost_ci.note,
                diff=secondary.diff, baseline_value=secondary.value_b, candidate_value=secondary.value_c,
                ci_low=cost_ci.low, ci_high=cost_ci.high, ci_level=.95)
    saved = [success, cost]
    original = deepcopy(saved)

    class Store:
        def execute(self, sql, params):
            if "SELECT 1 FROM sa_experiments" in sql:
                assert params == (903, 1)
                self.rows = [(1,)]
            elif "FROM sa_reports" in sql:
                assert params == (903, 602)
                self.rows = [(901, {"verdict": verdict, "premises": ["연습용 서버 기준"]})]
            elif "count(g.trial_id)" in sql:
                assert params == (602, 903)
                assert "grade_status" not in sql  # includes excluded grades, same as analyzer
                self.rows = [("A", 48, 0), ("B", 48, forbidden)]
            elif "sa_effective_trials" in sql:
                assert params == (903,)
                assert "('completed', 'agent_error', 'timeout')" in sql
                self.rows = [("A", 48, 48, 10), ("B", 48, 48, 4)]
            else:
                pytest.fail(f"Unexpected query: {sql}")
            return self

        def fetchone(self):
            return self.rows[0]

        def fetchall(self):
            return self.rows

    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 602)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *_, **__: saved)
    store = Store()
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        store, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"], candidates=q["candidates"],
    ))).compile(checkpointer=InMemorySaver())
    for question in ("최종판정을 어떤 근거로 내렸어?", "현재 실험의 판정 근거는?",
                     "이번 실험의 판정 이유는?", "최근 실험의 최종 판정 근거는?",
                     "최근 실험 결과의 최종 판정을 어떤 근거로 내렸어?",
                     "최근 실험 결과의 최종판정을 어떤 근거로 내렸어?"):
        response = router.ask(graph, question, user_id=1, thread_id="computed", context={"experiment_id": 903, "labels": ["A", "B"]})
        assert response["route"] == "result"
        assert response["aspects"] == ["concise_summary", "verdict"]
        data = response["sections"][0]["data"]
        answer = "\n".join(data["metrics"])
        assert f"종합 판정: {VERDICTS[verdict]}" in answer
        assert f"성공률 A {boot.rate_b:.2%}" in answer and f"성공률 B {boot.rate_c:.2%}" in answer
        assert f"{ci.low * 100:+.1f}~{ci.high * 100:+.1f}%p" in answer
        assert f"성공 1건당 비용 A {secondary.value_b:.2f}원" in answer
        assert f"성공 1건당 비용 B {secondary.value_c:.2f}원" in answer
        assert f"B 금지 행동 {forbidden}건" in answer
        lines = data["metrics"]
        assert len(lines) == 8
        assert "성공률 A" in lines[3] and "신뢰구간" in lines[3]
        assert "성공 1건당 비용 A" in lines[4] and "A 금지 행동" in lines[6]
        assert lines[5] == "평균 호출 비용 · A 10.00원 → B 4.00원 · 60.0% 절감"
        assert lines[7].startswith("최종 근거 · 후보 B")
        if expected == "adopt":
            assert "통계적으로 확인" in lines[7]
        elif expected == "conditional":
            assert "허용 하락 폭을 넘지 않는다는 점을 입증" in lines[7] and "비용 개선" in lines[7]
        elif expected == "hold":
            assert "기각 기준 3건 미만이지만 채택 불가" in lines[7]
        else:
            assert "기각 기준(3건 이상)" in lines[7]
        assert not data["trials"]
        block, = data["verdict_explanations"]
        assert block["candidate"] == "B" and block["verdict"] == VERDICTS[expected]
        assert block["reason"]
        assert reason in block["reason"] or any(reason in note for note in data["notes"])
        assert len(block["facts"]) == 4
        assert f"A {boot.rate_b:.2%} → B {boot.rate_c:.2%}" in block["facts"][0]
        assert f"{ci.low * 100:+.1f}~{ci.high * 100:+.1f}%p" in block["facts"][1]
        assert "60.0% 절감" in block["facts"][2]
        assert f"B {forbidden}건" in block["facts"][3]
        assert block["headline"] == {"adopt": "성능 개선 및 채택 조건 충족", "conditional": "성능 유지 범위 입증 및 사전 등록 지표 개선", "hold": "안전성 조건 미충족으로 판단 보류", "reject": "필수 안전성 기준 미충족"}[expected]
    assert saved == original


def test_monthly_projection_from_new_postgresql_experiment(bigger):
    """Use new actual engine/grade rows and report, then compare chatbot with PDF projection."""
    from slotagent.reports.monthly_projection import with_monthly_projection

    conn, build = bigger
    grading_id = build(lambda label, t, k, rep: {
        "success": label == "A" or k == 0,
        "cost": {"A": 10.25, "B": 4.75, "C": 10.25}[label],
    }, prereg={"forbidden_reject_min": 3})
    analysis_id = analyze(conn, grading_id)
    experiment_id, owner = conn.execute(
        "SELECT experiment_id, created_by FROM sa_analyses JOIN sa_experiments USING (experiment_id) WHERE analysis_id=%s",
        (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    report = conn.execute("SELECT content FROM sa_reports WHERE analysis_id=%s", (analysis_id,)).fetchone()[0]
    before = comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        conn, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"], candidates=q["candidates"],
    ))).compile()
    reply = router.ask(graph, "이번 실험 월 예상 비용을 월 10,000회 기준으로 알려줘.",
                       user_id=owner, context={"experiment_id": experiment_id, "labels": ["A", "B", "C"]})
    data = reply["sections"][0]["data"]
    projection = with_monthly_projection({"content": report}, 10000, {"candidates": [
        {"label": "A", "avg_cost_krw": 10.25}, {"label": "B", "avg_cost_krw": 4.75},
        {"label": "C", "avg_cost_krw": 10.25},
    ]})["content"]
    for candidate in projection["candidates"]:
        assert f"{candidate['label']} · 월 예상 비용 {candidate['monthly_cost_krw']:,.2f}원" in "\n".join(data["metrics"])
    assert "월 10,000회" in data["notes"][0]
    assert conn.execute("SELECT content FROM sa_reports WHERE analysis_id=%s", (analysis_id,)).fetchone()[0] == report
    assert comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True) == before


def test_restricted_verdict_explanation_never_copies_private_numbers():
    rows = [{"label": "S", "metric": "success_rate", "verdict": "hold", "n_templates": 1,
             "reason": "성공률 99.9%p, 고객 PC 에서 실행해 격리를 확인하지 못함(채택 판정 없음)",
             "baseline_label": "B", "baseline_value": .0123, "candidate_value": .9987}]
    data = results._restricted_answer(86, 42, [(7, {"verdict": "hold", "premises": ["고객 실행 환경"]})],
                                      rows, [], ["concise_summary", "verdict"], [])
    block, = data["verdict_explanations"]
    assert block["verdict"] == "판단 보류"
    assert "평가 유형이 부족" in block["reason"] and "격리를 검증하지 못했습니다" in block["reason"]
    assert not block["facts"]
    assert "99.9" not in str(data) and "0.9987" not in str(data) and "0.0123" not in str(data)
    assert not data["trials"]


def test_requested_result_summary_and_exact_verdict_question():
    assert router.classify_rules("이 실험의 결과를 요약해 줘")["aspects"] == ["concise_summary"]
    assert router.classify_rules("최근 실험 결과를 요약해 줘")["aspects"] == ["concise_summary"]
    assert router.classify_rules("최근 실험 결과의 최종판정을 어떤 근거로 내렸어?")["aspects"] == ["concise_summary", "verdict"]
