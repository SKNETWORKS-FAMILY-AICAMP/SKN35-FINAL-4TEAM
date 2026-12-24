from urllib.parse import quote, urlencode
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, drain_platform_trials, prepare_database
from intake_demo_support import demo_db as demo_db
from psycopg.conninfo import conninfo_to_dict

from slotagent.api.eng_app import create_app
from slotagent.common import session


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
    assert len(reports) == 1 and set(reports[0]) == {"report_id"}
    assert response.json()["primary_report_id"] == reports[0]["report_id"]
    report = client.get(f"/api/reports/{reports[0]['report_id']}")
    assert report.status_code == 200, report.text
    content = report.json()["content"]
    assert "kind" not in report.json() and "kind" not in content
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
        assert "comparison_table" not in stored and stored["kind"] == "unified"

    # Check real persisted results, not an empty synthetic report, with authenticated users.
    public = "http://localhost:3000"
    with connect() as conn:
        user = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()[0]
        stranger = conn.execute("INSERT INTO sa_users(name) VALUES ('other') RETURNING user_id").fetchone()[0]
        for who, token in ((user, "owner-test"), (stranger, "stranger-test")):
            conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                         (who, session.token_hash(token)))
        conn.execute("SET session_replication_role=replica")
        try:
            conn.execute("UPDATE sa_experiments SET locked_at=now()-interval '365 days' WHERE experiment_id=%s", (experiment_id,))
            conn.execute("UPDATE sa_analyses SET created_at=now()-interval '365 days' WHERE experiment_id=%s", (experiment_id,))
            conn.execute("UPDATE sa_reports SET created_at=now()-interval '365 days' WHERE experiment_id=%s", (experiment_id,))
        finally:
            conn.execute("SET session_replication_role=DEFAULT")
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", public)
    owner = TestClient(create_app(connect), base_url=public, headers={"Origin": public, "Cookie": f"{session.cookie_name()}=owner-test"})
    other = TestClient(create_app(connect), base_url=public, headers={"Origin": public, "Cookie": f"{session.cookie_name()}=stranger-test"})
    report_id = reports[0]["report_id"]
    paths = [f"/api/experiments/{experiment_id}/status", f"/api/experiments/{experiment_id}/results?final=true",
             f"/api/reports/{report_id}", f"/api/reports/{report_id}/pdf"]
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    options = conninfo_to_dict(demo_db)
    database = quote(options.pop("dbname"), safe="")
    monkeypatch.setenv("DATABASE_URL", f"postgresql:///{database}?{urlencode(options)}")

    question = f"/api/chat/experiments/{experiment_id}/questions"
    request_id = uuid4().hex
    cached = None
    for expiry in ("-1 day", "1 day", "-1 day", "1 day"):
        with connect() as conn:
            conn.execute("UPDATE sa_users SET plan='subscription',plan_expires_at=now()+%s::interval WHERE user_id=%s", (expiry, user))
        active = expiry == "1 day"
        for path in paths:
            response = owner.get(path)
            assert response.status_code == (200 if active else 403), response.text
            if not active:
                assert response.json()["code"] == "subscription_required"
            assert other.get(path).status_code == 404
        if active:
            assert owner.get(paths[2]).json() == report.json()
            assert owner.get(paths[3]).content.startswith(b"%PDF-")
        assert owner.post(question, json={"text": "비용 알려줘"}).status_code == (200 if active else 403)
        assert other.post(question, json={"text": "비용 알려줘"}).status_code == 404
        answer = owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id})
        assert answer.status_code == 200, answer.text
        if active:
            assert any(section["kind"] == "result" and section["available"] for section in answer.json()["sections"])
            if cached is None:
                cached = owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id, "request_id": request_id})
                assert cached.status_code == 200
        else:
            assert answer.json()["sections"] == []
            assert answer.json()["next_action"]["href"] == "/pricing"
            assert "구독" in answer.json()["message"]
            if cached is not None:
                replay = owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id, "request_id": request_id})
                assert replay.json()["sections"] == [] and replay.json()["next_action"]["href"] == "/pricing"
                thread = cached.json()["thread_id"]
                history = owner.get(f"/api/chat/history/{thread}").json()["messages"]
                assert history and all(row.get("redacted") for row in history)
    # The original result reappears upon renewal without changing persisted content.
    assert owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id, "request_id": request_id}).json() == cached.json()
