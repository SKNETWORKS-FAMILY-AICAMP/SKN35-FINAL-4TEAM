import json
import os
import subprocess

import psycopg
from conftest import ROOT
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, drain_platform_trials, prepare_database
from intake_demo_support import demo_db as demo_db
from reportlab.platypus import Paragraph

from slotagent.api.eng_app import create_app
from slotagent.common.contracts import validate
from slotagent.reports.interpretation import build_result_interpretation


def test_file_spec_to_final_report(demo_db, monkeypatch, tmp_path):
    """Exercise the API, worker, grading and report with an isolated DB and fake model."""
    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack_id = prepare_database(conn, monkeypatch)
    client = TestClient(create_app(connect))
    experiment_id = create_draft(client, pack_id)
    response = client.post(f"/api/experiments/{experiment_id}/run")
    assert response.status_code == 200, response.text
    drain_platform_trials(connect)

    status_response = client.get(f"/api/experiments/{experiment_id}/status")
    assert status_response.status_code == 200, status_response.text
    status = status_response.json()
    assert status["status"] == "done"
    assert status["trials"]["finished"] == status["trials_total"] > 0

    response = client.get(f"/api/experiments/{experiment_id}/results?final=true")
    assert response.status_code == 200, response.text
    reports = response.json()["reports"]
    assert len(reports) == 1 and reports[0]["kind"] == "unified"
    report = client.get(f"/api/reports/{reports[0]['report_id']}")
    assert report.status_code == 200, report.text
    payload = report.json()
    content = payload["content"]
    assert content["comparison_table"]
    interpretation = payload["interpretation"]
    validate("api", payload, part="report_response")
    assert interpretation == build_result_interpretation(content)
    assert interpretation["status"] == "available"
    assert interpretation["pairs"]
    drawn = []
    original_draw = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.append(self.getPlainText())
        return original_draw(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    pdf = client.get(f"/api/reports/{reports[0]['report_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert "종합 결과 해석" in drawn
    assert interpretation["summary"] in drawn
    assert all(sentence.replace("−", "-") in drawn for sentence in interpretation["executive_summary"])
    for pair in interpretation["pairs"]:
        assert all(observation.replace("−", "-") in drawn for observation in pair["observations"])
    counts = {}
    for row in content["detail"]["by_template"]:
        counts[row["label"]] = counts.get(row["label"], 0) + row["n"]
    assert counts
    for label, count in counts.items():
        assert f"실행 기록 출처 (채점 완료 시행): {label} · 플랫폼 기록 {count}건" in content["premises"]
    assert not any("러너 기록" in note for note in content["premises"])
    groups = [group for comparison in content["detail"]["pilot_comparisons"] for group in comparison["groups"]]
    assert any(group["dimension"] == "필수 조회 기능 수" for group in groups)
    assert not any("GitHub" in group["dimension"] for group in groups)
    with connect() as conn:
        assert conn.execute(
            "SELECT experiment_id, kind FROM sa_reports WHERE report_id=%s",
            (reports[0]["report_id"],),
        ).fetchone() == (experiment_id, "unified")
        stored, = conn.execute(
            "SELECT content FROM sa_reports WHERE report_id=%s", (reports[0]["report_id"],),
        ).fetchone()
        assert "comparison_table" not in stored
        assert "interpretation" not in stored
        original_content = stored
    assert client.get(f"/api/reports/{reports[0]['report_id']}").json()["interpretation"] == interpretation
    with connect() as conn:
        assert conn.execute(
            "SELECT content FROM sa_reports WHERE report_id=%s", (reports[0]["report_id"],),
        ).fetchone()[0] == original_content
    if os.environ.get("SLOTAGENT_REPORT_WEB_E2E") == "1":
        # Keep this exact temporary database alive while exercising the live UI.
        from test_eng_http_mcp_run import listening

        expected = tmp_path / "expected-report.json"
        expected.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        with listening(client.app) as base:
            subprocess.run(
                ["node", "tests/live-report-interpretation.cjs"],
                cwd=ROOT / "frontend",
                env={**os.environ, "SLOTAGENT_API": base, "SLOTAGENT_PUBLIC_URL": "",
                     "NEXT_TELEMETRY_DISABLED": "1", "SLOTAGENT_REPORT_E2E_EXPECTED": str(expected)},
                check=True, timeout=300,
            )
    monkeypatch.setenv("SLOTAGENT_USER_ID", "9223372036854775807")
    assert client.get(f"/api/reports/{reports[0]['report_id']}").status_code == 404
