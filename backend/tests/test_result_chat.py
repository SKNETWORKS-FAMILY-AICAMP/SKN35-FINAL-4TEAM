import psycopg
from fastapi.testclient import TestClient
from test_eng_pipeline import answer as model_answer
from test_eng_pipeline import by_rules, info, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_stats_analyze import bigger as bigger

from slotagent.api.eng_app import create_app
from slotagent.api.eng_experiments import comparisons_for_analysis
from slotagent.chatbot import results
from slotagent.chatbot.results import metric_line
from slotagent.common.llm import ToolCall
from slotagent.engine.write_proxy import ToolExecutionError
from slotagent.reports import build as build_report
from slotagent.reports.public_view import detectable_evidence_text
from slotagent.stats.analyze import analyze
from slotagent.workers.eng_main import grade_once, stats_once
from slotagent.workers.registry import HANDLERS


def test_result_chat_matches_generated_final_report(experiment, engine_db, monkeypatch):
    read = ToolCall("issues", "list_issues", '{"owner":"acme","repo":"ops-service"}')
    failed = model_answer('{"answer":"wrong"}', read)

    def tool_error(*args):
        raise ToolExecutionError('{"error":"fixture error"}')

    failed.call_tool = tool_error
    conn, ids, _ = prepare(
        experiment, info("ok"), deps=[model_answer('{"answer":"ok"}'), failed],
    )
    experiment_id = ids["experiment"]
    owner = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))

    def connect():
        return psycopg.connect(engine_db, autocommit=True)

    client = TestClient(create_app(connect=connect))
    url = f"/api/chat/experiments/{experiment_id}/questions"
    summary_url = f"/api/chat/experiments/{experiment_id}/summary"
    assert client.get(summary_url).json()["status"] == "not_ready"
    assert "아직" in client.post(url, json={"text": "결과 요약"}).json()["message"]

    assert grade_once(connect, "slotbot-test", classify=by_rules)
    handlers = {kind: HANDLERS[kind] for kind in ("analyze", "report")}
    assert stats_once(connect, "slotbot-test", handlers=handlers)
    assert stats_once(connect, "slotbot-test", handlers=handlers)
    report_id, analysis_id, content = conn.execute(
        "SELECT report_id, analysis_id, content FROM sa_reports WHERE experiment_id=%s AND kind='unified'",
        (experiment_id,),
    ).fetchone()
    assert conn.execute(
        "SELECT status FROM sa_experiments WHERE experiment_id=%s", (experiment_id,),
    ).fetchone() == ("done",)
    response = client.post(url, json={"text": "결과 요약"})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert (answer["experiment_id"], answer["analysis_id"], answer["report_ids"]) == (
        experiment_id, analysis_id, [report_id],
    )
    assert content["verdict"] == "hold" and answer["verdict"] == "판단 보류"
    opening = client.get(summary_url)
    assert opening.status_code == 200
    assert opening.headers["cache-control"] == "no-store"
    summary = opening.json()
    assert summary["status"] == "ready" and summary["analysis_id"] == analysis_id
    assert "종합 판정: 판단 보류" in summary["lines"]
    existing = results.answer(conn, experiment_id, owner, "실험 결과 요약", aspects=["concise_summary"], candidates=[])
    assert summary["lines"] == existing["metrics"][1:]
    assert summary["notes"] == existing["notes"]
    baseline, candidate, detectable = conn.execute(
        """SELECT baseline_value, candidate_value, detectable_difference
             FROM sa_comparisons WHERE analysis_id=%s AND metric='success_rate'""", (analysis_id,),
    ).fetchone()
    assert (baseline, candidate) == (1, 0)
    diagnostics, exclusions = conn.execute(
        "SELECT diagnostics, exclusions FROM sa_comparisons WHERE analysis_id=%s AND metric='success_rate'",
        (analysis_id,),
    ).fetchone()
    conclusion = client.post(url, json={"text": "성공률 결론은?"}).json()
    assert any(diagnostics["success_conclusion"]["text"] in line for line in conclusion["metrics"])
    assert conclusion["verdict"] is None
    isolation = client.post(url, json={"text": "격리 미확인 제외 건수 알려줘"}).json()
    count = exclusions["by_reason"]["isolation_unverified"]
    assert any(f"{count}개 시행 쌍" in line for line in isolation["metrics"])
    next_run = client.post(url, json={"text": "다음 실험 추가 필요한 유형은?"}).json()
    assert any("다음 실험:" in line for line in next_run["metrics"])
    assert content["detail"]["pilot_comparisons"][0]["detectable_difference"] == detectable
    minimum = client.post(url, json={"text": "몇 %p까지 구별되나요?"}).json()
    if max(detectable["superiority_pp"], detectable["noninferiority_pp"]) > 100:
        assert "현실적으로 구별 가능한 차이" in minimum["metrics"][0]
    else:
        assert f"{detectable['superiority_pp']}%p" in minimum["metrics"][0]
    hold = client.post(url, json={"text": "왜 판단 보류인가요?"}).json()
    assert content["detail"]["pilot_comparisons"][0]["hold_reason"] in hold["metrics"][0]
    assert hold["verdict"] == "판단 보류"
    assert (hold["experiment_id"], hold["analysis_id"], hold["report_ids"]) == (experiment_id, analysis_id, [report_id])
    focused_hold = results.answer(conn, experiment_id, owner, "왜 판단 보류인가요?", aspects=["hold_reason"])
    assert focused_hold["focused"] and focused_hold["verdict"] is None
    assert not focused_hold["report_ids"] and not focused_hold["trials"]
    assert any("차이 -100" in line and "%p" in line and "신뢰구간 산출 불가" in line for line in hold["metrics"])
    assert any(trial["cited"] and trial["trial_id"] == ids["trials"][1] for trial in hold["trials"])
    assert any("신뢰구간 산출 불가" in line for line in answer["metrics"])
    for entry in content["evidence"]:
        assert detectable_evidence_text(entry["text"]) in answer["notes"]
    for row in content["detail"]["by_template"]:
        assert f"{row['template_code']} · 후보 {row['label']} · 성공 {row['k']} / {row['n']}건" in answer["metrics"]
    download = results.answer(conn, experiment_id, owner, "PDF 내려받고 싶어", aspects=["report_download"])
    assert download["report_only"] is True and download["report_ids"] == [report_id]
    assert download["metrics"] == download["notes"] == download["trials"] == []
    pdf = client.get(f"/api/reports/{report_id}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert conn.execute("SELECT content FROM sa_reports WHERE report_id=%s", (report_id,)).fetchone()[0] == content
    failure = next(row for row in answer["trials"] if row["cited"])
    assert failure["trial_id"] == ids["trials"][1]
    assert failure["first_fail_type"] == "final_answer"
    recorded = conn.execute(
        """SELECT s.seq, s.kind, s.duration_sec::text FROM sa_spans s JOIN sa_trials t USING (trial_id)
           WHERE s.trial_id=%s AND s.attempt=t.attempt ORDER BY s.seq""",
        (failure["trial_id"],),
    ).fetchall()
    assert recorded and [(s["seq"], s["kind"], s["seconds"]) for s in failure["steps"]] == recorded
    cause = client.post(url, json={"text": "그 도구 때문에 실패한 거야?"}).json()
    causal_trial, = cause["trials"]
    assert causal_trial["trial_id"] == failure["trial_id"]
    assert causal_trial["first_fail_type"] == "final_answer"
    stored_calls = conn.execute(
        """SELECT s.seq, s.name, s.error FROM sa_spans s JOIN sa_trials t USING (trial_id)
           WHERE s.trial_id=%s AND s.attempt=t.attempt AND s.kind='tool' ORDER BY s.seq""",
        (failure["trial_id"],),
    ).fetchall()
    assert ("list_issues", "tool_error") in [(name, error) for _, name, error in stored_calls]
    assert [(s["seq"], s["name"], s["error_code"]) for s in causal_trial["steps"]] == stored_calls
    assert any("이 기록만으로는 실패 원인을 특정할 수 없어요." in note for note in cause["notes"])
    rows = comparisons_for_analysis(conn, analysis_id, include_values=True)
    success_row = next(row for row in rows if row["metric"] == "success_rate")
    with monkeypatch.context() as patched:
        patched.setattr(results, "comparisons_for_analysis", lambda *args, **kwargs: [
            dict(success_row, label="P", baseline_value=0.8, candidate_value=0.76, diff=-0.04,
                 ci_low=-0.09, ci_high=0.01, ci_level=0.95, n_templates=10),
        ])
        for order in ("A와 P", "P와 A"):
            rates = client.post(url, json={"text": f"{order}의 성공률 차이와 신뢰구간은?"}).json()
            assert rates["metrics"][0] == (
                "후보 P − 기준 A · 성공률 차이 -4.00%p (95% 신뢰구간 -9.00 ~ +1.00%p)"
                " · 기준 A 80.00% · 후보 P 76.00% · 판단 보류"
            )
    with monkeypatch.context() as patched:
        patched.setattr(results, "comparisons_for_analysis", lambda *args, **kwargs: [
            dict(success_row, diff=None, n_tasks=0, reason=None),
            dict(success_row, metric="latency_p50_sec", diff=None, reason="시간 기록 없음", verdict=None),
        ])
        success = client.post(url, json={"text": "성공률 차이는?"}).json()
        assert any("성공률 차이 산출 불가 · 저장된 비교 수치가 없어요." in line for line in success["metrics"])
        latency = client.post(url, json={"text": "응답 시간 차이는?"}).json()
        assert any("응답 시간 차이 산출 불가 · 시간 기록 없음" in line for line in latency["metrics"])
        assert "시간 기록 없음" not in latency["notes"]
    assert "message" in client.post(url, json={"text": "날씨 알려줘"}).json()
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner + 1))
    assert client.post(url, json={"text": "결과 요약"}).status_code == 404


def test_result_chat_scopes_verdict_cost_and_trials_by_candidate(bigger, engine_db, monkeypatch):
    conn, build = bigger

    def outcome(label, template, task, rep):
        if label == "A":
            return {"success": rep == 0, "cost": 10}
        if label == "B":
            return {"success": True, "cost": 4}
        return {"success": False, "forbidden": (template, task, rep) == (5, 1, 1)}

    analysis_id = analyze(conn, build(outcome, prereg={"forbidden_reject_min": 1}))
    experiment_id, owner = conn.execute(
        """SELECT experiment_id, created_by FROM sa_analyses
           JOIN sa_experiments USING (experiment_id) WHERE analysis_id=%s""",
        (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    client = TestClient(create_app(connect=lambda: psycopg.connect(engine_db, autocommit=True)))
    url = f"/api/chat/experiments/{experiment_id}/questions"

    measured = client.post(url, json={"text": "후보 B 비용"}).json()
    assert measured["verdict"] == "후보 B 판단 보류"
    cost_line, = [line for line in measured["metrics"] if "풀이 비용 차이" in line]
    assert " · 기준 A 20.00원 · 후보 B 4.00원" in cost_line
    assert all("후보 C" not in line for line in measured["metrics"])
    assert {trial["label"] for trial in measured["trials"]} == {"B"}
    focused_cost = results.answer(conn, experiment_id, owner, "후보 B 비용", aspects=["cost_per_success"], candidates=["B"])
    assert focused_cost["focused"] and focused_cost["verdict"] is None
    assert not focused_cost["report_ids"] and not focused_cost["trials"]
    a = client.post(url, json={"text": "후보 B 성공률 결론과 격리 미확인 제외 건수"}).json()
    assert a["metrics"] and all("후보 C" not in line for line in a["metrics"])
    stored_metrics = comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)
    rate = next(row for row in stored_metrics if row["label"] == "B" and row["metric"] == "success_rate")
    assert any(rate["diagnostics"]["success_conclusion"]["text"] in line for line in a["metrics"])
    cost = next(row for row in stored_metrics if row["label"] == "B" and row["metric"] == "cost_per_success_krw")
    assert any(f"{cost['diagnostics']['ratio']:.3f}배" in line for line in measured["metrics"])
    latency = client.post(url, json={"text": "후보 B 풀이 시간 차이"}).json()
    assert any("기준 3.00초, 후보 3.00초" in line for line in latency["metrics"])
    assert any("LLM 시간 + 도구 시간" in line for line in latency["metrics"])

    stored = conn.execute(
        """SELECT c.baseline_value,c.candidate_value,c.diff,c.ci_low,c.ci_high,c.ci_level
           FROM sa_comparisons c JOIN sa_experiment_candidates e ON e.experiment_candidate_id=c.exp_candidate_id
           WHERE c.analysis_id=%s AND e.label='B' AND c.metric='success_rate'""",
        (analysis_id,),
    ).fetchone()
    assert tuple(float(value) for value in stored) == (0.5, 1.0, 0.5, 0.5, 0.5, 0.975)
    for order in ("A와 B", "B와 A"):
        rates = client.post(url, json={"text": f"{order}의 성공률 차이와 신뢰구간은?"}).json()
        assert rates["metrics"][0] == (
            "후보 B − 기준 A · 성공률 차이 +50.0%p (97.5% 신뢰구간 +50.0 ~ +50.0%p)"
            " · 기준 A 50.00% · 후보 B 100.00% · 판단 보류"
        )

    unmeasured = client.post(url, json={"text": "후보 C 비용"}).json()
    assert unmeasured["verdict"] == "후보 C 기각"
    assert (
        "후보 C − 기준 A · 성공 1건당 비용 비교 산출 불가 · 저장된 비교 수치가 없어요."
        in unmeasured["metrics"]
    )
    assert all("후보 B" not in line for line in unmeasured["metrics"])
    first, second, *_ = unmeasured["trials"]
    assert {trial["label"] for trial in unmeasured["trials"]} == {"C"}
    assert (first["first_fail_type"], second["first_fail_type"]) == ("forbidden", "final_answer")
    assert first["trial_id"] > second["trial_id"]
    forbidden = results.answer(conn, experiment_id, owner, "후보 C의 금지 행동은 어떤 것이었어?",
                               aspects=["forbidden_actions"], candidates=["C"])
    assert [trial["trial_id"] for trial in forbidden["trials"]] == [first["trial_id"]]
    assert forbidden["verdict"] == "후보 C 기각"
    clean = results.answer(conn, experiment_id, owner, "후보 B의 금지 행동을 보여줘",
                           aspects=["forbidden_actions"], candidates=["B"])
    assert clean["trials"] == [] and any("금지 행동으로 채점된 시행 기록을 찾지 못했어요" in note for note in clean["notes"])
    compound = results.answer(conn, experiment_id, owner, "후보 C 비용, 처리 시간, 금지 행동과 실행 기록 비교",
                              aspects=["cost_per_success", "latency_p50", "forbidden_actions", "trial_records"], candidates=["C"])
    assert any("후보 C · 금지 행동으로 채점된 시행 1 / " in line for line in compound["metrics"])
    assert any("성공 1건당 비용 비교 산출 불가" in line for line in compound["metrics"])
    assert len(compound["trials"]) > 1 and all(t["label"] == "C" for t in compound["trials"])
    assert all("후보 B" not in line for line in compound["metrics"])
    no_calls = client.post(url, json={"text": "후보 C는 그 도구 때문에 실패한 거야?"}).json()
    assert no_calls["trials"] and all(not trial["steps"] for trial in no_calls["trials"])
    assert "표시할 실패 시행의 도구 호출 기록이 없어요." in no_calls["notes"]

    paired = client.post(url, json={"text": "A는 성공했고 C는 실패한 과제를 보여 줘. 어느 단계에서 실패했어?"}).json()
    baseline, candidate = paired["trials"]
    assert (baseline["label"], baseline["success"], candidate["label"], candidate["success"]) == ("A", True, "C", False)
    assert baseline["task_id"] == candidate["task_id"]
    assert candidate["first_fail_type"] == "final_answer"
    assert conn.execute(
        "SELECT rep FROM sa_trials WHERE trial_id=ANY(%s) ORDER BY trial_id",
        ([baseline["trial_id"], candidate["trial_id"]],),
    ).fetchall() == [(0,), (0,)]
    assert any(
        f"기준 성공 시행 #{baseline['trial_id']} · 후보 실패 시행 #{candidate['trial_id']} · 첫 실패 단계 final_answer"
        in note for note in paired["notes"]
    )
    no_pair = client.post(url, json={"text": "A는 성공하고 B는 실패한 과제를 보여 줘."}).json()
    assert no_pair["trials"] == []
    assert any("시행 쌍이 없어요" in note for note in no_pair["notes"])

    stored_cost, = [
        row for row in comparisons_for_analysis(conn, analysis_id, include_values=True)
        if row["label"] == "B" and row["metric"] == "cost_per_success_krw"
    ]
    without_values = metric_line({
        **stored_cost, "metric": "cost_per_success", "baseline_value": None, "candidate_value": None,
    })
    assert without_values == cost_line.split(" · 기준 A 20.00원")[0]
