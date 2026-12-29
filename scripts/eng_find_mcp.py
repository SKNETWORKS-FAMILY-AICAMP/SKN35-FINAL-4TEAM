"""MCP 설정 파일을 찾아 줍니다 (①). slotagent-runner doctor·run 에 --mcp-config 를 안 적었을 때 씁니다.

자주 쓰는 앱의 정해진 자리만 봅니다(디스크 전체를 뒤지지 않음). 파일에 적힌 명령이 실행되므로, 내 계정의 앱 설정에서
하나만 찾았을 때만 바로 쓰고 지금 폴더의 파일이거나 여러 개면 물어봅니다. 한 번 고른 파일은 프로필마다 기억합니다.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from slotagent.runner_profiles import profile_path, profile_root

HERE = (".mcp.json", ".cursor/mcp.json", "mcp.json", "servers.json")


def app_files() -> list[Path]:
    home = Path.home()
    files = [home / ".cursor/mcp.json", home / ".claude.json", home / ".codeium/windsurf/mcp_config.json",
             home / "Library/Application Support/Claude/claude_desktop_config.json", home / ".config/Claude/claude_desktop_config.json"]
    if roaming := os.environ.get("APPDATA"):
        files.insert(0, Path(roaming) / "Claude/claude_desktop_config.json")
    if local := os.environ.get("LOCALAPPDATA"):   # Store 로 설치한 Claude
        files += sorted(Path(local).glob("Packages/Claude_*/LocalCache/Roaming/Claude/claude_desktop_config.json"))
    return files


def servers_in(path: Path) -> dict | None:
    """파일에 적힌 서버. MCP 설정이 아니면 None."""
    try:
        spec = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(spec, dict):
        return None
    found = spec["servers"] if spec.get("kind") in ("local", "docker") and "servers" in spec else spec.get("mcpServers")
    return found if isinstance(found, dict) and found else None


def fits(path: Path, wanted: list[str]) -> bool:
    found = servers_in(path)
    return found is not None and set(wanted) <= set(found)


def ask(files: list[Path], wanted: list[str]) -> Path:
    if not sys.stdin.isatty():
        raise SystemExit("MCP 설정 파일을 정하지 못했습니다. --mcp-config 뒤에 파일 경로를 적어 주세요.")
    names = ", ".join(wanted)
    if files:
        print("MCP 설정 파일을 찾았습니다. 이 파일에 적힌 도구 서버를 이 PC 에서 실행합니다.")
        for no, path in enumerate(files, 1):
            print(f"  {no}. {path}")
        say = "쓸 파일의 번호를 적거나, 다른 파일을 이 창에 끌어다 놓고 Enter: "
    else:
        print(f"MCP 설정 파일을 찾지 못했습니다{f' (필요한 도구 서버: {names})' if names else ''}.")
        print("내 에이전트의 도구 서버를 켜는 방법이 적힌 JSON 파일입니다. 여기를 찾아봤습니다:")
        for path in [*app_files(), *(Path.cwd() / name for name in HERE)]:
            print(f"  {path}{'  (파일은 있지만 필요한 서버가 없음)' if path.is_file() else ''}")
        print("파일을 만드는 방법은 웹의 러너 안내 '도구 서버 설정 파일'에 있습니다.")
        say = "설정 파일을 이 창에 끌어다 놓거나 경로를 적고 Enter: "
    while True:
        try:
            answer = input(say).strip().removeprefix("& ").strip("\"' ")   # PowerShell 은 끌어다 놓으면 & '경로' 로 넣기도 함
        except EOFError:
            raise SystemExit("MCP 설정 파일을 정하지 못했습니다.") from None
        path = files[int(answer) - 1] if answer.isdecimal() and 1 <= int(answer) <= len(files) else Path(answer).expanduser()
        if answer and fits(path, wanted):
            return path.absolute()
        print(f"이 파일은 쓸 수 없습니다. mcpServers 가 적힌 JSON 이고{f' {names} 서버가 들어 있어야' if names else ' 서버가 하나 이상이어야'} 합니다.")


def only(path: Path, wanted: list[str], keep: Path) -> Path:
    """앱 설정에는 이 에이전트와 상관없는 서버도 있어, 그 서버 때문에 멈추지 않게 필요한 것만 옮겨 적음.
    키 값이 그대로 적힌 서버는 옮기지 않고 원래 파일을 넘김(러너가 거절하고 고칠 곳을 알려 줌)."""
    spec, found = json.loads(path.read_text(encoding="utf-8-sig")), servers_in(path)
    if not wanted or "mcpServers" not in spec or set(found) == set(wanted):
        return path
    picked = {}
    for name in wanted:
        item = found[name]
        values = [*(item.get("env") or {}).values(), *(item.get("headers") or {}).values()] if isinstance(item, dict) else [""]
        if not all(isinstance(value, str) and "${" in value for value in values):
            return path
        picked[name] = item if "url" in item else {**item, "cwd": str(path.parent / item.get("cwd", "."))}
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text(json.dumps({"mcpServers": picked}, ensure_ascii=False), encoding="utf-8")
    return keep


def fill(argv: list[str]) -> list[str]:
    """--mcp-server 를 떼고, --mcp-config 가 없으면 찾아서 붙임."""
    wanted, rest, profile = [], [], None
    items = iter(argv)
    for item in items:
        name, _, value = item.partition("=")
        if name == "--mcp-server":
            wanted.append(value or next(items, ""))
            continue
        rest.append(item)
        if name == "--profile":
            if not value:
                rest.append(value := next(items, ""))
            profile = value
    if {"-h", "--help"} & set(rest) or any(item.partition("=")[0] in ("--mcp-config", "--stdio") for item in rest):
        return rest
    memory = profile_root() / f"{profile_path(profile).stem}.mcp.json" if profile else None
    path = None
    if memory and memory.exists():
        try:
            path = Path(json.loads(memory.read_text(encoding="utf-8"))["path"])
        except (OSError, ValueError, KeyError, TypeError):
            path = None
        if path and not fits(path, wanted):   # 지웠거나 다른 도구로 바꾼 파일
            path = None
    if path is None:
        mine = [p for p in app_files() if fits(p, wanted)]
        here = [p for p in (Path.cwd() / name for name in HERE) if fits(p, wanted) and p not in mine]
        path = mine[0] if len(mine) == 1 and not here and wanted else ask([*mine, *here], wanted)
        if memory:
            memory.parent.mkdir(parents=True, exist_ok=True)
            memory.write_text(json.dumps({"path": str(path)}), encoding="utf-8")
    print(f"MCP 설정 파일: {path}  (다른 파일을 쓰려면 --mcp-config 경로)")
    return [*rest, "--mcp-config", str(only(path, wanted, profile_root() / f"{profile_path(profile).stem}.servers.json") if profile else path)]
