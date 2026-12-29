"""① 러너가 MCP 설정 파일을 찾는 규칙 (scripts/eng_find_mcp.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import eng_find_mcp as find  # noqa: E402

RUN = ["--base-url", "http://x", "--profile", "p1"]
GITHUB = {"command": "npx", "args": ["github"]}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    for name in ("home", "roaming", "local", "work"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setattr(find, "profile_root", lambda: tmp_path / "local/runner")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("묻지 않아야 합니다"))

    def write(where, servers, **more):
        path = tmp_path / where
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"mcpServers": servers, **more}), encoding="utf-8")
        return path
    return write


def found(*names):
    line = find.fill([*RUN, *(part for name in names for part in ("--mcp-server", name))])
    assert line[:4] == RUN and line[4] == "--mcp-config" and len(line) == 6
    return Path(line[5])


def answers(monkeypatch, *texts):
    left = iter(texts)
    monkeypatch.setattr("builtins.input", lambda _: next(left))


def test_one_app_setting_with_the_server_is_used(pc):
    pc("home/.cursor/mcp.json", {"slack": GITHUB})
    claude = pc("roaming/Claude/claude_desktop_config.json", {"github": GITHUB})
    assert found("github") == claude


def test_other_servers_do_not_get_in_the_way(pc):
    """앱 설정의 상관없는 서버에 키가 적혀 있어도 필요한 서버만 넘기고, 그 키를 옮겨 적지 않음."""
    path = pc("home/.claude.json", {"github": GITHUB, "slack": {"command": "x", "env": {"T": "secret-value"}}}, projects={})
    text = (used := found("github")).read_text(encoding="utf-8")
    assert used != path and "secret-value" not in text
    assert json.loads(text) == {"mcpServers": {"github": {**GITHUB, "cwd": str(path.parent)}}}
    assert found("slack") == path   # 키가 그대로 적힌 서버는 원래 파일로. 러너가 거절하고 알려 줌


def test_a_file_in_this_folder_is_never_used_without_asking(pc, monkeypatch):
    here = pc("work/.mcp.json", {"github": GITHUB})
    answers(monkeypatch, "7", "1")
    assert found("github") == here
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("고른 파일을 기억해야 합니다"))
    assert found("github") == here
    here.unlink()
    answers(monkeypatch, f"& '{pc('home/my tools/s.json', {'github': GITHUB})}'")   # 끌어다 놓기
    assert found("github").name == "s.json"


def test_two_apps_are_asked(pc, monkeypatch):
    pc("home/.cursor/mcp.json", {"github": GITHUB})
    pc("roaming/Claude/claude_desktop_config.json", {"github": GITHUB})
    answers(monkeypatch, "2")
    assert found("github").parent.name == ".cursor"


def test_broken_files_are_skipped_and_scripts_are_told(pc, monkeypatch, tmp_path):
    (tmp_path / "home/.claude.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="--mcp-config"):
        found("github")


def test_given_file_is_left_alone(pc):
    assert find.fill([*RUN, "--mcp-server=a", "--mcp-config", "x.json"]) == [*RUN, "--mcp-config", "x.json"]
    assert find.fill(["--help"]) == ["--help"]


def test_nothing_found_shows_where_it_looked(pc, monkeypatch, capsys):
    pc("home/.cursor/mcp.json", {"slack": GITHUB})
    mine = pc("desk/servers.json", {"github": GITHUB})
    monkeypatch.setattr("builtins.input", lambda _: f'"{mine}"')
    assert found("github") == mine
    out = capsys.readouterr().out
    assert "claude_desktop_config.json" in out and "github" in out
    assert "필요한 서버가 없음" in next(line for line in out.splitlines() if ".cursor" in line)
