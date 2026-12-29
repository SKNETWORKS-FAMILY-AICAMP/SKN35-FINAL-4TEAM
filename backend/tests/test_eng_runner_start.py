"""① 러너를 명령 하나로 켜기 (scripts/eng_runner_start.py). 필요한 것만 묻고, 회사마다 맞는 키를 넣고, 끊겨도 이어 감."""
import sys
from pathlib import Path

import httpx
import pytest
from intake_demo_support import create_draft, post, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_http_mcp import KEY, serve
from test_eng_http_mcp_run import SERVER, AskThenAnswer, HttpSpec, listening, servers_file
from test_eng_runner_queue import runner_experiment

from slotagent import runner_execute, runner_profiles
from slotagent.api.eng_app import create_app
from slotagent.common.llm import KEY_NAMES
from slotagent.runner_diagnostics import RunnerDiagnosticError
from slotagent.runner_doctor import Check

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import eng_runner_start as start  # noqa: E402

ARGS = ["--base-url", "http://127.0.0.1:1", "--profile", "p1"]


@pytest.fixture
def pc(monkeypatch):
    """연결된 PC, 키 없음, 점검 통과. run 은 한 번 돌고 Ctrl+C."""
    seen = {"asked": [], "linked": [], "runs": []}
    for name in KEY_NAMES.values():
        monkeypatch.setenv(name, "")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(start.getpass, "getpass", lambda text: seen["asked"].append(text) or "secret-value")
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("묻지 않아야 합니다"))
    monkeypatch.setattr(start, "load_profile", lambda *_: None)
    monkeypatch.setattr(start, "connect", lambda *args: seen["linked"].append(args))
    monkeypatch.setattr(start, "diagnose", lambda *_, **__: [Check("PASS", "RUNNER_AUTH", "")])
    monkeypatch.setattr(start.time, "sleep", lambda _: None)

    def stop(argv):
        seen["runs"].append(argv)
        raise SystemExit(130)
    monkeypatch.setattr(start, "run", stop)
    return seen


@pytest.mark.parametrize("provider", sorted(KEY_NAMES))
def test_every_company_gets_its_own_key(pc, provider, capsys):
    import os

    assert start.main([*ARGS, "--provider", provider]) == 0
    assert [name for name in KEY_NAMES.values() if os.environ[name]] == [KEY_NAMES[provider]]
    assert len(pc["asked"]) == 1 and start.COMPANY[provider] in pc["asked"][0]
    assert pc["runs"] == [ARGS] and "secret-value" not in capsys.readouterr().out


def test_asks_which_company_when_unknown_and_nothing_when_ready(pc, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: str(list(KEY_NAMES).index("deepseek") + 1))
    start.main(ARGS)
    assert "DeepSeek" in pc["asked"][0]
    start.main([*ARGS, "--provider", "deepseek"])   # 키도 연결도 있음
    assert len(pc["asked"]) == 1 and pc["linked"] == []


def test_links_the_first_time_and_again_when_revoked(pc, monkeypatch):
    def missing(*_):
        raise RunnerDiagnosticError("PROFILE_NOT_FOUND")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setattr(start, "load_profile", missing)
    start.main([*ARGS, "--provider", "openai"])
    assert pc["linked"] == [("http://127.0.0.1:1", "p1", "secret-value")]
    checks = iter([[Check("FAIL", "RUNNER_AUTH", "[RUNNER_UNAUTHORIZED] x")], [Check("PASS", "RUNNER_AUTH", "")]])
    monkeypatch.setattr(start, "load_profile", lambda *_: None)
    monkeypatch.setattr(start, "diagnose", lambda *_, **__: next(checks))
    start.main([*ARGS, "--provider", "openai"])
    assert len(pc["linked"]) == 2 and len(pc["runs"]) == 2


def test_stops_before_solving_when_a_check_fails(pc, monkeypatch):
    monkeypatch.setattr(start, "diagnose", lambda *_, **__: [Check("FAIL", "MCP_ENV", "Missing: GITHUB_TOKEN")])
    with pytest.raises(SystemExit, match="GITHUB_TOKEN"):
        start.main([*ARGS, "--provider", "openai"])
    assert pc["runs"] == []


def test_waits_through_an_outage_but_not_through_other_errors(pc, monkeypatch, capsys):
    def idle():
        print("No work available")
        print("Run complete: recovered 0, submitted 0.")

    def fail(text):
        print(text, file=sys.stderr)
        raise SystemExit(1)
    steps = iter([idle, lambda: fail("[SERVER_UNREACHABLE] x"), lambda: print("Submitted trial 7 (receipt 1)."), lambda: fail("[RUNNER_UNKNOWN] y")])
    monkeypatch.setattr(start, "run", lambda _: next(steps)())
    with pytest.raises(SystemExit) as stopped:
        start.main([*ARGS, "--provider", "openai"])
    shown = capsys.readouterr()
    assert stopped.value.code == 1 and "[RUNNER_UNKNOWN] y" in shown.err and "SERVER_UNREACHABLE" not in shown.err
    assert "1번째 풀이를 보냈습니다." in shown.out and "다시 연결" in shown.out and "No work" not in shown.out


def test_one_command_from_link_code_to_submitted_work(demo_db, monkeypatch, tmp_path, capsys):
    """실제 서버(API·DB)에 처음 연결해 비교 하나를 다 풀 때까지. 모델만 가짜."""
    import psycopg

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    for name, value in {"OPENAI_API_KEY": "", "CUSTOMER_KEY": KEY}.items():
        monkeypatch.setenv(name, value)
    for name in ("SLOTAGENT_PUBLIC_URL", "SLOTAGENT_RUNNER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(runner_profiles, "profile_root", lambda: tmp_path / "profiles")
    monkeypatch.setattr("slotagent.runner_run.profile_root", lambda: tmp_path / "profiles")
    monkeypatch.setattr(runner_execute, "ProviderModel", AskThenAnswer)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    with connect() as conn:
        pack = prepare_database(conn, monkeypatch)
    with listening(create_app(connect)) as base, serve(**SERVER) as (url, _seen, calls), \
            httpx.Client(base_url=base, trust_env=False, timeout=20) as client:
        source = create_draft(HttpSpec(client), pack)
        with connect() as conn:
            agent, exp = runner_experiment(conn, source)
        code = client.post(f"/api/agents/{agent}/runner/link-code").json()["connection_code"]
        answers = {"연결 코드": code, "OpenAI 모델 키": "synthetic-test-not-real"}
        monkeypatch.setattr(start.getpass, "getpass", lambda text: next(v for k, v in answers.items() if k in text))
        naps = []

        def nap(_):   # 첫 쉼: 아직 일이 없음 → 비교 시작. 둘째 쉼: 다 풀었음 → Ctrl+C
            naps.append(len(calls))
            if len(naps) == 2:
                raise KeyboardInterrupt
            post(client, f"/api/experiments/{exp}/run", None)
        monkeypatch.setattr(start.time, "sleep", nap)
        assert start.main(["--base-url", base, "--profile", "e2e", "--provider", "openai",
                           "--mcp-config", str(servers_file(tmp_path, url))]) == 0
        total = client.get(f"/api/experiments/{exp}/status").json()["trials_total"]
    out = capsys.readouterr().out
    assert total > 0 and naps == [0, total]
    assert "준비됐습니다" in out and f"{total}번째 풀이를 보냈습니다." in out and "다 풀었습니다" in out
    assert code not in out and "synthetic-test-not-real" not in out and "No work" not in out


@pytest.fixture
def program(pc, monkeypatch, tmp_path):
    """실행 프로그램형: 끌어다 놓은 파일과 회사 번호로 답하고, 만들어진 옵션을 모음."""
    seen = {"argv": [], "answers": iter(())}
    file = tmp_path / "my agent.py"
    file.write_text("print(1)", encoding="utf-8")
    exe = tmp_path / ".venv/Scripts/python.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    async def main(argv):
        seen["argv"].append(argv)
    monkeypatch.setattr("builtins.input", lambda _: next(seen["answers"]))
    monkeypatch.setattr(start.eng_cli_runner, "main", main)
    return {**pc, **seen, "file": file, "python": str(exe), "say": lambda *answers: seen.update(answers=iter(answers)), "seen": seen}


SHORT = ["agent", "--url", "http://127.0.0.1:1", "--code", "-code-1", "--profile", "agent-7"]


def test_short_agent_command_asks_for_the_file_and_keys(program, capsys):
    import eng_runner_app

    file = program["file"]
    program["say"]("nothing.py", f"& '{file}'", "9", str(list(KEY_NAMES).index("anthropic") + 1))
    assert eng_runner_app.main(SHORT) == 0
    argv, = program["argv"]
    assert argv[:6] == ["--url", "http://127.0.0.1:1", "--profile", "agent-7", "--wait", "inf"]
    version = argv[argv.index("--agent-version") + 1]
    assert len(version) == 7 and argv[-6:] == ["--pass-env", "ANTHROPIC_API_KEY", "--", program["python"], str(file), "{mcp_url}"]
    assert program["linked"] == [("http://127.0.0.1:1", "agent-7", "-code-1")]
    out = capsys.readouterr().out
    assert "파일을 찾지 못했습니다" in out and "secret-value" not in out
    file.write_text("print(2)", encoding="utf-8")   # 고친 파일은 다른 버전. 키는 이미 있어 안 물음
    program["say"](str(file), str(list(KEY_NAMES).index("anthropic") + 1))
    eng_runner_app.main(SHORT)
    assert program["argv"][1][program["argv"][1].index("--agent-version") + 1] != version and len(program["asked"]) == 1


def test_codex_and_keyless_agents_and_full_commands(program, monkeypatch):
    import eng_runner_app

    program["say"]("codex")
    eng_runner_app.main(SHORT)
    assert program["argv"][0][-4:] == ["--pass-env", "OPENAI_API_KEY", "--", "codex"]
    program["say"](str(program["file"]), str(len(KEY_NAMES) + 1))
    eng_runner_app.main([*SHORT, "--check"])
    assert "--pass-env" not in program["argv"][1] and "--check" in program["argv"][1]
    program["say"]()   # 다 적은 명령은 아무것도 안 물음
    full = [*SHORT[1:], "--agent-version", "1", "--", "python", "a.py"]
    eng_runner_app.main(["agent", *full])
    assert program["argv"][2] == full


def test_same_command_works_again_after_the_code_is_used(monkeypatch):
    calls = []

    def connect(url, profile, code):
        calls.append(code)
        if code or profile == "new":
            raise SystemExit(start.SAY["LINK_CODE_INVALID"] if code else "저장한 연결이 없습니다")
    monkeypatch.setattr(start, "connect", connect)
    start.link_again("u", "p", "used")
    assert calls == ["used", None]
    with pytest.raises(SystemExit, match="이미 쓴 코드"):
        start.link_again("u", "new", "used")


def test_short_command_stays_for_the_next_experiment(monkeypatch, capsys):
    """다 풀어도 꺼지지 않고 다음 실험의 문항을 이어서 풂."""
    import asyncio
    from types import SimpleNamespace

    cli = start.eng_cli_runner
    trial = {"trial_id": 1, "attempt": 1, "mcp_url": "http://127.0.0.1:9/mcp"}
    starts = iter([204, 200, 200, 204, 204, 200, 204])

    def server(request):
        if request.url.path.endswith("/start"):
            if (code := next(starts, None)) is None:
                raise SystemExit("여기까지")
            return httpx.Response(code, json=trial if code == 200 else None)
        return httpx.Response(200, json={"version_no": 1} if request.url.path.endswith("/cli/agent") else {"submitted": True})

    async def solved(*_):
        return None, {"exit_code": 0}
    client = httpx.AsyncClient
    monkeypatch.setattr(cli.httpx, "AsyncClient", lambda **_: client(transport=httpx.MockTransport(server)))
    monkeypatch.setattr(cli, "connect", lambda *_: SimpleNamespace(token="t", agent_id=1))
    monkeypatch.setattr(cli, "run_command", solved)
    monkeypatch.setattr(cli, "POLL_SEC", 0)
    with pytest.raises(SystemExit, match="여기까지"):
        asyncio.run(cli.main(["--url", "http://127.0.0.1:9", "--agent-version", "1", "--wait", "inf", "--", sys.executable]))
    out = capsys.readouterr().out
    assert out.count("다 풀었습니다") == 2 and "3번째 문항" in out and "이 창을 켜 두세요" in out
