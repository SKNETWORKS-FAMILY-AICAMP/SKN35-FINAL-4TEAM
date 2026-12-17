"""① 요금제 제한: 무료/구독의 등록·러너·비교 횟수·보관 기간. 로그인은 세션 행을 직접 넣습니다. 바깥 요청 없음."""

import copy
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import load
from fastapi.testclient import TestClient
from test_eng_api import draft as draft
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.eng_app import create_app
from slotagent.common import session

PUBLIC = "http://localhost:3000"


@pytest.fixture
def member(draft, engine_db, monkeypatch):
    """구글 하나를 연결한 무료 사용자 = 픽스처 실험의 주인. 픽스처의 이미 시작한 실험은 failed 로 바꿔 횟수에서 뺌."""
    conn, exp = draft
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", PUBLIC)
    user = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
    conn.execute("UPDATE sa_experiments SET status='failed', stop_reason='job_failed' WHERE created_by=%s AND status<>'draft'", (user,))
    link(conn, user, "google")
    token = f"token-{user}"
    conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                 (user, session.token_hash(token)))
    client = TestClient(create_app(lambda: psycopg.connect(engine_db, autocommit=True)), base_url=PUBLIC,
                        headers={"Origin": PUBLIC, "Cookie": f"{session.cookie_name()}={token}"}, raise_server_exceptions=False)
    return conn, exp, user, client


def link(conn, user, provider):
    conn.execute("INSERT INTO sa_user_identities(user_id,provider,provider_subject) VALUES (%s,%s,%s)", (user, provider, f"s-{user}"))


def subscribe(conn, user, until="1 day"):
    conn.execute("UPDATE sa_users SET plan='subscription', plan_expires_at=now()+%s::interval WHERE user_id=%s", (until, user))


def another(conn, exp):
    new = conn.execute(
        """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
           SELECT kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by
             FROM sa_experiments WHERE experiment_id=%s RETURNING experiment_id""", (exp,)).fetchone()[0]
    conn.execute(
        """INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash,template_scope)
           SELECT %s,candidate_id,label,role,config_snapshot,config_hash,template_scope
             FROM sa_experiment_candidates WHERE experiment_id=%s""", (new, exp))
    return new


def run(client, exp):
    return client.post(f"/api/experiments/{exp}/run")


def refused(response, word, status=422, code="limit_exceeded"):
    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    assert word in response.json()["message"]


def left(client):
    return client.get("/api/auth/me").json()["comparisons_left"]


def agent(connection="spec_upload"):
    body = copy.deepcopy(load("api_and_jobs.json")["api.register_agent_request"])
    body["version"]["connection_type"] = connection
    body.pop("domain_code", None)   # 픽스처 DB 에 없는 도메인
    return body


def test_each_linked_login_adds_one_comparison(member):
    conn, exp, user, client = member
    second = another(conn, exp)
    assert left(client) == 1
    assert run(client, exp).status_code == 200 and left(client) == 0
    assert run(client, exp).status_code == 200   # 같은 실험을 다시 눌러도 한 번
    refused(run(client, second), "무료 비교 횟수")
    assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (second,)).fetchone()[0] == "draft"
    assert client.post(f"/api/experiments/{exp}/stop").status_code == 200 and left(client) == 0   # 멈춰도 돌려받지 않음
    link(conn, user, "github")
    assert left(client) == 1 and run(client, second).status_code == 200


def test_server_failure_gives_the_comparison_back_and_subscription_has_no_limit(member):
    conn, exp, user, client = member
    ids = [exp, *(another(conn, exp) for _ in range(3))]
    assert run(client, ids[0]).status_code == 200
    conn.execute("UPDATE sa_experiments SET status='failed', stop_reason='job_failed' WHERE experiment_id=%s", (ids[0],))
    assert left(client) == 1
    subscribe(conn, user)
    assert left(client) is None and [run(client, i).status_code for i in ids[1:3]] == [200, 200]
    subscribe(conn, user, "-1 second")
    refused(run(client, ids[3]), "무료 비교 횟수")


def test_two_starts_at_once_use_one_comparison(member):
    conn, exp, _, client = member
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda i: run(client, i), [exp, another(conn, exp)]))
    assert codes == [200, 422]


def test_free_registers_three_agents(member):
    conn, _, user, client = member   # 픽스처 에이전트가 이미 하나
    assert [client.post("/api/agents", json=agent()).status_code for _ in range(2)] == [200, 200]
    refused(client.post("/api/agents", json=agent()), "3개")
    conn.execute("UPDATE sa_agents SET archived_at=now() WHERE agent_id=(SELECT min(agent_id) FROM sa_agents WHERE owner_id=%s)", (user,))
    assert client.post("/api/agents", json=agent()).status_code == 200
    subscribe(conn, user)
    assert client.post("/api/agents", json=agent()).status_code == 200


def test_runner_needs_subscription(member):
    conn, exp, user, client = member
    refused(client.post("/api/agents", json=agent("runner")), "구독")
    subscribe(conn, user)
    response = client.post("/api/agents", json=agent("runner"))
    assert response.status_code == 200, response.text
    conn.execute("UPDATE sa_experiments SET agent_version_id=%s, slot_id=%s WHERE experiment_id=%s",
                 (response.json()["agent_version_id"], response.json()["slots"][0]["slot_id"], exp))
    subscribe(conn, user, "-1 second")
    refused(run(client, exp), "구독")


def test_old_records_are_hidden_not_deleted(member, experiment):
    conn, _, user, client = member
    old = experiment[1]["experiment"]
    paths = [("GET", f"/api/experiments/{old}/status"), ("GET", f"/api/experiments/{old}/results"),
             ("GET", f"/api/experiments/{old}/comparison-summary"), ("POST", f"/api/chat/experiments/{old}/questions")]

    def hidden():
        bodies = [client.request(m, p, json={"text": "결과 알려줘"} if m == "POST" else None) for m, p in paths]
        return ["보관 기간" in r.text for r in bodies]

    def age(days):
        conn.execute("SET session_replication_role=replica")   # 잠근 실험의 시각은 트리거가 막으므로 시험에서만 우회
        conn.execute("UPDATE sa_experiments SET locked_at=now()-make_interval(days => %s) WHERE experiment_id=%s", (days, old))
        conn.execute("SET session_replication_role=DEFAULT")

    age(6)
    assert hidden() == [False] * 4
    age(8)
    assert hidden() == [True] * 4
    refused(client.get(paths[0][1]), "7일", 404, "not_found")
    subscribe(conn, user)
    assert hidden() == [False] * 4
    age(31)
    assert hidden() == [True] * 4


def test_no_limits_when_login_is_off(member, monkeypatch):
    conn, exp, user, client = member
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    assert [run(client, i).status_code for i in (exp, another(conn, exp))] == [200, 200]
    assert [client.post("/api/agents", json=agent()).status_code for _ in range(3)] == [200] * 3


def test_report_age_is_counted_from_last_analysis(member, experiment, monkeypatch):
    conn, _, user, client = member
    old = experiment[1]["experiment"]
    conn.execute("SET session_replication_role=replica")   # 채점 없이 분석·리포트 행만 만들려고 시험에서만 우회
    conn.execute("UPDATE sa_experiments SET status='done', stop_reason=NULL, locked_at=now()-interval '20 days' WHERE experiment_id=%s", (old,))
    analysis = conn.execute(
        """INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash,created_at)
           VALUES (%s,0,'{"ci":1,"correction":1,"seed":1}','x','x',now()-interval '6 days') RETURNING analysis_id""", (old,)).fetchone()[0]
    report = conn.execute("INSERT INTO sa_reports(experiment_id,analysis_id,kind,content) VALUES (%s,%s,'unified','{}') RETURNING report_id",
                          (old, analysis)).fetchone()[0]
    monkeypatch.setattr("slotagent.api.eng_intake.final_analysis_id", lambda *_: analysis)
    paths = [f"/api/reports/{report}", f"/api/reports/{report}/pdf", f"/api/experiments/{old}/status"]
    assert ["보관 기간" in client.get(p).text for p in paths] == [False] * 3
    conn.execute("UPDATE sa_analyses SET created_at=now()-interval '8 days' WHERE analysis_id=%s", (analysis,))
    assert ["보관 기간" in client.get(p).text for p in paths] == [True] * 3
    conn.execute("SET session_replication_role=DEFAULT")


def test_archive_frees_a_place_but_agent_cannot_be_used(member):
    conn, exp, _, client = member   # 픽스처 에이전트 1개 + 등록 2개 = 3개
    made = [client.post("/api/agents", json=agent()).json() for _ in range(2)]
    first = made[0]
    slot = next(s for s in first["slots"] if s["comparable"])
    candidate = load("api_and_jobs.json")["api.register_candidate_request"]
    path = f"/api/agents/{first['agent_id']}"

    assert client.post(f"{path}/archive").json() == {"agent_id": first["agent_id"], "archived": True}
    assert client.post(f"{path}/archive").status_code == 200   # 반복해도 같음
    listed = {a["agent_id"]: a["archived"] for a in client.get("/api/agents").json()["agents"]}
    assert listed[first["agent_id"]] and not listed[made[1]["agent_id"]] and len(listed) == 3
    refused(client.post(f"/api/slots/{slot['slot_id']}/candidates", json=candidate), "보관", code="invalid_spec")

    assert client.post("/api/agents", json=agent()).status_code == 200   # 빈 자리에 새로 등록
    refused(client.post(f"{path}/restore"), "3개")
    client.post(f"/api/agents/{made[1]['agent_id']}/archive")
    assert client.post(f"{path}/restore").json()["archived"] is False
    assert client.post(f"/api/slots/{slot['slot_id']}/candidates", json=candidate).status_code == 200

    mine = conn.execute("SELECT agent_id FROM sa_experiments JOIN sa_agent_versions USING (agent_version_id) WHERE experiment_id=%s", (exp,)).fetchone()[0]
    client.post(f"/api/agents/{mine}/archive")
    refused(run(client, exp), "보관", code="invalid_spec")
    assert left(client) == 1


def test_archive_keeps_started_experiment_and_is_owner_only(member):
    conn, exp, _, client = member
    mine = conn.execute("SELECT agent_id FROM sa_experiments JOIN sa_agent_versions USING (agent_version_id) WHERE experiment_id=%s", (exp,)).fetchone()[0]
    assert run(client, exp).status_code == 200
    assert client.post(f"/api/agents/{mine}/archive").status_code == 200
    assert run(client, exp).status_code == 200 and client.get(f"/api/experiments/{exp}/status").json()["status"] == "running"
    other = conn.execute("INSERT INTO sa_users(name) VALUES ('남') RETURNING user_id").fetchone()[0]
    theirs = conn.execute("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'남의 것') RETURNING agent_id", (other,)).fetchone()[0]
    for target in (theirs, 2**62):
        refused(client.post(f"/api/agents/{target}/archive"), "에이전트가 없습니다", 404, "not_found")
    assert theirs not in [a["agent_id"] for a in client.get("/api/agents").json()["agents"]]
    assert client.post(f"/api/agents/{mine}/delete").status_code == 422
