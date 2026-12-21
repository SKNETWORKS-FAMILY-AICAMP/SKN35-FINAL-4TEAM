"""① 러너 연결 코드: 웹 발급 → login 교환(1회용·10분·한 트랜잭션) → status. 임시 DB, 바깥 요청 없음."""

import base64
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi.testclient import TestClient

from slotagent.api.eng_app import create_app
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.intake.runner_credentials import token_hash
from slotagent.runner_signing import key_id


@pytest.fixture
def setup(pg, monkeypatch):
    conn = psycopg.connect(pg, autocommit=True)

    def one(query, *values):
        return conn.execute(query, values).fetchone()[0]

    def agent(owner, connection_type):
        agent_id = one("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'러너 연결') RETURNING agent_id", owner)
        conn.execute("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,model,
                          instructions,spec,spec_hash) VALUES (%s,1,%s,'C2','openai','m','지시문','{}','h')""",
                     (agent_id, connection_type))
        return agent_id

    me = one("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()||'@example.test','나') RETURNING user_id")
    other = one("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()||'@example.test','남') RETURNING user_id")
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(me))
    client = TestClient(create_app(lambda: psycopg.connect(pg, autocommit=True)), raise_server_exceptions=False)
    yield conn, client, agent(me, "runner"), agent(me, "spec_upload"), agent(other, "runner")
    conn.close()


def public_key():
    raw = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
    return raw, base64.b64encode(raw).decode()


def link(client, agent_id):
    return client.post(f"/api/agents/{agent_id}/runner/link-code")


def login(client, code, key_b64):
    return client.post("/runner/v1/login", json={"connection_code": code, "public_key_base64": key_b64})


def test_link_login_status(setup):
    conn, client, mine, not_runner, others = setup
    listed = {a["agent_id"]: a["runner"] for a in client.get("/api/agents").json()["agents"]}
    assert listed == {mine: True, not_runner: False}
    assert link(client, others).status_code == 404
    assert link(client, not_runner).status_code == 404
    old = link(client, mine).json()["connection_code"]
    res = link(client, mine)
    assert res.status_code == 200 and set(res.json()) == {"connection_code", "expires_at"}
    code = res.json()["connection_code"]
    stored = conn.execute("SELECT runner_link_code_hash, runner_link_expires_at - now() FROM sa_agents WHERE agent_id=%s",
                          (mine,)).fetchone()
    assert stored[0] == token_hash(code) and 9 * 60 < stored[1].total_seconds() <= 600  # 해시만, 10분

    raw, key_b64 = public_key()
    assert login(client, old, key_b64).json() == {"code": "link_code_invalid"}  # 새로 받으면 옛 코드 무효
    bad = login(client, code, base64.b64encode(b"x" * 31).decode())
    assert (bad.status_code, bad.json()) == (422, {"code": "invalid_public_key"})
    assert login(client, code, "not base64!").status_code == 422
    res = login(client, code, key_b64)  # 잘못된 키는 코드를 소비하지 않음
    assert res.status_code == 200
    body = res.json()
    assert body["agent_id"] == mine and body["key_id"] == key_id(Ed25519PublicKey.from_public_bytes(raw))
    assert login(client, code, key_b64).status_code == 401  # 1회용
    assert conn.execute("SELECT runner_link_code_hash FROM sa_agents WHERE agent_id=%s", (mine,)).fetchone() == (None,)

    auth = {"Authorization": f"Bearer {body['runner_token']}"}
    status = client.get("/runner/v1/status", headers=auth)
    assert status.json() == {"agent_id": mine, "key_id": body["key_id"], "harness_version": HARNESS_VERSION}
    lease = client.post("/runner/v1/lease", headers=auth, json={"harness_version": "0.0.0-x"})
    assert lease.json() == {"code": "runner_version_mismatch"}  # 기존 러너 API 와 같은 토큰
    assert client.get("/runner/v1/status").status_code == 401
    assert client.get("/runner/v1/status", headers={"Authorization": "Bearer nope"}).status_code == 401

    _, key2 = public_key()  # 다시 연결하면 옛 토큰은 끝남
    assert login(client, link(client, mine).json()["connection_code"], key2).status_code == 200
    assert client.get("/runner/v1/status", headers=auth).json() == {"code": "runner_unauthorized"}


def test_expired_archived_and_race(setup):
    conn, client, mine, _, _ = setup
    _, key_b64 = public_key()
    code = link(client, mine).json()["connection_code"]
    conn.execute("UPDATE sa_agents SET runner_link_expires_at=now()-interval '1 second' WHERE agent_id=%s", (mine,))
    assert login(client, code, key_b64).json() == {"code": "link_code_invalid"}

    code = link(client, mine).json()["connection_code"]
    conn.execute("UPDATE sa_agents SET archived_at=now() WHERE agent_id=%s", (mine,))
    assert login(client, code, key_b64).status_code == 401  # 보관된 에이전트도 같은 401
    assert link(client, mine).status_code == 422
    conn.execute("UPDATE sa_agents SET archived_at=NULL WHERE agent_id=%s", (mine,))

    code = link(client, mine).json()["connection_code"]
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _: login(client, code, key_b64).status_code, range(4)))
    assert codes == [200, 401, 401, 401]
