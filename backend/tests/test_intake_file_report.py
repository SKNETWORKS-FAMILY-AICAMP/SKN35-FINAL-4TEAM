import psycopg
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, drain_platform_trials, prepare_database
from intake_demo_support import demo_db as demo_db

from slotagent.api.eng_app import create_app


def test_file_spec_to_final_report(demo_db, monkeypatch):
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
    content = report.json()["content"]
    assert content["comparison_table"]
    pdf = client.get(f"/api/reports/{reports[0]['report_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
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
