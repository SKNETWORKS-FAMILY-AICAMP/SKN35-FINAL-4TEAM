from decimal import Decimal
from unittest.mock import Mock

import pytest
from conftest import load
from test_eng_completion import grading, run
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.contracts import validate
from slotagent.reports import _monthly_costs, _observed_risks, build, pdf
from slotagent.stats.analyze import analyze


def test_monthly_cost_uses_average_of_attempts_and_preserves_missing():
    conn = Mock()
    volume, measurements = Mock(), Mock()
    volume.fetchone.return_value = (3000,)
    measurements.fetchall.return_value = [(1, 3, 3, Decimal("1.72")), (2, 3, 3, Decimal("1.40")),
                                           (3, 3, 2, Decimal("0.50")), (4, 1, 1, Decimal("0"))]
    conn.execute.side_effect = [volume, measurements]
    candidates = {i: {"label": label} for i, label in enumerate("ABCD", 1)}
    premises = []
    _monthly_costs(conn, 42, candidates, premises)
    assert candidates[1]["monthly_cost_krw"] == 5160
    assert candidates[2]["monthly_cost_krw"] == 4200
    assert "monthly_cost_krw" not in candidates[3]
    assert candidates[4]["monthly_cost_krw"] == 0
    assert "2/3" in premises[-1]


def test_missing_volume_does_not_invent_cost():
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = (None,)
    candidates, premises = {1: {"label": "A"}}, []
    _monthly_costs(conn, 42, candidates, premises)
    assert "monthly_cost_krw" not in candidates[1]
    assert conn.execute.call_count == 1
    assert "월 호출 수 미입력" in premises[0]


def test_risks_are_based_on_observed_grades_and_have_references():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("A", 0, None, 0, None), ("B", 2, 12, 1, 13)]
    evidence = []
    risks = _observed_risks(conn, 42, evidence)
    assert risks == ["B · 범위 밖 시행 2건 (대표 시행 #12)", "B · 금지 행동 기록 1건 (대표 시행 #13)"]
    assert [item["trial_id"] for item in evidence] == [12, 13]


def test_pdf_monthly_cost_and_risk_labels(monkeypatch):
    content = load("grading_analysis_report.json")["report_content"][0]
    validate("report_content", content)
    texts = []
    original = pdf.Paragraph

    def capture(text, *args, **kwargs):
        texts.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    assert pdf.render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content}).startswith(b"%PDF-")
    assert "월 비용 영향 (예상)" in texts
    assert any("기준 대비 -960.00원" in text for text in texts)
    assert "위험 요인" in texts


def test_real_report_projects_recorded_cost_and_reports_limited_sample(experiment):
    conn, ids = experiment
    conn.execute("""UPDATE sa_agents SET expected_monthly_calls=3000 WHERE agent_id=(
        SELECT v.agent_id FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
        WHERE e.experiment_id=%s)""", (ids["experiment"],))
    run(conn, *ids["trials"])
    analysis_id = analyze(conn, grading(conn, ids))
    report = build(conn, analysis_id, "unified")
    actual = dict(conn.execute("""SELECT ec.label, t.cost_krw FROM sa_trials t
      JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
      WHERE t.experiment_id=%s AND t.status='finished'""", (ids["experiment"],)).fetchall())
    for candidate in report["candidates"]:
        assert candidate["monthly_cost_krw"] == pytest.approx(float(actual[candidate["label"]] * 3000))
    assert any("신뢰구간 산출 불가" in risk for risk in report["risks"])
    assert build(conn, analysis_id, "unified") == report
