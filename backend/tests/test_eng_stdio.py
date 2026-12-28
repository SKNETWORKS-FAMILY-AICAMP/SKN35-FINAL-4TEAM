"""① 실제 자식 프로세스로 stdio 경계와 제품 DB 저장을 검증합니다."""

import copy
import ctypes
import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

import psycopg
import pytest
from conftest import load
from psycopg import sql
from test_eng_queue import clean_queue as clean_queue
from test_eng_worker import dependencies, no_env_rerun
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import queue
from slotagent.common.db_names import col, table
from slotagent.common.snapshot import merge_snapshot
from slotagent.engine import advance
from slotagent.engine import eng_stdio as stdio
from slotagent.engine.eng_stdio import StdioTools
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError, ToolExecutionError
from slotagent.workers.eng_main import run_once


@pytest.fixture
def definitions():
    data = load("slot_and_candidates.json")
    snapshot = merge_snapshot(load("agent_version.json"), data["slot"], data["candidates"][0])
    return [t for t in snapshot["tools"] if t["access"] == "read" and t["origin"] == "mcp:github"]


def session(definitions, mode="ok", *, inventory=None, server_options=None, **kwargs):
    tools = (
        inventory
        if inventory is not None
        else [{"name": t["name"], "inputSchema": t["parameters"]} for t in definitions]
    )
    config = json.dumps({"tools": tools, "mode": mode, **(server_options or {})})
    return StdioTools(
        [sys.executable, "-u", str(Path(__file__).with_name("eng_stdio_server.py")), config],
        definitions,
        **kwargs,
    )


ARGS = {"owner": "acme", "repo": "ops-service", "state": "open"}


def assert_closed(client):
    assert client.state == "closed"
    assert client.process is None or client.process.poll() is not None
    assert client._io is None or not client._io.is_alive()


def test_failure_detail_is_logged(definitions, caplog):
    """사유는 모두 env_mcp_server_down 이지만 로그로 원인을 구분하고, 서버가 낸 글은 남기지 않습니다."""
    crash = "import sys; sys.stderr.write('eng-secret'); sys.exit(7)"
    cases = [
        (StdioTools(["eng-executable-does-not-exist"], definitions), "시작하지 못함"),
        (StdioTools([sys.executable, "-c", crash], definitions, startup_timeout_sec=20), "종료 코드 7"),
        (session(definitions, "init_timeout", timeout_sec=0.4), "제한 시간 안에 initialize"),
        (session(definitions, inventory=[{"name": "x", "inputSchema": {}}], startup_timeout_sec=20), "서버에 없거나"),
    ]
    for client, expected in cases:
        caplog.clear()
        with pytest.raises(ToolEnvironmentError, match="^env_mcp_server_down$"):
            client.start()
        assert expected in caplog.text and "eng-secret" not in caplog.text
        assert_closed(client)


def test_local_startup_default():
    def limits(**kwargs):
        config = stdio.LocalStdioConfig({"github": ["server"]}, **kwargs)
        return config.timeout_sec, config.startup_timeout_sec

    assert limits() == (5, 60)
    assert limits(timeout_sec=3) == (3, 3)
    assert limits(timeout_sec=3, startup_timeout_sec=7) == (3, 7)


def test_start_failure(definitions):
    client = StdioTools(["eng-executable-does-not-exist"], definitions)
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)


def test_initialize_timeout(definitions):
    client = session(definitions, "init_timeout", timeout_sec=0.4)
    before = time.monotonic()
    with pytest.raises(ToolEnvironmentError, match="env_mcp_server_down"):
        client.start()
    assert time.monotonic() - before < 4
    assert_closed(client)


@pytest.mark.parametrize("kind", ["empty", "missing", "duplicate", "schema"])
def test_tool_inventory_rejected(definitions, kind):
    tools = [{"name": t["name"], "inputSchema": t["parameters"]} for t in definitions]
    if kind == "empty":
        tools = []
    elif kind == "missing":
        tools.pop()
    elif kind == "duplicate":
        tools.append(tools[0])
    else:
        tools[0] = {**tools[0], "inputSchema": {"type": "object"}}
    client = session(definitions, inventory=tools)
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)


@pytest.mark.parametrize("mode", ["bad_json", "empty", "wrong_id", "bad_content", "exit"])
def test_bad_response_closes_session(definitions, mode):
    client = session(definitions, mode)
    with client:
        with pytest.raises(ToolEnvironmentError):
            client("list_issues", ARGS, 2)
        assert_closed(client)
        with pytest.raises(ValueError):
            client("list_issues", ARGS, 2)


@pytest.mark.parametrize("version,ok", [("2025-06-18", True), ("2025-03-26", True), ("2024-11-05", True), ("2099-01-01", False), ([], False)])
def test_older_protocol_versions(definitions, version, ok):
    client = session(definitions, server_options={"protocol": version}, startup_timeout_sec=20)
    if ok:
        with client:
            assert client("list_issues", ARGS, 5).startswith("[")
    else:
        with pytest.raises(ToolEnvironmentError):
            client.start()
    assert_closed(client)


def test_paged_tool_list(definitions, monkeypatch):
    extra = {"name": "unused", "inputSchema": {"type": "object"}}
    tools = [extra] + [{"name": t["name"], "inputSchema": t["parameters"]} for t in definitions]
    with session(definitions, inventory=tools, server_options={"paged": True}, startup_timeout_sec=20) as client:
        assert client("list_issues", ARGS, 5).startswith("[")
    monkeypatch.setattr(stdio, "MAX_TOOL_PAGES", 3)
    for paged in ("endless", "int", "repeat"):
        client = session(definitions, server_options={"paged": paged}, startup_timeout_sec=20)
        with pytest.raises(ToolEnvironmentError):
            client.start()
        assert_closed(client)


def test_non_text_content_is_marked(definitions):
    """이미지 때문에 풀이를 버리지 않고, 모델이 못 본 내용이 있다는 것을 기록에 남깁니다."""
    with session(definitions, "mixed") as client:
        assert client("list_issues", ARGS, 5).split("\n") == [
            "본문", "[텍스트가 아닌 응답(image)은 모델에 전달되지 않았습니다]", "첨부"]


def test_image_only_is_tool_error(definitions):
    """모델이 본 내용이 없는 응답은 정상 호출로 세지 않습니다. 세션은 이어 갑니다."""
    with session(definitions, "image_only") as client:
        with pytest.raises(ToolExecutionError, match="image"):
            client("list_issues", ARGS, 5)
        assert client.state == "ready"


@pytest.mark.parametrize("mode", ["unknown_block", "resource_no_uri"])
def test_malformed_block_closes_session(definitions, mode):
    client = session(definitions, mode)
    with client:
        with pytest.raises(ToolEnvironmentError):
            client("list_issues", ARGS, 5)
    assert_closed(client)


def test_server_ping_answered(definitions):
    """서버가 보낸 ping 에 빈 결과로 답하고 원래 응답을 받습니다 (12/17 공개 서버 시험)."""
    with session(definitions, "server_ping") as client:
        assert json.loads(client("list_issues", ARGS, 5)) == {"id": "s-1", "jsonrpc": "2.0", "result": {}}
        assert client.state == "ready"


def test_server_request_refused_and_call_continues(definitions):
    """sampling 을 밝히지 않았으니 -32601 로 거절하고, 원래 도구 응답은 그대로 받습니다."""
    with session(definitions, "server_sampling") as client:
        reply = json.loads(client("list_issues", ARGS, 5))
        assert reply["error"]["code"] == -32601 and reply["id"] == "s-1"
        assert client.state == "ready"


def test_rpc_error_keeps_only_method_and_code(definitions, caplog):
    """오류 코드로 책임을 가릴 수 없어 환경 오류. 서버 메시지(경로·줄바꿈)는 예외·로그에 남기지 않습니다."""
    client = session(definitions, "rpc_error")
    with client:
        with pytest.raises(ToolEnvironmentError) as caught:
            client("list_issues", ARGS, 5)
    assert caught.value.detail == "서버가 tools/call 요청에 오류로 답함 (코드 -32603)"
    assert_closed(client)
    assert "internal" not in caplog.text and "Authentication" not in caplog.text


@pytest.mark.parametrize("mode", ["bad_error", "error_and_result"])
def test_malformed_error_closes_session(definitions, mode, caplog):
    client = session(definitions, mode)
    with client:
        with pytest.raises(ToolEnvironmentError) as caught:
            client("list_issues", ARGS, 5)
    assert caught.value.detail == "서버 메시지가 MCP 형식과 맞지 않음"
    assert_closed(client)
    assert "internal" not in caplog.text


def test_error_on_tools_list_fails_start(definitions):
    client = session(definitions, "rpc_error_list", startup_timeout_sec=20)
    with pytest.raises(ToolEnvironmentError) as caught:
        client.start()
    assert caught.value.detail == "서버가 tools/list 요청에 오류로 답함 (코드 -32601)"
    assert_closed(client)


def test_many_notifications_do_not_close_session(definitions):
    """호출 중·쉬는 동안 쌓인 알림이 많아도 끊지 않습니다 (12/17 재현: 예전에는 128개에서 끊김)."""
    with session(definitions, "noisy") as client:
        for _ in range(3):
            assert client("list_issues", ARGS, 10).startswith("[")


def test_endless_notifications_stop_at_deadline(definitions):
    client = session(definitions, "flood")
    with client:
        started = time.monotonic()
        with pytest.raises(ToolEnvironmentError) as caught:
            client("list_issues", ARGS, 1)
        assert time.monotonic() - started < 5
    assert "제한 시간" in caught.value.detail
    assert_closed(client)


CHECK = {"tool": "list_issues", "arguments": ARGS, "expect": '"number":145'}


def test_start_check_passes(definitions):
    with session(definitions, check=CHECK) as client:
        assert client("list_issues", ARGS, 5).startswith("[")


@pytest.mark.parametrize("mode,change,detail", [
    ("ok", {"expect": "성공 글"}, "기대한 응답을 주지 않음"),  # 실패를 일반 글로 주는 서버
    ("tool_error", {"expect": "failed"}, "기대한 응답을 주지 않음"),  # isError 는 글이 맞아도 실패
    ("rpc_error", {}, "코드 -32603"),
    ("ok", {"tool": "없는_도구"}, "서버에 없음"),
])
def test_start_check_fails_before_ready(definitions, caplog, mode, change, detail):
    """키 오류를 모델 호출 전에 잡습니다. 서버가 낸 글은 로그에 남기지 않습니다."""
    client = session(definitions, mode, check={**CHECK, **change})
    with pytest.raises(ToolEnvironmentError) as caught:
        client.start()
    assert detail in caught.value.detail
    assert_closed(client)
    assert "Authentication" not in caplog.text and '"number"' not in caplog.text


def test_start_check_refuses_declared_write_tool(definitions):
    tools = [{"name": t["name"], "inputSchema": t["parameters"], "annotations": {"readOnlyHint": False}} for t in definitions]
    client = session(definitions, inventory=tools, check=CHECK)
    with pytest.raises(ToolEnvironmentError) as caught:
        client.start()
    assert "조회 전용이 아니라고" in caught.value.detail
    assert_closed(client)


@pytest.mark.parametrize("check", [None, {}, {"tool": "a", "arguments": {}}, {"tool": "a", "arguments": [], "expect": "x"},
                                   {"tool": "a", "arguments": {}, "expect": " "}])
def test_bad_check_setting_is_rejected(check):
    with pytest.raises(ValueError, match="check"):
        stdio.LocalStdioConfig({"github": {"command": ["server"], "check": check}})


def test_env_masking_forms(definitions, monkeypatch):
    monkeypatch.setenv("ENG_TEST_KEY", 'sec"ret\nline')
    with session(definitions, "echo_env_json", env=["ENG_TEST_KEY"]) as client:
        assert client("list_issues", ARGS, 5) == '{"k": "[ENG_TEST_KEY 가림]"}'
    monkeypatch.setenv("ENG_TEST_KEY", "short")
    client = session(definitions, env=["ENG_TEST_KEY"])
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)
    # 한 값이 다른 값을 품어도 긴 값부터 가립니다.
    client = session(definitions, env=["A_KEY", "B_KEY"])
    client.environment.update(A_KEY="abcdefgh", B_KEY="abcdefgh-longer")
    assert client._mask("x abcdefgh-longer y abcdefgh") == "x [B_KEY 가림] y [A_KEY 가림]"


def test_named_env_is_passed_and_masked(definitions, monkeypatch, caplog):
    monkeypatch.setenv("ENG_TEST_KEY", "eng-secret-value")
    with session(definitions, "echo_env") as client:
        assert client("list_issues", ARGS, 5) == "key="  # 이름을 적지 않으면 안 넘김
    with session(definitions, "echo_env", env=["ENG_TEST_KEY"]) as client:
        assert client("list_issues", ARGS, 5) == "key=[ENG_TEST_KEY 가림]"
    monkeypatch.delenv("ENG_TEST_KEY")
    client = session(definitions, env=["ENG_TEST_KEY"])
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert "ENG_TEST_KEY" in caplog.text and "eng-secret-value" not in caplog.text
    assert_closed(client)
    config = stdio.LocalStdioConfig({"github": {"command": ["s"], "env": ["ENG_TEST_KEY"]}})
    assert config.env == {"github": ("ENG_TEST_KEY",)}
    for bad in ("ENG_TEST_KEY", ["A=b"], [1]):
        with pytest.raises(ValueError):
            stdio.LocalStdioConfig({"github": {"command": ["s"], "env": bad}})


@pytest.mark.parametrize("command", [None, [], [""], "python"])
def test_invalid_command(command, definitions):
    with pytest.raises(ValueError):
        StdioTools(command, definitions)


@pytest.mark.parametrize(
    "name,args,timeout",
    [
        ("unknown", {}, 1),
        ("list_issues", None, 1),
        ("list_issues", {}, 1),
        ("list_issues", ARGS, 0),
        ("list_issues", ARGS, float("nan")),
    ],
)
def test_invalid_input_not_sent(definitions, name, args, timeout):
    with session(definitions) as client:
        seq = client._sequence
        with pytest.raises(ValueError):
            client(name, args, timeout)
        assert client._sequence == seq
        assert client("list_issues", ARGS, 2).startswith("[")


def test_concurrent_call_rejected(definitions):
    with session(definitions, "call_timeout") as client, ThreadPoolExecutor(1) as pool:
        pending = pool.submit(client, "list_issues", ARGS, 0.4)
        assert client.request_sent.wait(2)
        with pytest.raises(ValueError, match="동시"):
            client("list_issues", ARGS, 1)
        with pytest.raises(ToolEnvironmentError, match="env_mcp_server_down"):
            pending.result(timeout=4)
        assert_closed(client)


def test_cancel_during_call(definitions):
    cancelled = Event()
    with session(definitions, "call_timeout", cancelled=cancelled.is_set) as client, ThreadPoolExecutor(1) as pool:
        pending = pool.submit(client, "list_issues", ARGS, 5)
        assert client.request_sent.wait(2)
        cancelled.set()
        with pytest.raises(RunCancelled):
            pending.result(timeout=4)
        assert_closed(client)


def test_text_content_and_stderr(definitions, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "eng-test-sentinel")
    with session(definitions, "stderr") as client:
        assert "OPENAI_API_KEY" not in client.environment
        assert client.environment["PATH"] == os.environ["PATH"]
        assert json.loads(client("list_issues", ARGS, 2)) == [{"number": 145}, {"number": 148}]
    assert_closed(client)


def test_cancel_during_call_restores_trial(experiment, engine_db, definitions):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = enqueue(conn, trial)
    cancelled = Event()
    with session(definitions, "call_timeout", cancelled=cancelled.is_set) as client, ThreadPoolExecutor(1) as pool:
        deps = dependencies(client)
        deps.cancelled = cancelled.is_set
        pending = pool.submit(run_once, connect_to(engine_db), "stdio", deps=deps)
        assert client.request_sent.wait(3)
        cancelled.set()
        with pytest.raises(RunCancelled):
            pending.result(timeout=5)
    assert_closed(client)
    assert rows(conn, "trials", ["status", "attempt"], "id", trial) == [("pending", 2)]
    assert rows(conn, "jobs", ["status"], "id", job) == [("queued",)]
    assert rows(conn, "spans", ["seq"], "trial_id", trial) == []
    assert len(rows(conn, "cost_ledger", ["id"], "ref_id", trial)) == 1


def test_lease_loss_during_call_is_fenced(experiment, engine_db, definitions):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = enqueue(conn, trial)
    with session(definitions, "call_timeout", timeout_sec=1) as client, ThreadPoolExecutor(1) as pool:
        pending = pool.submit(run_once, connect_to(engine_db), "stdio", deps=dependencies(client))
        assert client.request_sent.wait(3)
        conn.execute(
            sql.SQL("UPDATE {} SET {}=clock_timestamp()-interval '1 second' WHERE {}=%s").format(
                sql.Identifier(table("jobs")),
                sql.Identifier(col("jobs", "lease_until")),
                sql.Identifier(col("jobs", "id")),
            ),
            (job,),
        )
        assert queue.reclaim(conn) == 1
        with pytest.raises(queue.LeaseLost):
            pending.result(timeout=5)
    assert_closed(client)
    assert rows(conn, "trials", ["status", "attempt"], "id", trial) == [("pending", 2)]
    assert rows(conn, "jobs", ["status"], "id", job) == [("queued",)]
    assert rows(conn, "spans", ["seq"], "trial_id", trial) == []
    assert len(rows(conn, "cost_ledger", ["id"], "ref_id", trial)) == 1


def rows(conn, entity, fields, key, value):
    query = sql.SQL("SELECT {} FROM {} WHERE {}=%s").format(
        sql.SQL(",").join(sql.Identifier(col(entity, field)) for field in fields),
        sql.Identifier(table(entity)),
        sql.Identifier(col(entity, key)),
    )
    return conn.execute(query, (value,)).fetchall()


def enqueue(conn, trial):
    return advance.enqueue(conn, {"schema_version": 1, "kind": "run_trial", "trial_id": trial})


def connect_to(uri):
    return lambda: psycopg.connect(uri, autocommit=True)


def test_trial_round_trip(experiment, engine_db, definitions):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = enqueue(conn, trial)
    with session(definitions) as client:
        deps = dependencies(client)
        assert run_once(connect_to(engine_db), "stdio", deps=deps)
        seq = client._sequence
        from slotagent.engine.worker import run_trial

        assert run_trial(conn, trial, deps=deps) is None
        assert client._sequence == seq
        assert len(deps.model.requests) == 2
        assert json.loads(deps.model.requests[1]["messages"][-1]["content"]) == [{"number": 145}, {"number": 148}]
    assert_closed(client)
    assert rows(conn, "trials", ["status", "attempt"], "id", trial) == [("finished", 1)]
    assert rows(conn, "jobs", ["status"], "id", job) == [("done",)]
    assert len(rows(conn, "spans", ["seq"], "trial_id", trial)) == 3
    assert len(rows(conn, "cost_ledger", ["id"], "ref_id", trial)) == 2


@pytest.mark.parametrize("mode,reason", [("exit", "env_mcp_server_down"), ("call_timeout", "env_mcp_server_down")])
def test_call_failure_is_saved(experiment, engine_db, definitions, mode, reason):
    conn, ids = experiment
    no_env_rerun(conn, ids)
    trial = ids["trials"][0]
    job = enqueue(conn, trial)
    with session(definitions, mode, timeout_sec=0.5, startup_timeout_sec=5) as client:
        deps = dependencies(client)
        assert run_once(connect_to(engine_db), "stdio", deps=deps)
        assert len(deps.model.requests) == 1
    assert_closed(client)
    assert rows(conn, "trials", ["status", "outcome_reason"], "id", trial) == [("error", reason)]
    assert rows(conn, "jobs", ["status"], "id", job) == [("done",)]
    assert len(rows(conn, "spans", ["seq"], "trial_id", trial)) == 2
    assert len(rows(conn, "cost_ledger", ["id"], "ref_id", trial)) == 1


def test_start_failure_retry_limit(experiment, engine_db, definitions):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = enqueue(conn, trial)
    for attempt in range(1, 4):
        # 준비 단계 실패는 후보 결과로 채점하지 않고 작업 재시도 경로로 올립니다.
        with closing(StdioTools(["eng-executable-does-not-exist"], definitions)) as client:
            deps = dependencies()

            class PreparedModel:
                is_fake = True

                def chat(self, **kwargs):
                    client.start()
                    raise AssertionError("시작 실패 후 모델 호출 금지")

            deps.model = PreparedModel()
            with pytest.raises(ToolEnvironmentError):
                run_once(connect_to(engine_db), "stdio", deps=deps)
        # 세 번째 실패에서 환경 오류로 닫음 (12/18). 그 전에는 다시 돌도록 pending
        assert rows(conn, "trials", ["status", "attempt"], "id", trial) == [("pending" if attempt < 3 else "error", attempt + 1)]
    assert rows(conn, "jobs", ["status", "attempts"], "id", job) == [("failed", 3)]
    assert queue.lease(conn, "stdio") is None
    assert rows(conn, "cost_ledger", ["id"], "ref_id", trial) == []


def test_handoff_failure_keeps_cost(experiment, engine_db, definitions, monkeypatch):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = enqueue(conn, trial)

    def fail(*args):
        raise RuntimeError("인계 실패")

    monkeypatch.setattr(advance, "on_trial_finished", fail)
    with session(definitions) as client:
        with pytest.raises(RuntimeError, match="인계 실패"):
            run_once(connect_to(engine_db), "stdio", deps=dependencies(client))
    assert_closed(client)
    assert rows(conn, "trials", ["status", "attempt"], "id", trial) == [("pending", 2)]
    assert rows(conn, "jobs", ["status"], "id", job) == [("queued",)]
    assert rows(conn, "spans", ["seq"], "trial_id", trial) == []
    assert len(rows(conn, "cost_ledger", ["id"], "ref_id", trial)) == 2


def pid_alive(pid):
    """외부 패키지 없이 프로세스 종료를 확인합니다. 권한 오류는 생존으로 취급합니다."""
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel.WaitForSingleObject.restype = ctypes.c_ulong
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.restype = ctypes.c_int
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            return ctypes.get_last_error() != 87
        try:
            return kernel.WaitForSingleObject(handle, 0) != 0
        finally:
            assert kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # Linux의 좀비는 더 이상 파이프나 실행 상태를 유지하지 않습니다.
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists() and stat.read_text().rsplit(")", 1)[1].strip().startswith("Z"):
        return False
    return True


def wait_dead(pid, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return
        time.sleep(0.02)
    raise AssertionError(f"프로세스가 종료되지 않았습니다: {pid}")


def emergency_kill(pid):
    """검증 실패 시에도 테스트 서버를 남기지 않습니다."""
    if pid_alive(pid):
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)


def tree_session(definitions, tmp_path, mode="ok", **kwargs):
    pid_file = tmp_path / "server.pid"
    return session(
        definitions, mode, server_options={"grandchild": True, "pid_file": str(pid_file), **kwargs}
    ), pid_file


def test_process_tree_close(definitions, tmp_path):
    client, pid_file = tree_session(definitions, tmp_path)
    with client:
        pid = int(pid_file.read_text())
        try:
            assert json.loads(client("list_issues", ARGS, 2))[0]["number"] == 145
            client.close()
            wait_dead(pid)
            assert_closed(client)
        finally:
            emergency_kill(pid)


def test_exited_launcher_tree_close(definitions, tmp_path):
    client, pid_file = tree_session(definitions, tmp_path, launcher_exit=True)
    with client:
        pid = int(pid_file.read_text())
        try:
            client.process.wait(timeout=3)
            assert pid_alive(pid)
            client.close()
            wait_dead(pid)
            assert_closed(client)
        finally:
            emergency_kill(pid)


@pytest.mark.parametrize("kind", ["timeout", "cancel"])
def test_process_tree_abort(definitions, tmp_path, kind):
    cancelled = Event()
    client, pid_file = tree_session(definitions, tmp_path, "call_timeout")
    client.cancelled = cancelled.is_set
    with client, ThreadPoolExecutor(1) as pool:
        pid = int(pid_file.read_text())
        try:
            pending = pool.submit(client, "list_issues", ARGS, 0.5 if kind == "timeout" else 5)
            assert client.request_sent.wait(2)
            if kind == "cancel":
                cancelled.set()
            with pytest.raises(ToolEnvironmentError if kind == "timeout" else RunCancelled):
                pending.result(timeout=5)
            wait_dead(pid)
            assert_closed(client)
        finally:
            emergency_kill(pid)


@pytest.mark.skipif(os.name != "nt", reason="POSIX 프로세스 그룹은 부모 사망 시 자동 종료 기능이 없습니다.")
def test_worker_kill_closes_job_tree(definitions, tmp_path):
    client, pid_file = tree_session(definitions, tmp_path)
    ready_file = tmp_path / "ready"
    worker_code = (
        "import json,sys,time; from pathlib import Path; "
        "from slotagent.engine.eng_stdio import StdioTools; "
        "c=StdioTools(json.loads(sys.argv[1]),json.loads(sys.argv[2])); "
        "c.start(); Path(sys.argv[3]).write_text(str(c.process.pid)); time.sleep(30)"
    )
    worker_env = {**os.environ, "PYTHONPATH": str(Path(stdio.__file__).resolve().parents[2])}
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, json.dumps(client.command), json.dumps(definitions), str(ready_file)],
        env=worker_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        deadline = time.monotonic() + 8
        while not ready_file.exists() and worker.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready_file.exists(), "별도 워커가 시작 검사를 완료하지 못했습니다."
        pid = int(pid_file.read_text())
        launcher = int(ready_file.read_text())
        worker.kill()
        worker.wait(timeout=3)
        wait_dead(pid)
        wait_dead(launcher)
    finally:
        if worker.poll() is None:
            worker.kill()
        worker.communicate(timeout=3)
        if pid_file.exists():
            emergency_kill(int(pid_file.read_text()))
        if ready_file.exists():
            emergency_kill(int(ready_file.read_text()))


@pytest.mark.skipif(os.name != "nt", reason="Windows Job API 실패 경로")
@pytest.mark.parametrize("stage", ["create", "configure", "assign", "resume"])
def test_job_setup_failure(definitions, monkeypatch, stage):
    def fail(*args, **kwargs):
        raise OSError("모의 Job 설정 실패")

    target = stdio._WindowsJob
    monkeypatch.setattr(
        target, {"create": "_create", "configure": "_configure", "assign": "assign", "resume": "resume"}[stage], fail
    )
    client = session(definitions)
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)
    assert client._job is None or client._job.handle is None


def test_close_failure_still_closes_tree(definitions, tmp_path):
    client, pid_file = tree_session(definitions, tmp_path)
    client.start()
    pid = int(pid_file.read_text())

    class StuckIO:
        def join(self, **kwargs):
            raise RuntimeError("모의 IO 정리 실패")

        def is_alive(self):
            return False

    client._io = StuckIO()
    try:
        with pytest.raises(RuntimeError, match="정리"):
            client.close()
        assert client.state == "closed"
        wait_dead(pid)
        assert client.process.poll() is not None
        assert client._job is None or client._job.handle is None
        client.close()
    finally:
        emergency_kill(pid)


def test_tree_termination_failure_still_closes(definitions, monkeypatch):
    client = session(definitions)
    client.start()
    terminate = client._terminate_tree
    checked = []
    verify = client._verify_tree_stopped

    def fail_after_terminate():
        terminate()
        raise OSError("모의 트리 종료 오류")

    def verify_stopped():
        checked.append(True)
        verify()

    monkeypatch.setattr(client, "_terminate_tree", fail_after_terminate)
    monkeypatch.setattr(client, "_verify_tree_stopped", verify_stopped)
    with pytest.raises(RuntimeError, match="정리"):
        client.close()
    assert checked == [True]
    assert client.state == "closed"
    assert client.process.poll() is not None
    assert client._job is None or client._job.handle is None
    client.close()


def test_top_level_schema_keyword_ignored(definitions):
    expected = copy.deepcopy(definitions)
    expected[0]["parameters"]["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    tools = [{"name": t["name"], "inputSchema": copy.deepcopy(t["parameters"])} for t in expected]
    tools[0]["inputSchema"]["$schema"] = "http://json-schema.org/draft-07/schema#"
    original = copy.deepcopy(expected)
    with session(expected, inventory=tools):
        assert expected == original


@pytest.mark.parametrize("kind", ["properties", "nested_schema"])
def test_other_schema_differences_rejected(definitions, kind):
    tools = [{"name": t["name"], "inputSchema": copy.deepcopy(t["parameters"])} for t in definitions]
    if kind == "properties":
        tools[0]["inputSchema"]["properties"]["eng_extra"] = {"type": "string"}
    else:
        tools[0]["inputSchema"]["properties"]["owner"]["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    with pytest.raises(ToolEnvironmentError):
        with session(definitions, inventory=tools):
            raise AssertionError("최상위 $schema 외 차이는 거절해야 합니다.")


@pytest.mark.parametrize("signal_index", [0, 1])
def test_combined_cancel_signals(definitions, signal_index):
    signals = [Event(), Event()]
    with session(definitions, "call_timeout", cancel_signals=tuple(s.is_set for s in signals)) as client:
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(client, "list_issues", ARGS, 5)
            assert client.request_sent.wait(2)
            signals[signal_index].set()
            with pytest.raises(RunCancelled):
                pending.result(timeout=4)
        assert_closed(client)


def test_iserror_then_success_and_trace(definitions):
    from slotagent.common import contracts
    from slotagent.common.llm import FakeModel, Reply, ToolCall
    from slotagent.engine.loop import Dependencies, run_agent

    data = load("slot_and_candidates.json")
    snapshot = merge_snapshot(load("agent_version.json"), data["slot"], data["candidates"][0])
    model = FakeModel([
        Reply(tool_calls=(ToolCall("first", "list_issues", json.dumps(ARGS)),)),
        Reply(tool_calls=(ToolCall("second", "list_issues", json.dumps(ARGS)),)),
        Reply(text="다시 조회했습니다."),
    ])
    with session(definitions, "tool_error_once") as client:
        result = run_agent(snapshot, "이슈 조회", 1, Dependencies(model, client), prereg=load("experiment.json")["prereg"])
        assert client.state == "ready"
        assert result.outcome == "completed"
        assert len(model.requests) == 3
        spans = [s for s in result.trace["spans"] if s["kind"] == "tool"]
        assert spans[0]["error"] == "tool_error"
        assert spans[0]["tool_result"] == "failed"
        assert "error" not in spans[1]
        assert model.requests[1]["messages"][-1]["content"] == "failed"
        assert not any(s.get("error", "").startswith("env_") for s in result.trace["spans"])
        assert "outcome_reason" not in result.trace
        contracts.validate("trace", result.trace)


MANIFEST = {"server_id": "it-ops-github-practice", "version": "0.1.1", "data_version": "d1",
            "snapshot_hashes": {"deployments": "sha256:aa"}}


def test_manifest_match_starts(definitions):
    """P-03 시작 전 검사: 기대한 칸이 모두 같으면 시작하고, 서버의 다른 칸은 상관없습니다."""
    client = session(definitions, server_options={"manifest": {**MANIFEST, "extra": 1}},
                     expect_manifest=MANIFEST)
    with client:
        assert client.state == "ready"
        assert client(definitions[0]["name"], ARGS, 2) is not None


@pytest.mark.parametrize("manifest", [
    {**MANIFEST, "snapshot_hashes": {"deployments": "sha256:bb"}},  # 데이터 바뀜
    {**MANIFEST, "version": "0.1.0"},                                # 서버 버전 다름
    {k: v for k, v in MANIFEST.items() if k != "data_version"},      # 칸 없음
    None,                                                            # 매니페스트 자원 없음
])
def test_manifest_mismatch_not_started(definitions, manifest):
    options = {"manifest": manifest} if manifest is not None else {"manifest": "not json object"}
    client = session(definitions, server_options=options, expect_manifest=MANIFEST)
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)


def test_manifest_null_expectation_needs_field(definitions):
    # 기대값 null 이 "칸 없음"과 같게 통과하면 안 됩니다 (Codex 11/29).
    client = session(definitions, server_options={"manifest": MANIFEST}, expect_manifest={"extra": None})
    with pytest.raises(ToolEnvironmentError):
        client.start()
    assert_closed(client)


@pytest.mark.parametrize("bad", [{}, [], "x"])
def test_manifest_expectation_checked(definitions, bad):
    with pytest.raises(ValueError):
        session(definitions, expect_manifest=bad)


def open_local(definitions, server):
    tools = [{"name": t["name"], "inputSchema": t["parameters"]} for t in definitions]
    argv = [sys.executable, "-u", str(Path(__file__).with_name("eng_stdio_server.py")),
            json.dumps({"tools": tools, "manifest": server})]
    setting = stdio.LocalStdioConfig({"github": {"command": argv, "expect_manifest": MANIFEST}})
    return setting.open({"mcp_servers": [{"name": "github"}], "tools": definitions})


def test_local_config_checks_manifest(definitions):
    # Docker 없이 여는 러너도 버전·데이터 해시가 다르면 시작하지 않습니다 (P-03).
    with open_local(definitions, MANIFEST) as call:
        assert callable(call)
    with pytest.raises(ToolEnvironmentError), open_local(definitions, {**MANIFEST, "version": "0.1.0"}):
        pass


@pytest.mark.parametrize("server", [
    {"command": ["s"]},
    {"command": ["s"], "expect_manifest": {}},
    {"command": ["s"], "expect_manifest": None},
    {"command": [], "expect_manifest": MANIFEST},
    {"command": ["s"], "expect_manifest": MANIFEST, "expect_manifests": {}},
])
def test_local_config_refuses_bad_server(server):
    with pytest.raises(ValueError):
        stdio.LocalStdioConfig({"github": server})


def test_task_code_bound_from_db(experiment, engine_db, definitions):
    # 문항별 서버 인자: 운영 설정의 {task_code} 자리를 워커가 DB 문항 코드로 채웁니다 (② 파일럿 서버 --task-code).
    conn, ids = experiment
    trial = ids["trials"][0]
    enqueue(conn, trial)
    code = conn.execute(
        "SELECT k.code FROM sa_trials t JOIN sa_tasks k USING (task_id) WHERE t.trial_id=%s", (trial,)
    ).fetchone()[0]
    tools = [{"name": t["name"], "inputSchema": t["parameters"]} for t in definitions]
    server = [sys.executable, "-u", str(Path(__file__).with_name("eng_stdio_server.py"))]
    setting = stdio.LocalStdioConfig(
        {"github": [*server, json.dumps({"tools": tools, "mode": "echo_argv"}), "--task-code", stdio.TASK_CODE]}
    )
    deps = dependencies()
    assert run_once(connect_to(engine_db), "task-code", deps=deps, stdio=setting)
    assert json.loads(deps.model.requests[1]["messages"][-1]["content"]) == ["--task-code", code]


@pytest.mark.parametrize("execution", [None, {}, {"task_code": ""}, {"task_code": "-x"}, {"task_code": "a b"}])
def test_task_code_required_when_bound(execution):
    assert stdio.bind_task_code(("s", "--x"), execution) == ("s", "--x")
    with pytest.raises(ValueError):
        stdio.bind_task_code(("s", "--task-code", stdio.TASK_CODE), execution)
