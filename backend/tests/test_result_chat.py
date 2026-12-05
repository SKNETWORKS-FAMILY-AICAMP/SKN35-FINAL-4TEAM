import psycopg
from fastapi.testclient import TestClient
from test_eng_pipeline import answer as model_answer
from test_eng_pipeline import by_rules, info, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.eng_app import create_app
from slotagent.workers.eng_main import grade_once, stats_once
from slotagent.workers.registry import HANDLERS


def test_result_chat_matches_generated_final_report(experiment, engine_db, monkeypatch):
    conn, ids, _ = prepare(
        experiment, info("ok"), deps=[model_answer('{"answer":"ok"}'), model_answer('{"answer":"wrong"}')],
    )
    experiment_id = ids["experiment"]
    owner = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))

    def connect():
        return psycopg.connect(engine_db, autocommit=True)

    client = TestClient(create_app(connect=connect))
    url = f"/api/chat/experiments/{experiment_id}/questions"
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
    baseline, candidate, detectable = conn.execute(
        """SELECT baseline_value, candidate_value, detectable_difference
             FROM sa_comparisons WHERE analysis_id=%s AND metric='success_rate'""", (analysis_id,),
    ).fetchone()
    assert (baseline, candidate) == (1, 0)
    assert content["detail"]["pilot_comparisons"][0]["detectable_difference"] == detectable
    minimum = client.post(url, json={"text": "몇 %p까지 구별되나요?"}).json()
    assert f"{detectable['superiority_pp']}%p" in minimum["metrics"][0]
    hold = client.post(url, json={"text": "왜 판단 보류인가요?"}).json()
    assert content["detail"]["pilot_comparisons"][0]["hold_reason"] in hold["metrics"][0]
    assert any("신뢰구간 산출 불가" in line for line in answer["metrics"])
    for entry in content["evidence"]:
        assert entry["text"] in answer["notes"]
    for row in content["detail"]["by_template"]:
        assert f"{row['template_code']} · 후보 {row['label']} · 성공 {row['k']} / {row['n']}건" in answer["metrics"]
    failure = next(row for row in answer["trials"] if row["cited"])
    assert failure["trial_id"] == ids["trials"][1]
    assert failure["first_fail_type"] == "final_answer"
    recorded = conn.execute(
        """SELECT s.seq, s.kind, s.duration_sec::text FROM sa_spans s JOIN sa_trials t USING (trial_id)
           WHERE s.trial_id=%s AND s.attempt=t.attempt ORDER BY s.seq""",
        (failure["trial_id"],),
    ).fetchall()
    assert recorded and [(s["seq"], s["kind"], s["seconds"]) for s in failure["steps"]] == recorded
    assert "message" in client.post(url, json={"text": "날씨 알려줘"}).json()
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner + 1))
    assert client.post(url, json={"text": "결과 요약"}).status_code == 404
