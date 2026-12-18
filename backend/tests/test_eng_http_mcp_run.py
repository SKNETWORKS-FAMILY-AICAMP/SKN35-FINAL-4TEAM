"""① 주소로 접속하는 MCP 서버로 실험 하나를 끝까지. 등록 → 워커·러너 CLI → 채점 → 리포트. 가짜 모델, 외부 접속 없음."""

import json
import logging
import socket
import sys
from contextlib import contextmanager
from threading import Thread
from time import sleep

import psycopg
import pytest
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, post, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_http_mcp import KEY, serve
from test_eng_runner_queue import runner_experiment

from slotagent import runner_execute
from slotagent.api.eng_app import create_app
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.loop import Dependencies
from slotagent.grading.pack_classify import classify
from slotagent.intake.runner_credentials import issue
from slotagent.workers import eng_serve
from slotagent.workers.registry import HANDLERS

SERVER = {"name": "list_releases", "schema": {"type": "object", "properties": {}}, "key": KEY}


class AskThenAnswer(FakeModel):
    """도구를 한 번 부르고, 결과를 받으면 답합니다. 시행 여러 개에 같이 씁니다."""

    def __init__(self):
        super().__init__([])

    def chat(self, **request):
        seen = any(m["role"] == "tool" for m in request["messages"])
        reply = Reply(text='{"label":"release"}', in_tokens=10, out_tokens=5) if seen else Reply(
            tool_calls=(ToolCall("1", "list_releases", "{}"),), in_tokens=10, out_tokens=5)
        self.replies = [*self.replies, reply]
        return super().chat(**request)


class HttpSpec:
    """등록 요청의 MCP 서버를 주소 방식으로 바꿔 보내는 클라이언트."""

    def __init__(self, client):
        self.client = client

    def post(self, path, json=None, **options):
        if path == "/api/agents":
            json["version"]["spec"]["mcp_servers"][0]["transport"] = "http"
        return self.client.post(path, json=json, **options)


@pytest.fixture
def platform(demo_db, monkeypatch):
    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack_id = prepare_database(conn, monkeypatch)
    client = TestClient(create_app(connect))
    return connect, client, create_draft(HttpSpec(client), pack_id)


def servers_file(tmp_path, url):
    path = tmp_path / "servers.json"
    path.write_text(json.dumps({"kind": "local", "timeout_sec": 5, "servers": {
        "github": {"url": url, "headers": {"Authorization": "Bearer ${CUSTOMER_KEY}"}}}}), encoding="utf-8")
    return path


def work(connect, stdio, model, **options):
    def no_other_tool(*_):
        raise AssertionError("조회는 주소 서버로만 가야 합니다.")

    return eng_serve.serve(connect, "w", deps=Dependencies(model, no_other_tool), stdio=stdio, classify=classify,
                           stats={kind: HANDLERS[kind] for kind in ("analyze", "report")}, idle_sec=0, drain=True, **options)


def check_done(connect, client, exp, seen, calls, url):
    status = client.get(f"/api/experiments/{exp}/status").json()
    assert status["status"] == "done", status
    results = client.get(f"/api/experiments/{exp}/results?final=true").json()
    assert results["reports"]
    report = client.get(f"/api/reports/{results['reports'][0]['report_id']}").json()
    with connect() as conn:
        spans = conn.execute("""SELECT s.tool_result,s.error FROM sa_spans s JOIN sa_trials t USING (trial_id)
                                WHERE t.experiment_id=%s AND s.kind='tool'""", (exp,)).fetchall()
        outcomes = conn.execute("SELECT DISTINCT status,run_outcome FROM sa_trials WHERE experiment_id=%s", (exp,)).fetchall()
    assert outcomes == [("finished", "completed")]
    assert len(spans) == len(calls) == status["trials_total"] and all("148" in r and e is None for r, e in spans)
    assert len({session for _, session, _ in seen if session}) == len(calls)   # 시행마다 새로 접속
    stored = json.dumps([spans, report], ensure_ascii=False)
    assert KEY not in stored and url not in stored
    return report


def test_worker_finishes_an_experiment_over_http(platform, monkeypatch, tmp_path):
    connect, client, exp = platform
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    post(client, f"/api/experiments/{exp}/run", None)
    with serve(**SERVER) as (url, seen, calls):
        work(connect, eng_serve.load_stdio(servers_file(tmp_path, url)), AskThenAnswer())
    check_done(connect, client, exp, seen, calls, url)


def test_worker_with_a_wrong_key_spends_nothing(platform, monkeypatch, tmp_path, caplog):
    connect, client, exp = platform
    monkeypatch.setenv("CUSTOMER_KEY", "wrong-key-123456")
    post(client, f"/api/experiments/{exp}/run", None)
    model = AskThenAnswer()
    caplog.set_level(logging.INFO)   # 운영 워커와 같은 수준 (eng_serve 의 basicConfig)
    with serve(**SERVER) as (url, _, calls):
        work(connect, eng_serve.load_stdio(servers_file(tmp_path, url)), model)
    assert not calls and not model.requests
    assert "HTTP 401" in caplog.text and "wrong-key-123456" not in caplog.text and url not in caplog.text
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM sa_cost_ledger").fetchone() == (0,)
        assert conn.execute("SELECT DISTINCT status,last_error FROM sa_jobs WHERE kind='run_trial'").fetchall() == [
            ("failed", "env_mcp_server_down")]
        # 세 번째 실패에서 풀이를 환경 오류로 닫음. 모두 환경 오류라 채점 없이 실험이 실패로 끝남 (12/18)
        assert conn.execute("SELECT DISTINCT status,outcome_reason,run_outcome FROM sa_trials").fetchall() == [
            ("error", "env_mcp_server_down", "env_error")]
    status = client.get(f"/api/experiments/{exp}/status").json()
    assert (status["status"], status["stop_reason"], status["trials"]["error"], status["trials_total"]) == (
        "failed", "job_failed", 12, 12)
    assert status["latest_grading_run_id"] is None


@contextmanager
def listening(app):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, lifespan="off"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]})
        thread.start()
        try:
            while not server.started:
                assert thread.is_alive()
                sleep(0.01)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(10)


@pytest.fixture
def runner(platform, monkeypatch, tmp_path):
    """러너 CLI 를 명령줄 그대로 부르는 함수. 모델만 가짜입니다."""
    connect, client, source = platform
    key = Ed25519PrivateKey.generate()
    with connect() as conn:
        agent, exp = runner_experiment(conn, source)
        monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", issue(conn, agent, key.public_key().public_bytes_raw()))
    pem = tmp_path / "runner.pem"
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    monkeypatch.setattr(runner_execute, "ProviderModel", AskThenAnswer)
    post(client, f"/api/experiments/{exp}/run", None)

    def run(base, servers, outbox):
        monkeypatch.setattr(sys, "argv", ["runner_execute", "--base-url", base, "--private-key", str(pem),
                                          "--outbox", str(tmp_path / outbox), "--stdio", str(servers)])
        return runner_execute.main()

    return connect, client, exp, run


def test_runner_cli_finishes_an_experiment_over_http(runner, monkeypatch, tmp_path, capsys):
    connect, client, exp, run = runner
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    total = client.get(f"/api/experiments/{exp}/status").json()["trials_total"]
    with listening(client.app) as base, serve(**SERVER) as (url, seen, calls):
        servers = servers_file(tmp_path, url)
        for number in range(total + 1):
            assert run(base, servers, f"{number}.json") == 0
        assert capsys.readouterr().out.strip().endswith("No work available")
    work(connect, None, AskThenAnswer())   # 채점·분석·리포트는 플랫폼 워커
    check_done(connect, client, exp, seen, calls, url)
