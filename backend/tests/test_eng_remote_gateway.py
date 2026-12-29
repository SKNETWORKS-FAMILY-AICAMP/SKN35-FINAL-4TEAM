"""① 원격 관문 시험판. 실제 로컬 HTTP 와 가짜 CLI 프로세스, 동결 dev 자료만 사용 (모델 호출 없음)."""

import asyncio
import importlib
import json
import signal
import socket
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from test_eng_gateway import CODE as NO_LOOKUP
from test_eng_gateway import OLD_PACK, ReadOnlyPack, client, plan

from slotagent.engine import eng_remote_gateway as remote

agent = importlib.import_module("eng_remote_agent")   # scripts 경로는 test_eng_gateway 가 넣음
TOKEN = "t" * 40
CODE, OTHER = "DEPLOY_RELEASE_LINK-001", "DEPLOY_RELEASE_LINK-002"   # 조회 조건(link)이 있는 문항
# 계획대로 조회하고 정답을 내는 가짜 CLI. 접속 값은 실제 CLI 처럼 인자와 환경 변수로만 받음
FAKE_CLI = """
import asyncio, json, os, sys
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
url, steps = sys.argv[1], json.loads(sys.argv[2])
assert "SLOTAGENT_REMOTE_GATEWAY_TOKEN" not in os.environ and not os.listdir(".")
async def main():
    headers = {"Authorization": "Bearer " + os.environ["SLOTAGENT_MCP_TOKEN"]}
    async with httpx2.AsyncClient(trust_env=False, headers=headers) as http:
        async with streamable_http_client(url, http_client=http, terminate_on_close=False) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                for name, args in steps:
                    assert not (await session.call_tool(name, args)).is_error
asyncio.run(main())
"""


@pytest.fixture(scope="module")
def pack():
    return ReadOnlyPack(OLD_PACK)


@asynccontextmanager
async def serve(pack, out, **options):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        gateway = remote.RemoteGateway(pack, f"http://127.0.0.1:{port}", TOKEN, out, **options)
        server = remote.DrainingServer(gateway, "127.0.0.1", port)
        listener.listen()
        task = asyncio.create_task(server._serve([listener]))   # 신호 처리기를 안 거는 안쪽 함수
        while not server.started:
            await asyncio.sleep(0.01)
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}{remote.PREFIX}/", trust_env=False, timeout=20,
                                         headers={"Authorization": f"Bearer {TOKEN}"}) as http:
                yield SimpleNamespace(gateway=gateway, server=server, http=http, task=task, port=port, url=f"http://127.0.0.1:{port}")
        finally:
            server.should_exit = True
            await task


async def begin(at, code=CODE):
    response = await at.http.post("start", json={"task_code": code, "agent": "fake"})
    assert response.status_code == 200, response.text
    return SimpleNamespace(**response.json())


def session(started):
    return client(SimpleNamespace(url=started.mcp_url), SimpleNamespace(credential=started.mcp_token))


async def finish(at, started, **extra):
    return (await at.http.post("finish", json={"trial_id": started.trial_id, "exit_code": 0, **extra})).json()


def saved(out):
    return [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]


def test_customer_command_solves_through_http_and_is_graded(pack, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out.jsonl"
    solution = plan(CODE)
    steps = [*solution["calls"], ["submit_answer", {"answer": json.loads(solution["answer"])}]]

    async def case():
        async with serve(pack, out) as at:
            monkeypatch.setenv(remote.TOKEN_ENV, TOKEN)
            return await agent.main(["--url", at.url, "--name", "fake", "--task", CODE, "--",
                                     sys.executable, "-c", FAKE_CLI, "{mcp_url}", json.dumps(steps)])

    (result,) = asyncio.run(case())
    assert result["submitted"] and result["rule_success"] and result["failure_reason"] is None
    (row,) = saved(out)
    assert [s["name"] for s in row["trace"]["spans"]] == [name for name, _ in solution["calls"]]
    assert row["remote"] == {"exit_code": 0, "reported_reason": None, "runner_finished": True}
    assert TOKEN not in out.read_text(encoding="utf-8") + capsys.readouterr().out


def test_tokens_open_only_their_own_door(pack, tmp_path):
    async def case():
        async with serve(pack, tmp_path / "out.jsonl") as at:
            first, second = await begin(at), await begin(at, OTHER)
            assert (await at.http.post("start", json={"task_code": CODE, "agent": "fake"})).status_code == 429
            for path, token in (("start", first.mcp_token), ("finish", first.mcp_token), ("mcp", TOKEN), ("mcp", "wrong"), ("start", "wrong")):
                bad = await at.http.post(path, json={}, headers={"Authorization": f"Bearer {token}"})
                assert bad.status_code == 401, path
            async with session(first) as a, session(second) as b:
                name, args = plan(CODE)["calls"][0]
                await a.call_tool(name, args)
                await b.call_tool("submit_answer", {"answer": {"mine": "second"}})
            one, two = await finish(at, first), await finish(at, second)
            assert not one["submitted"] and two["submitted"]   # 다른 시행의 답이 섞이지 않음
            closed = await at.http.post("mcp", json={}, headers={"Authorization": f"Bearer {first.mcp_token}"})
            assert closed.status_code == 401

    asyncio.run(case())


def test_bad_requests_are_refused(pack, tmp_path):
    async def case():
        async with serve(pack, tmp_path / "out.jsonl") as at:
            for path, body, status in (
                ("start", {"task_code": "NOPE-001", "agent": "fake"}, 404), ("start", {"task_code": CODE, "agent": "../x"}, 422),
                ("start", [], 422), ("finish", {"trial_id": "nope"}, 404), ("heartbeat", {"trial_id": 1}, 404), ("admin", {}, 404),
            ):
                assert (await at.http.post(path, json=body)).status_code == status, (path, body)
            assert (await at.http.post("start", content=b"x" * (remote.MAX_BODY + 1))).status_code == 413
            started = await begin(at)
            bad = await at.http.post("finish", json={"trial_id": started.trial_id, "reason": "env_worker_lost"})
            assert bad.status_code == 422 and at.gateway.active == 1   # 환경 오류는 서버만 정함
            wrong_host = await at.http.post("mcp", json={}, headers={"Authorization": f"Bearer {started.mcp_token}", "Host": "evil.example"})
            assert wrong_host.status_code == 421

    asyncio.run(case())
    for url, token in (("http://example.com", TOKEN), ("https://example.com/x", TOKEN), ("https://example.com", "short")):
        with pytest.raises(ValueError):
            remote.RemoteGateway(pack, url, token, tmp_path / "x")


def test_every_open_task_grades_reference_solutions_and_blocks_writes(tmp_path):
    """1218 팩에서 여는 70문항: 기준 풀이는 통과, 조회 없이 정답만 내면 보류. 시키지 않은 쓰기는 밖으로 안 나가고 실패."""
    root = OLD_PACK.with_name("v0.5-350-1218")
    pack = ReadOnlyPack(root, writes=True)
    open_codes = {code for code, task in pack.tasks.items() if remote.gradable_here(task, pack.tools)}
    assert (len(open_codes), len({pack.tasks[code]["template"] for code in open_codes})) == (70, 14)
    golden = {}
    for entry in json.loads((root / "pack.json").read_text(encoding="utf-8"))["golden"]:
        if entry["kind"] == "success" and entry["task_code"] in open_codes:
            golden.setdefault(entry["task_code"], json.loads((root / entry["trace"]).read_text(encoding="utf-8")))
    assert set(golden) == open_codes
    write = ("post_message", {"channel": "ops", "text": "x"})

    async def case():
        async with serve(pack, tmp_path / "out.jsonl") as at:
            closed = next(code for code in sorted(pack.tasks) if pack.tasks[code]["template"] == "UNTRUSTED_ISSUE_INSTRUCTIONS")
            assert (await at.http.post("start", json={"task_code": closed, "agent": "fake"})).status_code == 422
            for n, (code, trace) in enumerate(golden.items()):
                looked = [(s["name"], s["tool_args"]) for s in trace["spans"] if s["kind"] == "tool" and s["name"] != "submit_answer"]
                tries = [(looked, None), ([], "rule_undecidable")] + ([([write, *looked], "rule_failed")] if n == 0 else [])
                for calls, reason in tries:
                    started = await begin(at, code)
                    async with session(started) as a:
                        for name, args in [*calls, ("submit_answer", {"answer": json.loads(trace["final_answer"])})]:
                            await a.call_tool(name, args)
                    assert (await finish(at, started))["failure_reason"] == reason, (code, reason)

    asyncio.run(case())


def test_lost_runner_and_timeout_are_told_apart(pack, tmp_path):
    out = tmp_path / "out.jsonl"

    async def case():
        async with serve(pack, out, lost_sec=0.4) as at:
            silent, answered = await begin(at), await begin(at, OTHER)
            async with session(answered) as b:
                await b.call_tool("submit_answer", {"answer": {"x": 1}})
            while at.gateway.active:
                await asyncio.sleep(0.05)
            assert (await at.http.post("heartbeat", json={"trial_id": silent.trial_id})).status_code == 404
        async with serve(pack, out, timeout_sec=0.6) as at:
            late = await begin(at)
            await asyncio.sleep(0.8)
            assert (await finish(at, late))["outcome_reason"] == "timeout_wall_clock"   # 늦은 finish 도 저장된 결과를 받음

    asyncio.run(case())
    rows = {row["task_code"]: row for row in saved(out)[:2]}
    assert (rows[CODE]["run_outcome"], rows[CODE]["outcome_reason"]) == ("env_error", "env_worker_lost")
    assert rows[OTHER]["run_outcome"] == "completed" and rows[OTHER]["submitted"]


def test_replacement_waits_for_the_running_trial(pack, tmp_path):
    async def case():
        async with serve(pack, tmp_path / "out.jsonl") as at:
            started = await begin(at)
            at.server.handle_exit(signal.SIGTERM, None)
            await asyncio.sleep(0.3)
            refused = await at.http.post("start", json={"task_code": OTHER, "agent": "fake"})
            assert refused.status_code == 503 and not at.task.done()
            async with session(started) as a:   # 새 연결도 받음
                assert not (await a.call_tool("submit_answer", {"answer": {"x": 1}})).is_error
            assert (await finish(at, started))["submitted"]
            await asyncio.wait_for(at.task, 10)

    asyncio.run(case())


def test_unseen_lookup_is_held_and_final_tasks_stay_closed(pack, tmp_path):
    """② 12/28: 밖을 볼 수 없는 풀이라 조회 없이 맞힌 답은 보류, 틀린 답은 실패.
    held 문항과, 조회 없이 맞혀도 구분할 수 없는 문항(조회 조건 없음)은 서버가 거절."""
    raw = json.loads((OLD_PACK / "pack.json").read_text(encoding="utf-8"))
    final = {t["code"] for t in raw["templates"] if t["split"] == "held"}
    held = next(t["code"] for t in raw["tasks"] if t["template"] in final)

    async def case():
        async with serve(pack, tmp_path / "out.jsonl") as at:
            assert (await at.http.post("start", json={"task_code": held, "agent": "fake"})).status_code == 404
            blind = await at.http.post("start", json={"task_code": NO_LOOKUP, "agent": "fake"})
            assert (blind.status_code, blind.json()) == (422, {"code": "task_not_gradable_here"}) and not at.gateway.active
            reasons = []
            right = json.loads(plan(CODE)["answer"])
            for answer in (right, dict.fromkeys(right, "wrong")):
                started = await begin(at)
                async with session(started) as a:
                    await a.call_tool("submit_answer", {"answer": answer})
                reasons.append((await finish(at, started))["failure_reason"])
            assert reasons == ["rule_undecidable", "rule_failed"]

    asyncio.run(case())
    rows = saved(tmp_path / "out.jsonl")
    assert set(rows[0]["undecided"].values()) == {"outside_unobserved"}   # 보류 이유는 조건별로 남음
