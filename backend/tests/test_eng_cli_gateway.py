"""① 고객 PC 의 에이전트: 이름만 등록 → 러너가 알리기 → 실험 → 원격 관문에서 풀이 → DB 채점까지. 임시 DB 와 로컬 HTTP 만 쓰고 모델은 안 부릅니다."""

import asyncio
import base64
import importlib
import json
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import psycopg
import pytest
import uvicorn
from conftest import ROOT, load
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from test_eng_gateway import client as mcp_client
from test_eng_remote_gateway import FAKE_CLI
from test_eng_worker import engine_db as engine_db

from slotagent import runner_cli
from slotagent.api.eng_app import create_app
from slotagent.common import contracts
from slotagent.engine import eng_cli, eng_cli_gateway, eng_remote_gateway
from slotagent.grading.pack_classify import classify
from slotagent.packs.loader import load_pack
from slotagent.workers.eng_main import grade_once, stats_once
from slotagent.workers.registry import HANDLERS

cli_runner = importlib.import_module("eng_cli_runner")   # scripts 경로는 test_eng_gateway 가 넣음
PACK = ROOT / "packs/it_ops/v0.5-350-1218"
HASH, CHANGED = "sha256:" + "a" * 64, "sha256:" + "b" * 64


@pytest.fixture(autouse=True)
def own_profiles(tmp_path, monkeypatch):
    """러너가 저장하는 연결이 이 PC 의 진짜 저장 자리에 안 들어가게."""
    monkeypatch.setattr("slotagent.runner_profiles.profile_root", lambda: tmp_path / "profiles" / "runner")


def about(setup=HASH, **more):
    return {"protocol": 1, "agent": {"name": "my-agent", "version": "0.1.0"}, "setup_hash": setup, "models": [], **more}


@pytest.fixture(scope="module")
def golden():
    """문항 → (도구 호출, 정답)."""
    out = {}
    for entry in json.loads((PACK / "pack.json").read_text(encoding="utf-8"))["golden"]:
        if entry["kind"] == "success" and entry["task_code"] in eng_cli.gradable("it_ops", PACK.name):
            trace = json.loads((PACK / entry["trace"]).read_text(encoding="utf-8"))
            out.setdefault(entry["task_code"], ([(s["name"], s["tool_args"]) for s in trace["spans"]
                                                 if s["kind"] == "tool" and s["name"] != "submit_answer"], json.loads(trace["final_answer"])))
    return out


@pytest.fixture(scope="module")
def pack_id(engine_db):
    with psycopg.connect(engine_db, autocommit=True) as conn:
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT 운영','active')")
        for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
            conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
        pack = load_pack(conn, PACK)
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        return pack


@pytest.fixture
def web(engine_db, pack_id, monkeypatch):
    conn = psycopg.connect(engine_db, autocommit=True)
    user, = conn.execute("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()||'@example.test','나') RETURNING user_id").fetchone()
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    monkeypatch.setenv("SLOTAGENT_CLI_AGENTS", "1")
    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731
    yield SimpleNamespace(conn=conn, http=TestClient(create_app(connect), raise_server_exceptions=False), connect=connect, pack=pack_id, user=user)
    conn.execute("UPDATE sa_jobs SET status='cancelled', leased_by=NULL, lease_until=NULL WHERE status IN ('queued','leased')")
    conn.close()


def linked(web, name="내 에이전트"):
    """이름 등록 + 러너 로그인."""
    made = web.http.post("/api/agents/cli", json={"name": name})
    assert made.status_code == 200, made.text
    made = contracts.validate("api", made.json(), part="register_cli_agent_response")
    key = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes_raw()).decode()
    login = web.http.post("/runner/v1/login", json={"connection_code": made["connection_code"], "public_key_base64": key})
    assert login.status_code == 200 and login.json()["agent_id"] == made["agent_id"], login.text
    return SimpleNamespace(agent=made["agent_id"], auth={"Authorization": f"Bearer {login.json()['runner_token']}"})


def tell(web, mine, **body):
    return web.http.post("/runner/v1/cli/agent", json=about(**body), headers=mine.auth)


def experiment(web, mine, tasks=None, run_it=True):
    version = tell(web, mine).json()
    return start(web, version["agent_version_id"], version["slot_id"], tasks, run_it)


def start(web, version, slot, tasks=None, run_it=True, other=None):
    baseline, = web.conn.execute("SELECT candidate_id FROM sa_candidates WHERE slot_id=%s AND is_baseline", (slot,)).fetchone()
    chosen = [baseline, *([other] if other else [])]
    ask = {"agent_version_id": version, "slot_id": slot, "pack_version_id": web.pack, "candidate_ids": chosen}
    plan = web.http.post("/api/experiments/plan-proposal", json=ask)
    assert plan.status_code == 200, plan.text
    plan = plan.json()
    picked = {**plan["plan"], "tasks": tasks(plan["plan"]["tasks"]) if tasks else plan["plan"]["tasks"]}
    made = web.http.post("/api/experiments", json={
        **{k: ask[k] for k in ("agent_version_id", "slot_id", "pack_version_id")}, "kind": "compare" if other else "diagnose",
        "candidates": chosen, "prereg": plan["prereg"], "plan": picked, "reps": plan["reps"], "proposal": {"request": ask, "as_of": plan["as_of"]}})
    if run_it and made.status_code == 200:
        run = web.http.post(f"/api/experiments/{made.json()['experiment_id']}/run")
        assert run.status_code == 200, run.text
        return SimpleNamespace(id=made.json()["experiment_id"], plan=plan, trials=run.json()["trials_total"])
    return made


@asynccontextmanager
async def gateway(web, **options):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        made = eng_cli_gateway.CliGateway(web.connect, f"http://127.0.0.1:{port}", **options)
        server = eng_remote_gateway.DrainingServer(made, "127.0.0.1", port)
        listener.listen()
        task = asyncio.create_task(server._serve([listener]))
        while not server.started:
            await asyncio.sleep(0.01)
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}{eng_remote_gateway.PREFIX}/", trust_env=False, timeout=30) as http:
                yield SimpleNamespace(gateway=made, http=http)
        finally:
            server.should_exit = True
            await task


async def take(at, mine, setup=HASH):
    return await at.http.post("start", json={"protocol": 1, "setup_hash": setup}, headers=mine.auth)


async def finish(at, mine, given, **more):
    return await at.http.post("finish", headers=mine.auth, json={
        "trial_id": given["trial_id"], "attempt": given["attempt"], "exit_code": 0, "reason": None, "usage": None, **more})


PLANNED = ("temporary_unavailable", "permission_denied")   # 문항이 일부러 내는 도구 오류


async def play(given, steps):
    async with mcp_client(SimpleNamespace(url=given["mcp_url"]), SimpleNamespace(credential=given["mcp_token"])) as session:
        for name, args in steps:
            result = await session.call_tool(name, args)
            # 일부러 한 번 실패시키는 도구가 있는 문항은 기준 풀이도 같은 오류를 받고 다시 부름
            assert not result.is_error or any(e in result.content[0].text for e in PLANNED), (name, result.content[0].text)


def code_of(web, given):
    return web.conn.execute("SELECT k.code FROM sa_trials t JOIN sa_tasks k USING (task_id) WHERE trial_id=%s", (given["trial_id"],)).fetchone()[0]


def state(web, given):
    return web.conn.execute("""SELECT t.status, t.attempt, j.status, j.attempts FROM sa_trials t JOIN sa_jobs j ON j.payload->>'trial_id'=t.trial_id::text
                                WHERE t.trial_id=%s""", (given["trial_id"],)).fetchone()


def test_name_only_agent_gets_versions_from_the_runner(web, monkeypatch):
    http = web.http
    assert http.post("/api/agents/cli", json={"name": "  "}).status_code == 422
    assert http.post("/api/agents/cli", json={"name": "x", "command": "python a.py"}).status_code == 422
    mine = linked(web)
    listed = next(a for a in http.get("/api/agents").json()["agents"] if a["agent_id"] == mine.agent)
    assert listed["runner"] and listed["cli"] and listed["agent_version_id"] is None and listed["slots"] == []
    assert http.get("/api/agents").json()["cli_open"] is True
    seen = http.get(f"/api/agents/cli/{mine.agent}").json()   # 토큰은 받았고 러너가 아직 정보를 안 알림
    assert (seen["linked"], seen["version"], seen["run"]) == (True, None, None)
    for action in ("archive", "restore"):   # 버전이 없어도 보관하고 풀 수 있음
        assert http.post(f"/api/agents/{mine.agent}/{action}").status_code == 200
    assert http.post(f"/api/agents/{mine.agent}/runner/link-code").status_code == 200
    assert http.get(f"/api/agents/cli/{mine.agent}").json()["waiting"] is True

    first = tell(web, mine)
    assert first.status_code == 200, first.text
    assert contracts.validate("api", first.json(), part="cli_agent_response")["version_no"] == 1
    assert tell(web, mine).json() == first.json()                      # 같은 내용이면 새 버전을 안 만듦
    assert tell(web, mine, setup=CHANGED).json()["version_no"] == 2    # 설정이 바뀌면 새 버전
    assert tell(web, mine).json() == first.json()                      # 옛 설정으로 돌아가면 그 버전을 다시 씀 (두 버전 비교, 12/28)
    row = web.conn.execute("SELECT connection_type, control_level, model, model_provider, temperature, instructions, spec FROM sa_agent_versions "
                           "WHERE agent_version_id=%s", (first.json()["agent_version_id"],)).fetchone()
    assert row[:6] == ("cli", "C1", None, None, None, None) and row[6]["runtime"]["answer_tool"] and len(row[6]["tools"]) == 59

    assert (tell(web, mine, protocol=2).status_code, tell(web, mine, protocol=2).json()) == (409, {"code": "protocol_mismatch"})
    assert tell(web, mine, command="python a.py").status_code == 422   # 실행 명령은 받지 않음
    assert http.post("/runner/v1/cli/agent", json=about()).status_code == 401
    assert http.get(f"/api/agents/cli/{mine.agent}").json()["version"]["version_no"] == 2
    stranger, = web.conn.execute("INSERT INTO sa_users (email, name) VALUES ('other@example.com', '남') RETURNING user_id").fetchone()
    web.conn.execute("UPDATE sa_agents SET owner_id=%s WHERE agent_id=%s", (stranger, mine.agent))
    assert http.get(f"/api/agents/cli/{mine.agent}").status_code == 404   # 남의 에이전트
    monkeypatch.delenv("SLOTAGENT_CLI_AGENTS")
    assert http.post("/api/agents/cli", json={"name": "x"}).status_code == 404
    assert http.get("/api/agents").json()["cli_open"] is False


def test_unknown_model_is_allowed_only_for_cli(web):
    add = """INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,model,temperature,instructions,spec,spec_hash)
             VALUES (%s,9,%s,'C1',%s,%s,%s,%s,'{}','h')"""
    agent = linked(web).agent
    for values in (("runner", "openai", None, 0, ""), ("spec_upload", None, None, None, None), ("cli", "openai", "m", 0, "지시문")):
        with pytest.raises(psycopg.errors.CheckViolation):
            web.conn.execute(add, (agent, *values))


def test_other_registered_agents_cannot_use_the_cli_routes_or_compare_with_it(web):
    mine = linked(web)
    version = tell(web, mine).json()
    body = {**load("api_and_jobs.json")["api.register_agent_request"]}
    added = web.http.post("/api/agents", json=body).json()
    whole = next((s for s in added["slots"] if s["service"] is None), None)
    if whole:   # 우리 엔진으로 실행할 수 없는 상대라 고를 수 없음
        assert version["agent_version_id"] not in [o["agent_version_id"] for o in
                                                   web.http.get(f"/api/slots/{whole['slot_id']}/opponents").json()["opponents"]]
    made = web.http.post(f"/api/slots/{version['slot_id']}/candidates", json={
        "label": "B", "name": "다른 것", "component_spec": {"schema_version": 1, "kind": "whole_agent", "run_by": "engine",
                                                          "agent_version_id": version["agent_version_id"]}})
    assert made.status_code == 404


def test_only_open_dev_tasks_can_be_planned(web, golden):
    mine = linked(web)
    plan = experiment(web, mine, run_it=False)
    assert plan.status_code == 200, plan.text
    codes = [c for c, in web.conn.execute("""SELECT k.code FROM sa_experiments e, jsonb_array_elements(e.plan->'tasks') p JOIN sa_tasks k
                                             ON k.task_id=(p->>'task_id')::bigint WHERE e.experiment_id=%s""", (plan.json()["experiment_id"],))]
    assert len(codes) == 14 and set(codes) <= set(golden)
    held, = web.conn.execute("SELECT min(task_id) FROM sa_tasks JOIN sa_templates t USING (template_id) WHERE t.split='held'").fetchone()
    closed, = web.conn.execute("""SELECT min(task_id) FROM sa_tasks k JOIN sa_templates t USING (template_id)
                                   WHERE t.split='dev' AND k.code<>ALL(%s)""", (list(golden),)).fetchone()
    before = web.conn.execute("SELECT count(*) FROM sa_experiments").fetchone()
    for task in (held, closed):
        refused = experiment(web, mine, tasks=lambda tasks, task=task: [*tasks[:2], {"task_id": task, "batch_no": 1}], run_it=False)
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid_plan"), refused.text
    assert web.conn.execute("SELECT count(*) FROM sa_experiments").fetchone() == before


def test_agent_solves_an_experiment_and_grading_finishes_it(web, golden):
    mine, other = linked(web), linked(web, "다른 사람")
    tell(web, other)
    exp = experiment(web, mine)
    assert exp.trials == 14 and "참고 결과" in exp.plan["warnings"][0]
    expected = {}

    async def case():
        async with gateway(web) as at:
            assert (await at.http.post("start", json={"protocol": 1, "setup_hash": HASH})).status_code == 401
            assert (await take(at, other)).status_code == 204              # 남의 풀이는 안 보임
            changed = await take(at, mine, CHANGED)
            assert (changed.status_code, changed.json()) == (409, {"code": "setup_changed"})
            assert (await at.http.post("start", json={"protocol": 2, "setup_hash": HASH}, headers=mine.auth)).json() == {"code": "protocol_mismatch"}
            assert (await at.http.post("start", json={"protocol": 1, "setup_hash": HASH, "task_code": "x"}, headers=mine.auth)).status_code == 422
            for number in range(exp.trials):
                response = await take(at, mine)
                assert response.status_code == 200, response.text
                given = contracts.validate("api", response.json(), part="cli_start_response")
                steps, answer = golden[code_of(web, given)]
                submit = ("submit_answer", {"answer": answer})
                mark = {"trial_id": given["trial_id"], "attempt": given["attempt"]}
                if number == 0:
                    assert (await take(at, mine)).json() == {"code": "too_many_trials"}
                    assert (await at.http.post("heartbeat", json=mark, headers=other.auth)).status_code == 404
                    beat = await at.http.post("heartbeat", json=mark, headers=mine.auth)
                    assert beat.status_code == 200 and 0 < beat.json()["remaining_sec"] <= 300
                want, more = ("completed", True, None), {}
                if number == 1:      # 우리 도구를 안 쓰고 맞힘 → 보류
                    await play(given, [submit])
                    expected[given["trial_id"]] = (False, "undecidable")   # 보류는 성공률 분모에서 빠짐
                elif number == 2:    # 틀린 답
                    await play(given, [*steps, ("submit_answer", {"answer": {"nope": 1}})])
                    expected[given["trial_id"]] = (False, "ok")
                elif number == 3:    # 답 없이 죽음
                    more, want = {"exit_code": 1, "reason": "agent_crash"}, ("agent_error", False, "agent_crash")
                    expected[given["trial_id"]] = (False, "ok")
                else:
                    await play(given, [*steps, submit])
                    more = {"usage": {"in_tokens": 100, "out_tokens": 20}}
                    expected[given["trial_id"]] = (True, "ok")
                done = await finish(at, mine, given, **more)
                assert done.status_code == 200, done.text
                body = contracts.validate("api", done.json(), part="cli_finish_response")
                assert (body["run_outcome"], body["submitted"], body["outcome_reason"]) == want
                assert (await finish(at, mine, given)).json() == body      # 다시 보내도 같은 응답
                assert (await finish(at, other, given)).status_code == 404
            assert (await take(at, mine)).status_code == 204

    asyncio.run(case())
    rows = web.conn.execute("""SELECT DISTINCT record_source, cost_source, cost_krw, in_tokens, llm_sec, container_used, relay_used, signature
                               FROM sa_trials WHERE experiment_id=%s""", (exp.id,)).fetchall()
    assert rows == [("gateway", "none", None, None, None, False, False, None)]   # 모르는 값은 0 이 아니라 빈칸
    assert web.conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE experiment_id=%s", (exp.id,)).fetchone() == (0,)
    reported = web.conn.execute("""SELECT count(*) FROM sa_spans s JOIN sa_trials t USING (trial_id) WHERE t.experiment_id=%s
                                   AND s.attributes->'gateway.reported_usage'->>'in_tokens'='100'""", (exp.id,)).fetchone()
    assert reported == (exp.trials - 3,)

    assert grade_once(web.connect, "채점", classify=classify)   # 판정기 설정이 없어 모델을 안 부름
    grades = {trial: tuple(rest) for trial, *rest in web.conn.execute(
        "SELECT trial_id, success, judge_status FROM sa_trial_grades JOIN sa_trials USING (trial_id) WHERE experiment_id=%s", (exp.id,))}
    assert grades == expected
    assert web.conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp.id,)).fetchone() == ("done",)
    status = web.http.get(f"/api/experiments/{exp.id}/status")
    assert status.status_code == 200 and status.json()["status"] == "done", status.text
    run = web.http.get(f"/api/agents/cli/{mine.agent}").json()["run"]   # 화면이 보여 주는 수가 채점 결과와 같음
    counts = dict(web.conn.execute("""SELECT CASE WHEN g.success THEN 'passed' WHEN g.judge_status='undecidable' THEN 'held' ELSE 'failed' END, count(*)
                                        FROM sa_trial_grades g JOIN sa_trials t USING (trial_id) WHERE t.experiment_id=%s GROUP BY 1""", (exp.id,)).fetchall())
    assert run["status"] == "done" and run["total"] == run["ended"] == 14
    assert {k: run[k] for k in ("passed", "held", "failed")} == {"passed": 0, "held": 0, "failed": 0} | counts


def test_lost_runner_gives_the_trial_back_up_to_three_times(web):
    mine = linked(web)
    exp = experiment(web, mine, tasks=lambda tasks: tasks[:1])

    async def case():
        async with gateway(web, lost_sec=0.3) as at:
            for attempt in (1, 2, 3):
                given = (await take(at, mine)).json()
                assert given["attempt"] == attempt and state(web, given) == ("running", attempt, "leased", attempt)
                while at.gateway._busy:
                    await asyncio.sleep(0.05)
                assert (await finish(at, mine, given)).status_code == 404   # 늦게 온 결과는 받지 않음
                if attempt < 3:
                    assert state(web, given) == ("pending", attempt + 1, "queued", attempt)
            assert (await take(at, mine)).status_code == 204
            return given

    given = asyncio.run(case())
    assert state(web, given)[0] == "error"
    assert web.conn.execute("SELECT run_outcome, outcome_reason FROM sa_trials WHERE trial_id=%s", (given["trial_id"],)).fetchone() == ("env_error", "env_worker_lost")
    assert web.conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp.id,)).fetchone() == ("failed",)


def test_runner_script_solves_with_a_command_on_this_pc(web, golden, tmp_path, monkeypatch, capsys):
    """scripts/eng_cli_runner.py: 연결 코드 → 에이전트 알리기 → 웹에서 시작할 때까지 기다림 → 풀이. 파일이 바뀌면 새 버전."""
    monkeypatch.setattr(cli_runner, "POLL_SEC", 0.1)
    monkeypatch.setenv("SOME_TOKEN", "1")   # 짧은 값 때문에 출력의 숫자가 가려지지 않음
    monkeypatch.chdir(tmp_path)
    file = tmp_path / "my_agent.py"
    # 켜 둔 진짜 도구처럼 연습 도구 밖의 주소를 먼저 부름. 러너가 막고 화면에 알려야 함
    file.write_text("import httpx\ntry: httpx.get('http://real-tool.test/send')\nexcept httpx.HTTPError: pass\n" + FAKE_CLI
                    + 'print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 3}}))\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="HTTPS_PROXY"):   # 길목 설정은 덮을 수 없고, 연결 코드도 쓰지 않음
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
        asyncio.run(cli_runner.main(["--url", "http://127.0.0.1:9", "--code", "x", "--agent-version", "1", "--pass-env", "HTTPS_PROXY", "--", sys.executable]))
    monkeypatch.delenv("HTTPS_PROXY")
    made = web.http.post("/api/agents/cli", json={"name": "내 에이전트"}).json()

    async def case():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(create_app(web.connect), lifespan="off", log_level="error"))
            listener.listen()
            api = asyncio.create_task(server._serve([listener]))
            async with gateway(web) as at:
                steps, answer = golden["DEPLOY_RELEASE_LINK-001"]
                running = asyncio.create_task(cli_runner.main([
                    "--url", url, "--gateway-url", at.gateway.url.rsplit("/runner/", 1)[0], "--code", made["connection_code"], "--name", "my-agent",
                    "--agent-version", "0.1.0", "--model", "openai:gpt-5.4-mini", "--wait", "60", "--",
                    sys.executable, "my_agent.py", "{mcp_url}", json.dumps([*steps, ["submit_answer", {"answer": answer}]])]))
                while not running.done() and not (row := web.conn.execute(
                        "SELECT agent_version_id, slot_id FROM sa_agent_versions JOIN sa_slots USING (agent_version_id) WHERE agent_id=%s AND service IS NULL", (made["agent_id"],)).fetchone()):
                    await asyncio.sleep(0.1)
                assert not running.done(), await running
                exp = await asyncio.to_thread(start, web, *row, tasks=lambda tasks: tasks[:1])
                results = await running
                # 한 번 연결한 뒤에는 코드 없이. 점검은 풀이도 버전도 만들지 않음
                again = ["--url", url, "--gateway-url", at.gateway.url.rsplit("/runner/", 1)[0], "--name", "my-agent", "--agent-version", "0.1.0",
                         "--wait", "0"]
                command = ["--", sys.executable, "my_agent.py", "{mcp_url}", "x"]
                assert await cli_runner.main([*again, "--check", *command]) == []
                assert web.conn.execute("SELECT count(*) FROM sa_agent_versions WHERE agent_id=%s", (made["agent_id"],)).fetchone() == (1,)
                assert await cli_runner.main([*again, *command]) == []
                assert web.conn.execute("SELECT count(*) FROM sa_agent_versions WHERE agent_id=%s", (made["agent_id"],)).fetchone() == (2,)
                with pytest.raises(SystemExit, match="저장한 연결이 없습니다"):
                    await cli_runner.main([*again, "--profile", "other", *command])
                web.conn.execute("UPDATE sa_agents SET runner_token_revoked_at=now() WHERE agent_id=%s", (made["agent_id"],))
                for extra in (["--check"], []):
                    with pytest.raises(SystemExit, match="연결이 끊겼습니다"):
                        await cli_runner.main([*again, *extra, *command])
            server.should_exit = True
            await api
            return exp, results

    exp, results = asyncio.run(case())
    assert results == [{"submitted": True, "run_outcome": "completed", "outcome_reason": None}]
    assert web.conn.execute("SELECT status, record_source FROM sa_trials WHERE experiment_id=%s", (exp.id,)).fetchall() == [("finished", "gateway")]
    assert [r for r, in web.conn.execute("""SELECT s.attributes->'gateway.reported_usage' FROM sa_spans s JOIN sa_trials USING (trial_id)
        WHERE experiment_id=%s AND s.attributes ? 'gateway.reported_usage'""", (exp.id,))] == [{"in_tokens": 12, "out_tokens": 3}]
    shown = capsys.readouterr().out
    assert "막은 주소: real-tool.test:80" in shown and made["connection_code"] not in shown
    command, before = cli_runner.prepare([sys.executable, "my_agent.py", "{mcp_url}"], [])
    assert command[1] == str(file.resolve())   # 빈 폴더에서 실행해도 찾음
    file.write_text(FAKE_CLI + "\n", encoding="utf-8")
    assert cli_runner.prepare([sys.executable, "my_agent.py", "{mcp_url}"], [])[1] != before


def test_connection_code_may_start_with_a_dash(monkeypatch):
    seen = []

    def connect(url, profile, code):
        seen.append(code)
        raise SystemExit("여기까지")
    monkeypatch.setattr(cli_runner, "connect", connect)
    for command in (["--code", "-abc"], ["--code=-abc"], []):
        with pytest.raises(SystemExit, match="여기까지"):
            asyncio.run(cli_runner.main(["--url", "http://127.0.0.1:9", *command, "--agent-version", "1", "--", sys.executable, "--code", "x"]))
    assert seen == ["-abc", "-abc", None]


def test_runner_sends_again_while_the_server_is_replaced(monkeypatch):
    monkeypatch.setattr(cli_runner, "POLL_SEC", 0)
    answers = [httpx.ConnectError("x"), httpx.Response(502), httpx.Response(504), httpx.Response(503)]

    def reply(request):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def send():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply), base_url="http://x") as http:
            return (await cli_runner._post(http, "finish", {})).status_code

    assert asyncio.run(send()) == 503 and not answers   # 503 은 관문이 답한 것이라 부르는 쪽이 정함
    monkeypatch.setattr(cli_runner, "OUTAGE_SEC", -1)
    answers.append(httpx.ConnectError("x"))
    with pytest.raises(SystemExit, match="연결하지 못했습니다"):
        asyncio.run(send())


def test_stopped_experiment_and_dead_gateway_leave_nothing_running(web, golden):
    mine = linked(web)
    exp = experiment(web, mine, tasks=lambda tasks: tasks[:2])

    async def case():
        async with gateway(web) as at:
            given = (await take(at, mine)).json()
            assert web.http.post(f"/api/experiments/{exp.id}/stop", json={}).status_code == 200
            steps, answer = golden[code_of(web, given)]
            await play(given, [*steps, ("submit_answer", {"answer": answer})])
            assert (await finish(at, mine, given)).status_code == 404   # 멈춘 실험에는 저장하지 않음
            assert state(web, given)[0::2] == ("cancelled", "cancelled")
            assert (await take(at, mine)).status_code == 204

    asyncio.run(case())
    again = experiment(web, mine, tasks=lambda tasks: tasks[:1])
    at = eng_cli_gateway.CliGateway(web.connect, "http://127.0.0.1:1")
    first = at._assign(mine.agent, HASH)
    assert at._assign(mine.agent, HASH) is None
    web.conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE job_id=%s", (first.job["job_id"],))   # 관문이 꺼진 뒤
    second = at._assign(mine.agent, HASH)
    assert second.row["trial_id"] == first.row["trial_id"] and second.row["attempt"] == 2 and again.trials == 1


def finish_experiment(web, exp):
    """채점 → 분석 → 리포트까지 실제 워커 함수로."""
    assert grade_once(web.connect, "채점", classify=classify)
    while stats_once(web.connect, "분석", handlers={k: HANDLERS[k] for k in ("analyze", "report")}):
        pass
    assert web.conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp.id,)).fetchone() == ("done",)
    verdict, reason, codes, diff, dropped = web.conn.execute(
        """SELECT c.verdict, c.reason, c.reason_codes, c.diff::float8, c.exclusions->'by_reason'->'isolation_unverified'
             FROM sa_comparisons c JOIN sa_analyses USING (analysis_id) WHERE experiment_id=%s AND metric='success_rate'""", (exp.id,)).fetchone()
    assert dropped == 0 and "격리를 확인하지 못함" in reason and "isolation_unverified" in codes
    return SimpleNamespace(verdict=verdict, codes=codes, diff=diff)


async def solve(web, at, mine, golden, setup, wrong=False):
    """풀이 하나를 골든대로 (wrong 이면 틀린 답). 줄 것이 없으면 상태 코드."""
    response = await take(at, mine, setup)
    if response.status_code != 200:
        return response.status_code
    given = response.json()
    steps, answer = golden[code_of(web, given)]
    await play(given, [*steps, ("submit_answer", {"answer": {"nope": 1} if wrong else answer})])
    assert (await finish(at, mine, given)).status_code == 200


def test_two_versions_are_compared_but_never_adopted(web, golden):
    mine, stranger = linked(web), linked(web, "다른 사람")
    old, new = tell(web, mine).json(), tell(web, mine, setup=CHANGED).json()
    assert tell(web, mine).json() == old and new["version_no"] == 2      # 옛 버전을 다시 알려도 버전이 안 늘어남
    foreign = tell(web, stranger, setup="sha256:" + "c" * 64).json()
    path = f"/api/agents/cli/{mine.agent}/versions/{old['agent_version_id']}/against/"
    assert web.http.post(path + str(foreign["agent_version_id"])).status_code == 404
    pair = web.http.post(path + str(new["agent_version_id"]))
    assert pair.status_code == 200 and web.http.post(path + str(new["agent_version_id"])).json() == pair.json(), pair.text
    shown = web.http.get(f"/api/agents/cli/{mine.agent}").json()
    assert [v["version_no"] for v in shown["versions"]] == [2, 1] and shown["tool_slots"]

    # 러너가 알린 적 없는 구성은 직접 넣어도 실험이 안 만들어짐
    spec, = web.conn.execute("SELECT component_spec FROM sa_candidates WHERE slot_id=%s AND is_baseline", (foreign["slot_id"],)).fetchone()
    fake = web.http.post(f"/api/slots/{old['slot_id']}/candidates", json={"label": "X", "name": "남의 것", "component_spec": spec}).json()
    refused = start(web, old["agent_version_id"], old["slot_id"], other=fake["candidate_id"])
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_spec"), refused.text

    exp = start(web, old["agent_version_id"], old["slot_id"], lambda tasks: tasks[::5], other=pair.json()["candidate_id"])
    assert len(exp.plan["plan"]["tasks"]) == len(golden) and exp.trials == 28 and "채택은 판정하지 않습니다" in exp.plan["warnings"][0]

    async def case():
        async with gateway(web) as at:
            for _ in range(14):      # 두 버전을 번갈아. 옛 버전은 모두 틀림
                assert await solve(web, at, mine, golden, HASH, wrong=True) is None
                assert await solve(web, at, mine, golden, CHANGED) is None
            assert await solve(web, at, mine, golden, HASH) == 204

    asyncio.run(case())
    by_setup = web.conn.execute("""SELECT ec.config_snapshot->'whole_agent'->>'setup_hash', count(*) FROM sa_trials t
        JOIN sa_experiment_candidates ec USING (experiment_candidate_id) WHERE t.experiment_id=%s AND t.status='finished' GROUP BY 1 ORDER BY 1""", (exp.id,)).fetchall()
    assert by_setup == [(HASH, 14), (CHANGED, 14)]
    out = finish_experiment(web, exp)
    assert out.diff == 1 and out.verdict == "hold"     # 모든 문항에서 이겨도 채택은 안 함


def test_tools_are_swapped_without_touching_the_agent(web, golden):
    mine = linked(web)
    version = tell(web, mine).json()["agent_version_id"]
    slot = max(web.http.get(f"/api/agents/cli/{mine.agent}").json()["tool_slots"], key=lambda s: s["tools"])
    made = web.http.post(f"/api/slots/{slot['slot_id']}/candidates/auto", json={"pack_version_id": web.pack})
    assert made.status_code == 200, made.text
    search = next(c for c in made.json()["candidates"] if c["label"] == "S")
    for spec in ({"kind": "prompt", "instructions": "다르게"}, {"kind": "model", "model": "gpt-5.4-mini"}):   # 고객 프로그램 안에 있어 못 바꿈
        c = web.http.post(f"/api/slots/{slot['slot_id']}/candidates", json={"label": spec["kind"].title(), "name": "x", "component_spec": {"schema_version": 1, **spec}})
        assert c.status_code == 200, c.text
        assert start(web, version, slot["slot_id"], other=c.json()["candidate_id"]).status_code == 422
    exp = start(web, version, slot["slot_id"], lambda tasks: tasks[::5], other=search["candidate_id"])
    assert exp.trials == 28
    seen = set()

    async def case():
        async with gateway(web) as at:
            for _ in range(exp.trials):
                given = (await take(at, mine)).json()       # 같은 에이전트라 두 후보의 풀이를 다 받음
                snap, = web.conn.execute("""SELECT config_snapshot FROM sa_trials JOIN sa_experiment_candidates USING (experiment_candidate_id)
                                            WHERE trial_id=%s""", (given["trial_id"],)).fetchone()
                hidden = set(snap.get("tool_search", {}).get("deferred", []))
                (steps, answer), searched = golden[code_of(web, given)], False
                async with mcp_client(SimpleNamespace(url=given["mcp_url"]), SimpleNamespace(credential=given["mcp_token"])) as session:
                    names = {t.name for t in (await session.list_tools()).tools}
                    assert not names & hidden and ({"search_tools", "use_found_tool"} <= names) == bool(hidden)
                    for name, args in steps:
                        if name in hidden:
                            wrapped = {"name": name, "arguments": args}
                            if not searched:      # 찾기 전에는 못 부름
                                assert (await session.call_tool("use_found_tool", wrapped)).is_error
                            searched = True
                            seen.add(name)
                            found = json.loads((await session.call_tool("search_tools", {"query": name})).content[0].text)
                            assert name in [t["name"] for t in found["tools"]] and all(t["parameters"] for t in found["tools"])
                            name, args = "use_found_tool", wrapped
                        result = await session.call_tool(name, args)
                        assert not result.is_error or any(e in result.content[0].text for e in PLANNED), result
                    await session.call_tool("submit_answer", {"answer": answer})
                assert (await finish(at, mine, given)).status_code == 200

    asyncio.run(case())
    assert seen
    names = {n for n, in web.conn.execute("SELECT DISTINCT s.name FROM sa_spans s JOIN sa_trials USING (trial_id) WHERE experiment_id=%s AND s.kind='tool'", (exp.id,))}
    assert "search_tools" in names and seen <= names and "use_found_tool" not in names    # 기록에는 실제 도구 이름
    out = finish_experiment(web, exp)
    assert out.diff == 0 and out.verdict == "hold"


# 문항 글로 답을 고르는 가짜 에이전트. argv = MCP 주소, 답안 파일, 틀리게 풀지. 문항은 FAKE_CLI 처럼 표준 입력으로 받음
PICKS = """import json, pathlib, runpy, sys, io
prompt = sys.stdin.read()
url, book, wrong = sys.argv[1:4]
steps, answer = next(v for k, v in json.loads(pathlib.Path(book).read_text(encoding="utf-8")).items() if k in prompt)
if wrong == "1": answer = {"nope": 1}
sys.stdin = io.StringIO(prompt)
sys.argv = ["fake", url, json.dumps([*steps, ["submit_answer", {"answer": answer}]])]
"""


def answer_book(web, golden, folder):
    rows = web.conn.execute("SELECT code, prompt FROM sa_tasks WHERE code=ANY(%s)", (list(golden),)).fetchall()
    book = folder / "book.json"
    book.write_text(json.dumps({prompt: golden[code] for code, prompt in rows}), encoding="utf-8")
    return book


def test_runner_script_prepares_codex_without_customer_tools(tmp_path, monkeypatch):
    (tmp_path / "config.toml").write_text('model = "gpt-x"\nsandbox_mode = "danger-full-access"\n[mcp_servers.slack]\nurl = "https://real"\n'
                                          '[plugins."p"]\nenabled = true\n', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(cli_runner, "resolve_codex", lambda name: Path(sys.executable))
    command, more, rules = cli_runner.codex(["codex", "-m", "gpt-y"])
    line = " ".join(command)
    assert 'model="gpt-x"' in line and command[-3:] == ["-m", "gpt-y", "-"] and "{mcp_url}" in line
    assert not any(word in line for word in ("slack", "plugins", "danger")) and rules is None
    before = cli_runner.prepare(command, [], None, more)[1]
    (tmp_path / "AGENTS.md").write_text("짧게", encoding="utf-8")   # 지시문이 바뀌면 새 버전
    command, more, rules = cli_runner.codex(["codex", "-m", "gpt-y"])
    assert rules.decode() == "짧게" and cli_runner.prepare(command, [], None, more)[1] != before
    assert cli_runner.reported_usage("그냥 글\n{}") is None


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
def test_powershell_script_is_allowed_but_not_a_shell_line(tmp_path):
    script = tmp_path / "agent.ps1"
    script.write_text("exit 0", encoding="utf-8")
    ok = ["powershell", "-NoProfile", "-File", str(script), "{mcp_url}"]
    assert cli_runner.push_args(ok, "문항", "http://x")[0][-1] == "http://x"
    for bad in (["powershell", "-Command", "ls"], ["powershell", "-File", "none.ps1"], [*ok, "{prompt}"], ["powershell", "-c", "x", *ok[1:]], ["cmd", "/c", "x"]):
        with pytest.raises(ValueError, match="셸"):
            cli_runner.push_args(bad, "문항", "http://x")


def test_runner_script_alternates_two_commands(web, golden, tmp_path, monkeypatch):
    """--vs: 한 번 로그인해 두 버전의 풀이를 모두 받음."""
    monkeypatch.setattr(cli_runner, "POLL_SEC", 0.1)
    monkeypatch.chdir(tmp_path)
    book = answer_book(web, golden, tmp_path)
    for name in ("old.py", "new.py"):
        (tmp_path / name).write_text(PICKS + f"# {name}\n" + FAKE_CLI, encoding="utf-8")
    made = web.http.post("/api/agents/cli", json={"name": "내 에이전트"}).json()
    line = ["--code", made["connection_code"], "--name", "my-agent", "--agent-version", "1"]
    with pytest.raises(SystemExit, match="--agent-version"):
        asyncio.run(cli_runner.main(["--url", "http://127.0.0.1:9", *line, "--", sys.executable, "old.py", "--vs", sys.executable, "new.py"]))

    def begin():
        shown = web.http.get(f"/api/agents/cli/{made['agent_id']}").json()["versions"]
        new, old = (v["agent_version_id"] for v in shown)
        pair = web.http.post(f"/api/agents/cli/{made['agent_id']}/versions/{old}/against/{new}").json()
        return start(web, old, pair["slot_id"], tasks=lambda tasks: tasks[:2], other=pair["candidate_id"])

    async def case():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(create_app(web.connect), lifespan="off", log_level="error"))
            listener.listen()
            api = asyncio.create_task(server._serve([listener]))
            async with gateway(web) as at:
                running = asyncio.create_task(cli_runner.main([
                    "--url", url, "--gateway-url", at.gateway.url.rsplit("/runner/", 1)[0], *line, "--agent-version", "2", "--wait", "60", "--",
                    sys.executable, "old.py", "{mcp_url}", str(book), "1", "--vs", sys.executable, "new.py", "{mcp_url}", str(book), "0"]))
                while not running.done() and web.conn.execute("SELECT count(*) FROM sa_agent_versions WHERE agent_id=%s", (made["agent_id"],)).fetchone()[0] < 2:
                    await asyncio.sleep(0.1)
                assert not running.done(), await running
                exp = await asyncio.to_thread(begin)
                results = await running
            server.should_exit = True
            await api
            return exp, results

    exp, results = asyncio.run(case())
    assert exp.trials == 4 and len(results) == 4 and all(r["submitted"] for r in results), results
    assert finish_experiment(web, exp).diff == 1


def test_role4_runner_works_with_our_gateway(web, golden, tmp_path, monkeypatch):
    """④ 의 runner_cli.py 를 고치지 않고 우리 서버에 붙임. Codex 만 가짜(모델은 안 부름)."""
    fake = tmp_path / "codex.py"
    fake.write_text(f"""import json, os, sys
args = sys.argv[1:]
if args[:2] == ["mcp", "list"]:
    url = next((json.loads(a.split("=", 1)[1]) for a in args if a.startswith("mcp_servers.slotagent_eval.url=")), None)
    print(json.dumps([{{"name": "slotagent_eval", "enabled": True, "transport": {{"url": url, "bearer_token_env_var": "SLOTAGENT_MCP_TOKEN"}}}}] if url else []))
    raise SystemExit
url = next(json.loads(a.split("=", 1)[1]) for a in args if a.startswith("mcp_servers.slotagent_eval.url="))
sys.argv = ["fake", url, {str(answer_book(web, golden, tmp_path))!r}, "0"]
""" + PICKS + FAKE_CLI, encoding="utf-8")

    def swapped(run):
        return lambda command, **options: run([sys.executable, str(fake), *command[1:]], **options)

    monkeypatch.setattr(runner_cli, "subprocess", SimpleNamespace(**{**vars(subprocess), "run": swapped(subprocess.run), "Popen": swapped(subprocess.Popen)}))
    mine, empty = linked(web), tmp_path / "empty"
    empty.mkdir()

    class Split(httpx.HTTPTransport):
        """배포의 Caddy 처럼 /agent 는 웹 API 로, 나머지는 관문으로."""
        def handle_request(self, request):
            if not request.url.path.endswith("/cli/agent"):
                return super().handle_request(request)
            got = web.http.post(request.url.path, content=request.read(), headers=dict(request.headers))
            return httpx.Response(got.status_code, content=got.content)

    async def case():
        async with gateway(web) as at:
            def run(once):
                with httpx.Client(transport=Split(), timeout=10) as client:
                    return runner_cli.run_gateway(runner_cli.Gateway(at.gateway.url.rsplit("/runner/", 1)[0], mine.auth["Authorization"].split()[1], client), Path("codex"), empty,
                                                  runner_cli.child_environment(), None, "1.0.0", tmp_path, max_jobs=2, once=once)
            assert await asyncio.to_thread(run, True) == 0       # 알리기만 하고 받을 풀이는 없음
            row = web.conn.execute("SELECT agent_version_id, slot_id FROM sa_agent_versions JOIN sa_slots USING (agent_version_id) WHERE agent_id=%s AND service IS NULL",
                                   (mine.agent,)).fetchone()
            exp = await asyncio.to_thread(lambda: start(web, *row, tasks=lambda tasks: tasks[:2]))
            assert await asyncio.to_thread(run, False) == 2
            return exp

    exp = asyncio.run(case())
    assert web.conn.execute("SELECT status, run_outcome FROM sa_trials WHERE experiment_id=%s", (exp.id,)).fetchall() == [("finished", "completed")] * 2
