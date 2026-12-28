"""GitHub import is read-only and reuses the existing registration API."""

import base64
import json
from contextlib import nullcontext

import httpx
import pytest
from fastapi.testclient import TestClient
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app
from slotagent.intake import github_spec

ENDPOINT = "/api/agent-spec/github"
REQ = {"repository": "my-team/my-agent", "path": "config/agent-spec.json", "ref": "feature/demo"}


def _file(content: bytes, path=REQ["path"]):
    return {"type": "file", "name": path.split("/")[-1], "path": path, "encoding": "base64",
            "size": len(content), "content": base64.encodebytes(content).decode()}


def _mock(monkeypatch, handler):
    monkeypatch.setattr(github_spec, "_http", lambda: httpx.Client(
        transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False,
    ))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")

    def no_db():
        pytest.fail("The import endpoint must not access the database in local mode")

    return TestClient(create_app(no_db))


@pytest.mark.parametrize("filename, content", [
    ("agent-spec.json", b'{"name":"example"}'),
    ("agent-spec.yaml", b'name: example\n'),
    ("agent-spec.yml", "name: \ud55c\uae00\n".encode()),
])
def test_returns_exact_file_without_registration(client, monkeypatch, filename, content):
    req = {**REQ, "path": f"config/{filename}"}

    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "api.github.com"
        assert request.url.path == f"/repos/my-team/my-agent/contents/config/{filename}"
        assert request.url.params["ref"] == "feature/demo"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=_file(content, req["path"]))

    _mock(monkeypatch, handler)
    response = client.post(ENDPOINT, json=req)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"filename": filename, "content": content.decode()}


@pytest.mark.parametrize("changes", [
    {"repository": "https://evil.test/a/b"}, {"repository": "a/.."}, {"repository": "a/b.git"},
    {"path": "../spec.json"}, {"path": "/spec.json"}, {"path": "config/%2e%2e/spec.json"},
    {"path": "config\\spec.json"}, {"path": "source.py"}, {"path": "archive.zip"},
    {"path": "spec.yaml?token=secret"}, {"ref": "../main"}, {"ref": "a?token=x"},
    {"path": "a" * 1025}, {"token": "do-not-echo"},
])
def test_invalid_location_never_requests(client, monkeypatch, changes):
    _mock(monkeypatch, lambda _: pytest.fail("invalid input must not cause a network request"))
    response = client.post(ENDPOINT, json={**REQ, **changes})
    assert response.status_code == 422
    assert "do-not-echo" not in response.text
    assert "token=secret" not in response.text


@pytest.mark.parametrize("upstream", [
    httpx.Response(404, text="secret upstream"), httpx.Response(403), httpx.Response(429),
    httpx.Response(302, headers={"Location": "https://evil.test/secret"}), httpx.Response(500),
    httpx.Response(200, json=[]), httpx.Response(200, json={**_file(b"{}"), "type": "dir"}),
    httpx.Response(200, json={**_file(b"{}"), "encoding": "none"}),
    httpx.Response(200, json={**_file(b"{}"), "size": github_spec.MAX_BYTES + 1}),
    httpx.Response(200, json={**_file(b"{}"), "content": "invalid%base64"}),
    httpx.Response(200, json={**_file(b"{}"), "size": 1}),
    httpx.Response(200, json=_file(b"\xff")),
    httpx.Response(200, content=b"x" * (github_spec.MAX_RESPONSE + 1)),
    httpx.Response(200, content=b"x" * (github_spec.MAX_RESPONSE + 1), headers={"Content-Length": "1"}),
])
def test_rejects_unusable_upstream(client, monkeypatch, upstream):
    _mock(monkeypatch, lambda request: upstream if request.url.host == "api.github.com" else pytest.fail("redirect"))
    response = client.post(ENDPOINT, json=REQ)
    assert response.status_code == 422
    assert "secret upstream" not in response.text


def test_timeout_and_default_branch(client, monkeypatch):
    def handler(request):
        assert "ref" not in request.url.params
        raise httpx.ReadTimeout("private error", request=request)

    _mock(monkeypatch, handler)
    response = client.post(ENDPOINT, json={"repository": REQ["repository"], "path": REQ["path"]})
    assert response.status_code == 422 and "private error" not in response.text


def test_auth_required_before_fetch(client, monkeypatch):
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", "https://example.test")
    _mock(monkeypatch, lambda _: pytest.fail("unauthenticated request"))
    assert client.post(ENDPOINT, json=REQ).status_code == 401


def test_import_then_existing_registration(agent_db_context, agent_request, monkeypatch):
    conn, user_id = agent_db_context
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    _mock(monkeypatch, lambda _: httpx.Response(200, json=_file(json.dumps(agent_request).encode())))
    client = TestClient(create_app(lambda: nullcontext(conn)))
    before = conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s", (user_id,)).fetchone()[0]
    fetched = client.post(ENDPOINT, json=REQ)
    assert fetched.status_code == 200
    assert conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s", (user_id,)).fetchone()[0] == before
    saved = client.post("/api/agents", json=json.loads(fetched.json()["content"]))
    assert saved.status_code == 200, saved.text
    assert saved.json()["slots"]
    assert conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s", (user_id,)).fetchone()[0] == before + 1
