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
            # An old interim analysis must not start the final-result clock.
            conn.execute("""INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash,
                            is_interim,batch_no,created_at)
                            SELECT experiment_id,grading_run_id,method,code_version,input_hash,true,1,
                                   now()-interval '365 days'
                            FROM sa_analyses WHERE experiment_id=%s AND NOT is_interim
                            ORDER BY analysis_id LIMIT 1""", (experiment_id,))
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

    with connect() as conn:
        trial_ids = [row[0] for row in conn.execute(
            "SELECT trial_id FROM sa_trials WHERE experiment_id=%s ORDER BY trial_id LIMIT 2",
            (experiment_id,)).fetchall()]
    assert len(trial_ids) == 2
    paths.extend([f"/api/experiments/{experiment_id}/comparison-summary",
                  f"/api/experiments/{experiment_id}/trials/{trial_ids[0]}/explain?analysis_id={response.json()['analysis_id']}"])
    compare_path = (f"/api/experiments/{experiment_id}/trials/compare?"
                    f"passed_trial_id={trial_ids[0]}&failed_trial_id={trial_ids[1]}&analysis_id={response.json()['analysis_id']}")
    compare_baseline = owner.get(compare_path)
    # The synthetic pair may not meet the pass/fail comparison contract.
    assert compare_baseline.status_code in (200, 422), compare_baseline.text
    assert other.get(compare_path).status_code == 404

    # Free member: an old interim analysis is ignored; the first final
    # analysis alone controls the boundary (even with a recent report).
    assert owner.get(paths[0]).status_code == 200
    for days in (6, 7, 365):
        with connect() as conn:
            conn.execute("SET session_replication_role=replica")
            try:
                conn.execute("UPDATE sa_analyses SET created_at=now()-make_interval(days => %s) "
                             "WHERE experiment_id=%s AND NOT is_interim", (days, experiment_id))
            finally:
                conn.execute("SET session_replication_role=DEFAULT")
        assert owner.get(paths[0]).status_code == (200 if days < 7 else 403)
    # A new non-interim analysis and a recent report must not renew access.
    # Each final analysis has its own grading run; use a test-only completed
    # regrade rather than violating the one-analysis-per-scope constraint.
    with connect() as conn:
        old_run = conn.execute("SELECT grading_run_id FROM sa_analyses WHERE experiment_id=%s AND NOT is_interim",
                               (experiment_id,)).fetchone()[0]
        conn.execute("SET session_replication_role=replica")
        try:
            new_run = conn.execute("""INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,
                                      judge_model,judge_settings,purpose,upto_batch_no,finished_at)
                                      SELECT experiment_id,pack_version_id,grader_version,judge_model,judge_settings,
                                             'regrade',upto_batch_no,now()
                                      FROM sa_grading_runs WHERE grading_run_id=%s RETURNING grading_run_id""",
                                   (old_run,)).fetchone()[0]
            conn.execute("""INSERT INTO sa_trial_grades(grading_run_id,trial_id,grade_status,success,result_class,
                            first_fail_type,fail_tags,out_of_scope,forbidden_action,judge_status,unmeasurable,metrics)
                            SELECT %s,trial_id,grade_status,success,result_class,first_fail_type,fail_tags,
                                   out_of_scope,forbidden_action,judge_status,unmeasurable,metrics
                            FROM sa_trial_grades WHERE grading_run_id=%s""", (new_run, old_run))
            conn.execute("""INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash,
                            is_interim,batch_no,created_at)
                            SELECT experiment_id,%s,method,code_version,input_hash,false,batch_no,now()
                            FROM sa_analyses WHERE experiment_id=%s AND NOT is_interim
                            ORDER BY analysis_id LIMIT 1""", (new_run, experiment_id))
        finally:
            conn.execute("SET session_replication_role=DEFAULT")
    assert owner.get(paths[0]).status_code == 403
    question = f"/api/chat/experiments/{experiment_id}/questions"
    request_id = uuid4().hex
    cached = None
    list_cached = None
    list_request = {"text": "지금 진행한 최근 실험 목록을 보여줘", "request_id": uuid4().hex}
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
        compare_response = owner.get(compare_path)
        assert compare_response.status_code == (compare_baseline.status_code if active else 403)
        if not active:
            assert compare_response.json()["code"] == "subscription_required"
        assert other.get(compare_path).status_code == 404
        if active:
            assert owner.get(paths[2]).json() == report.json()
            assert owner.get(paths[3]).content.startswith(b"%PDF-")
        assert owner.post(question, json={"text": "비용 알려줘"}).status_code == (200 if active else 403)
        assert other.post(question, json={"text": "비용 알려줘"}).status_code == 404
        answer = owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id})
        assert answer.status_code == 200, answer.text
        listing = owner.post("/api/chat/ask", json={"text": list_request["text"]})
        assert listing.status_code == 200, listing.text
        assert listing.json()["route"] == "experiments"
        listing_data = listing.json()["sections"][0]["data"]
        assert [item["experiment_id"] for item in listing_data["experiments"]] == ([experiment_id] if active else [])
        assert listing_data["locked_count"] == (0 if active else 1)
        if not active:
            assert listing.json()["next_action"]["href"] == "/pricing"
            if list_cached is not None:
                replay_listing = owner.post("/api/chat/ask", json=list_request)
                assert replay_listing.json()["sections"] == []
                assert replay_listing.json()["next_action"]["href"] == "/pricing"
                history_listing = owner.get(f"/api/chat/history/{list_cached['thread_id']}").json()["messages"]
                assert history_listing and all(row.get("redacted") for row in history_listing)
        elif list_cached is None:
            list_cached = owner.post("/api/chat/ask", json=list_request).json()
            assert list_cached["sections"][0]["data"]["experiments"]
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
    assert owner.post("/api/chat/ask", json=list_request).json() == list_cached
    # The original result reappears upon renewal without changing persisted content.
    assert owner.post("/api/chat/ask", json={"text": "실험 비용 알려줘", "experiment_id": experiment_id, "request_id": request_id}).json() == cached.json()
