"""① 후보별 풀이 1회 평균 비용 API. 리포트의 월 비용(④ reports._monthly_costs)과 같은 값이어야 합니다."""
import psycopg
import pytest
from fastapi.testclient import TestClient
from test_eng_completion import grading, run
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.eng_app import create_app
from slotagent.reports import build
from slotagent.stats.analyze import analyze


def test_same_as_the_report(experiment, engine_db, monkeypatch):
    conn, ids = experiment
    exp = ids["experiment"]
    owner, agent = conn.execute("""SELECT e.created_by, v.agent_id FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
                                   WHERE experiment_id=%s""", (exp,)).fetchone()
    conn.execute("UPDATE sa_agents SET expected_monthly_calls=3000 WHERE agent_id=%s", (agent,))
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    client = TestClient(create_app(lambda: psycopg.connect(engine_db, autocommit=True)))
    ask = lambda number=exp: client.get(f"/api/experiments/{number}/attempt-costs")  # noqa: E731

    run(conn, *ids["trials"])
    assert ask().status_code == 404   # 풀이는 끝났지만 분석 전
    analysis = analyze(conn, grading(conn, ids))
    body = ask().json()
    report = {c["label"]: c["monthly_cost_krw"] for c in build(conn, analysis, "unified")["candidates"]}
    assert len(report) == len(body["candidates"]) >= 2
    for candidate in body["candidates"]:
        assert candidate["trials"] == candidate["trials_with_cost"] > 0
        assert candidate["avg_cost_krw"] * 3000 == pytest.approx(report[candidate["label"]])

    conn.execute("SET session_replication_role = replica")   # 끝난 풀이를 못 고치게 하는 트리거를 임시 DB 에서만 끔
    label, = conn.execute("""UPDATE sa_trials SET cost_krw=NULL WHERE trial_id=%s RETURNING
        (SELECT label FROM sa_experiment_candidates c WHERE c.experiment_candidate_id=sa_trials.experiment_candidate_id)""", (ids["trials"][0],)).fetchone()
    conn.execute("RESET session_replication_role")
    missing = next(c for c in ask().json()["candidates"] if c["label"] == label)
    assert missing["avg_cost_krw"] is None and missing["trials_with_cost"] == missing["trials"] - 1

    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner + 10**6))
    assert ask().status_code == 404   # 남의 실험
    assert ask(10**9).status_code == 404
