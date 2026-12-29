"""① 요금제 제한: 무료/구독의 등록·러너·비교 횟수 및 기간 제한 없는 조회. 로그인은 세션 행을 직접 넣습니다. 바깥 요청 없음."""

import copy
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import load
from fastapi.testclient import TestClient
from test_eng_api import draft as draft
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api import eng_auth, eng_experiments
from slotagent.api.eng_app import create_app
from slotagent.common import session
from slotagent.intake.runner_credentials import token_hash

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
    code = f"/api/agents/{response.json()['agent_id']}/runner/link-code"   # 구독이 끝난 뒤에도 남아 있는 러너 에이전트
    refused(client.post(code), "구독")
    subscribe(conn, user)
    assert client.post(code).status_code == 200


def test_experiment_access_free_boundary_expiry_and_renewal(member, experiment):
    conn, _, user, client = member
    old = experiment[1]["experiment"]
    paths = [("GET", f"/api/experiments/{old}/status"), ("GET", f"/api/experiments/{old}/results"),
             ("GET", f"/api/experiments/{old}/comparison-summary"), ("POST", f"/api/chat/experiments/{old}/questions")]

    def responses():
        return [client.request(m, p, json={"text": "비용 알려줘"} if m == "POST" else None) for m, p in paths]

    baseline = [r.status_code for r in responses()]
    assert baseline[0] == 200 and baseline[2] == 200
    for age in (6, 7, 8, 31, 365):
        conn.execute("SET session_replication_role=replica")
        try:
            conn.execute("""UPDATE sa_experiments SET locked_at=now()-make_interval(days => %s),
                            created_at=now()-make_interval(days => %s) WHERE experiment_id=%s""", (age, age, old))
            conn.execute("UPDATE sa_trials SET finished_at=now()-make_interval(days => %s) WHERE experiment_id=%s AND finished_at IS NOT NULL", (age, old))
        finally:
            conn.execute("SET session_replication_role=DEFAULT")
        for expiry in ("-1 day", "1 day", "-1 day", "1 day"):
            subscribe(conn, user, expiry)
            got = responses()
            if age >= 7 and expiry == "-1 day":
                for response in got:
                    refused(response, "구독", 403, "subscription_required")
            else:
                assert [r.status_code for r in got] == baseline


def test_my_comparisons_list(member, experiment, monkeypatch):
    conn, exp, user, client = member
    old = experiment[1]["experiment"]

    def listed(**params):
        response = client.get("/api/experiments", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    assert exp not in [e["experiment_id"] for e in listed()["experiments"]]   # 초안은 안 나옴
    subscribe(conn, user)
    assert run(client, exp).status_code == 200
    subscribe(conn, user, "-1 day")
    first = listed(limit=1)
    assert [e["experiment_id"] for e in first["experiments"]] == [exp] and first["next_before"] == exp
    running = first["experiments"][0]
    assert (running["finished_at"], running["view_expires_at"], running["expired"]) == (None, None, False)
    assert running["agent_name"] and {c["role"] for c in running["candidates"]} >= {"baseline", "candidate"}

    # 분석·판정은 실제 행으로. 어느 분석이 최종인지는 test_eng_completion 이 봄
    ec = dict(conn.execute("SELECT label, experiment_candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s", (old,)).fetchall())
    conn.execute("SET session_replication_role=replica")
    try:
        final = conn.execute("""INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash)
                                VALUES (%s,1,'{"ci":1,"correction":1,"seed":1}','x','x') RETURNING analysis_id""", (old,)).fetchone()[0]
        for metric, verdict in (("success_rate", "adopt"), ("cost_per_success_krw", None)):
            conn.execute("""INSERT INTO sa_comparisons(analysis_id,exp_candidate_id,baseline_id,metric,diff,ci_low,ci_high,ci_level,
                                                       n_tasks,n_templates,verdict,exclusions)
                            VALUES (%s,%s,%s,%s,0.1,0,0.2,0.95,2,1,%s,
                                    '{"by_reason":{},"by_candidate":{},"templates_left":1,"coverage":{}}')""",
                         (final, ec["B"], ec["A"], metric, verdict))
    finally:
        conn.execute("SET session_replication_role=DEFAULT")
    monkeypatch.setattr(eng_experiments.advance, "final_analysis_ids", lambda _, ids: {i: final for i in ids if i == old})

    def ended():
        return next(e for e in listed(before=exp)["experiments"] if e["experiment_id"] == old)

    fresh = ended()
    assert fresh["view_expires_at"] and not fresh["expired"]
    assert {c["label"]: c["verdict"] for c in fresh["candidates"]}["B"] == "adopt"
    conn.execute("SET session_replication_role=replica")
    try:
        conn.execute("""UPDATE sa_experiments SET locked_at=now()-interval '8 days', created_at=now()-interval '8 days'
                        WHERE experiment_id=%s""", (old,))
        conn.execute("UPDATE sa_analyses SET created_at=now()-interval '8 days' WHERE experiment_id=%s", (old,))
        conn.execute("UPDATE sa_trials SET finished_at=now()-interval '8 days' WHERE experiment_id=%s AND finished_at IS NOT NULL", (old,))
    finally:
        conn.execute("SET session_replication_role=DEFAULT")
    late = ended()
    assert late["expired"] and not any(c["verdict"] for c in late["candidates"])   # 막힌 결과가 목록으로 새지 않음
    refused(client.get(f"/api/experiments/{old}/status"), "구독", 403, "subscription_required")
    subscribe(conn, user)
    again = ended()
    assert (again["view_expires_at"], again["expired"]) == (None, False)
    assert any(c["verdict"] for c in again["candidates"])

    stranger = conn.execute("INSERT INTO sa_users(email,name) VALUES ('list-other@example.com','다른 사람') RETURNING user_id"
                            ).fetchone()[0]
    conn.execute("UPDATE sa_user_sessions SET user_id=%s WHERE user_id=%s", (stranger, user))
    assert listed() == {"experiments": [], "next_before": None}


def test_no_limits_when_login_is_off(member, monkeypatch):
    conn, exp, user, client = member
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    assert [run(client, i).status_code for i in (exp, another(conn, exp))] == [200, 200]
    assert [client.post("/api/agents", json=agent()).status_code for _ in range(3)] == [200] * 3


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


def test_delete_hides_agent_frees_a_place_and_keeps_records(member):
    conn, exp, user, client = member
    mine, version = conn.execute("""SELECT agent_id, agent_version_id FROM sa_experiments JOIN sa_agent_versions USING (agent_version_id)
                                     WHERE experiment_id=%s""", (exp,)).fetchone()
    conn.execute("""UPDATE sa_agents SET runner_token_hash='delete-token', runner_link_code_hash='delete-code',
                           runner_link_expires_at=now()+interval '1 hour' WHERE agent_id=%s""", (mine,))
    conn.execute("INSERT INTO sa_agent_version_shares(agent_version_id,document_version) VALUES (%s,'v1')", (version,))
    draft = another(conn, exp)
    for _ in range(2):
        assert client.post("/api/agents", json=agent()).status_code == 200
    refused(client.post("/api/agents", json=agent()), "3개")
    path = f"/api/agents/{mine}"

    assert run(client, exp).status_code == 200 and left(client) == 0
    refused(client.delete(path), "진행 중인 비교", code="invalid_spec")
    assert mine in [a["agent_id"] for a in client.get("/api/agents").json()["agents"]]   # 거절되면 아무것도 안 바뀜
    assert client.post(f"/api/experiments/{exp}/stop").status_code == 200
    assert client.delete(path).status_code == 204

    assert mine not in [a["agent_id"] for a in client.get("/api/agents").json()["agents"]]
    assert client.post("/api/agents", json=agent()).status_code == 200   # 빈 자리
    for response in (client.delete(path), client.post(f"{path}/restore"), client.post(f"{path}/archive")):
        refused(response, "에이전트가 없습니다", 404, "not_found")
    assert client.get(f"/api/experiments/{exp}/status").status_code == 200   # 기록은 남고
    assert left(client) == 0                                                 # 무료 횟수는 안 돌아옴
    link(conn, user, "github")
    refused(run(client, draft), "삭제", code="invalid_spec")
    assert conn.execute("SELECT runner_token_revoked_at IS NOT NULL, runner_link_code_hash FROM sa_agents WHERE agent_id=%s",
                        (mine,)).fetchone() == (True, None)
    assert conn.execute("SELECT revoked_at IS NOT NULL FROM sa_agent_version_shares WHERE agent_version_id=%s",
                        (version,)).fetchone() == (True,)


def test_delete_is_owner_only(member):
    conn, _, _, client = member
    other = conn.execute("INSERT INTO sa_users(name) VALUES ('남') RETURNING user_id").fetchone()[0]
    theirs = conn.execute("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'남의 것') RETURNING agent_id", (other,)).fetchone()[0]
    for target in (theirs, 2**62):
        refused(client.delete(f"/api/agents/{target}"), "에이전트가 없습니다", 404, "not_found")
    assert conn.execute("SELECT deleted_at FROM sa_agents WHERE agent_id=%s", (theirs,)).fetchone() == (None,)


def test_withdrawal_ends_every_login_and_rejoining_gives_no_new_comparison(member, monkeypatch):
    conn, exp, user, client = member
    link(conn, user, "github")
    link(conn, user, "naver")
    assert client.delete("/api/auth/me").status_code == 501   # 비밀값이 없으면 쓴 횟수를 남길 수 없어 거절
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", "s" * 32)
    monkeypatch.setenv("SLOTAGENT_CONSENT_VERSION", "v1")
    conn.execute("INSERT INTO sa_user_consents(user_id,document_version,agreed) VALUES (%s,'v1',true)", (user,))
    conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,'other-device',now()+interval '1 day')", (user,))
    agent_id, version = conn.execute(
        """SELECT agent_id, agent_version_id FROM sa_agent_versions JOIN sa_agents USING (agent_id)
            WHERE owner_id=%s LIMIT 1""", (user,)).fetchone()
    conn.execute("""UPDATE sa_agents SET runner_token_hash='withdraw-token', runner_link_code_hash='withdraw-code',
                           runner_link_expires_at=now()+interval '1 hour' WHERE agent_id=%s""", (agent_id,))
    conn.execute("INSERT INTO sa_agent_version_shares(agent_version_id,document_version) VALUES (%s,'v1')", (version,))

    assert run(client, exp).status_code == 200 and left(client) == 2
    refused(client.delete("/api/auth/me"), "진행 중인 실험", code="invalid_spec")
    assert left(client) == 2   # 거절되면 아무것도 안 바뀜
    assert client.post(f"/api/experiments/{exp}/stop").status_code == 200
    assert client.delete("/api/auth/me").status_code == 204

    assert client.get("/api/auth/me").status_code == 401
    count = lambda t: conn.execute(f"SELECT count(*) FROM {t} WHERE user_id=%s", (user,)).fetchone()[0]  # noqa: E731
    assert (count("sa_user_identities"), count("sa_user_sessions")) == (0, 0)
    assert conn.execute("SELECT name, email, plan, withdrawn_at IS NOT NULL FROM sa_users WHERE user_id=%s",
                        (user,)).fetchone() == ("탈퇴한 사용자", None, "free", True)
    assert conn.execute("SELECT agreed FROM sa_user_consents WHERE user_id=%s ORDER BY user_consent_id",
                        (user,)).fetchall() == [(True,), (False,)]
    assert conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s AND archived_at IS NULL", (user,)).fetchone()[0] == 0
    assert conn.execute("SELECT runner_token_revoked_at IS NOT NULL, runner_link_code_hash FROM sa_agents WHERE agent_id=%s",
                        (agent_id,)).fetchone() == (True, None)
    assert conn.execute("SELECT revoked_at IS NOT NULL FROM sa_agent_version_shares WHERE agent_version_id=%s",
                        (version,)).fetchone() == (True,)
    assert conn.execute("SELECT count(*) FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0] == 1
    kept = conn.execute("SELECT identity_hash FROM sa_free_used_identities").fetchall()
    assert len(kept) == 1 and f"s-{user}" not in kept[0][0]   # 쓴 1회만, 원래 ID 없이
    with pytest.raises(eng_auth.Refused):   # 연결하러 다녀오는 사이 탈퇴한 경우
        eng_auth._sign_in(conn, "github", (f"s-{user}", None, "x"), {"link": user})

    def rejoin():
        """세 로그인을 차례로 다시 붙이며 남은 횟수를 봄."""
        profile, seen = (f"s-{user}", None, "다시 온 사람"), []
        token = eng_auth._sign_in(conn, "google", profile, {"consent": "v1"})
        client.headers["Cookie"] = f"{session.cookie_name()}={token}"
        me = client.get("/api/auth/me").json()
        seen.append(me["comparisons_left"])
        for provider in ("github", "naver"):
            eng_auth._sign_in(conn, provider, profile, {"link": me["user_id"]})
            seen.append(left(client))
        assert me["user_id"] != user
        return seen

    assert rejoin() == [0, 1, 2]
    assert client.delete("/api/auth/me").status_code == 204
    assert rejoin() == [0, 1, 2]   # 탈퇴를 되풀이해도 같음
    assert client.delete("/api/auth/me").status_code == 204
    conn.execute("UPDATE sa_free_used_identities SET withdrawn_at=now() - interval '366 days'")
    assert rejoin() == [1, 2, 3]
    assert conn.execute("SELECT count(*) FROM sa_free_used_identities").fetchone()[0] == 0


def test_only_plus_gets_a_download_address(member, monkeypatch):
    """로그인 안 함·Free·구독 끝남은 주소를 못 받고, 받은 주소는 로그인 없이(uv) 10분만."""
    from slotagent.api import eng_runner_package as package
    conn, _, user, client = member
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", "x" * 40)
    outside = TestClient(create_app(lambda: None))
    assert outside.post("/api/runner/install").status_code == 401
    assert client.post("/api/runner/install").status_code in (403, 422)
    subscribe(conn, user)
    path = client.post("/api/runner/install").json()["path"]
    got = outside.get(path)
    assert got.status_code == 200 and got.content == package.wheel() and path.endswith("-py3-none-any.whl")
    subscribe(conn, user, "-1 second")
    assert client.post("/api/runner/install").status_code in (403, 422)
    until, signature = path.split("/")[-2].split(".")
    for ticket in (f"{int(until) + 9999}.{signature}", f"{until}.x", until, "가.나", "."):   # 기한을 늘리거나 지어낸 표
        assert outside.get(path.replace(f"{until}.{signature}", ticket)).status_code == 404
    monkeypatch.setattr(package.time, "time", lambda: int(until) + 1)
    assert outside.get(path).status_code == 404
    monkeypatch.delenv("SLOTAGENT_AUTH_SECRET")
    assert outside.get(path).status_code >= 500   # 비밀값이 없는 서버는 지어낸 표를 받지 않음


def test_runner_token_tells_the_plan(member):
    """토큰은 구독이 끝나도 남아 있어 요금제를 따로 물어봅니다."""
    conn, _, user, client = member
    conn.execute("""UPDATE sa_agents SET runner_token_hash=%s, runner_public_key=decode(repeat('00', 32), 'hex')
                    WHERE agent_id=(SELECT min(agent_id) FROM sa_agents WHERE owner_id=%s)""", (token_hash("plan-token"), user))
    ask = lambda token="plan-token": client.get("/runner/v1/plan", headers={"Authorization": f"Bearer {token}"})  # noqa: E731
    assert ask().json() == {"plus": False} and ask("x").status_code == 401 and client.get("/runner/v1/plan").status_code == 401
    subscribe(conn, user)
    assert ask().json() == {"plus": True}
