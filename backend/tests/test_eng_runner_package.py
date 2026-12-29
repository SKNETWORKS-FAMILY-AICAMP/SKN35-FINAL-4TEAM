"""① 사용자 PC 에 설치하는 러너 (api/eng_runner_package.py). 저장소가 없는 곳에서도 돌고, 밖에 내면 안 되는 것이 안 들어가는지."""
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from slotagent.api import eng_runner_package as package

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    folder = tmp_path_factory.mktemp("installed")
    zipfile.ZipFile(io.BytesIO(package.wheel())).extractall(folder)
    return folder


def run(folder, *args):
    """저장소 경로 없이 설치한 파일만으로. 라이브러리는 지금 환경의 것."""
    code = f"import sys; sys.path[:] = [{str(folder)!r}, *(p for p in sys.path if 'final_project' not in p or 'site-packages' in p)]\n" \
           "import eng_runner_app, slotagent; assert slotagent.__file__.startswith(sys.path[0]); sys.exit(eng_runner_app.main(sys.argv[1:]))"
    return subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", code, *args], capture_output=True, text=True, encoding="utf-8", cwd=folder, timeout=120)


def test_nothing_private_is_inside():
    """판정기·통계·평가팩·서버 코드, 평가 문항 유형 이름, 이 PC 의 경로와 키."""
    files, _ = package.collect()
    assert not [f for f in files if re.search(r"/(api|stats|reports|packs|chatbot|intake)/|pack_|eng_main|eng_pipeline|/db\.py", f)]
    text = "\n".join(files.values())
    pack = json.loads((ROOT / "packs/it_ops/v0.5-350-1218/pack.json").read_text(encoding="utf-8"))
    assert not [t["code"] for t in pack["templates"] if t["code"] in text]
    assert not re.search(r"sk-[A-Za-z0-9_-]{20}|C:\\Users|D:\\final|postgres(ql)?://\w+:\w+@", text)


@pytest.mark.parametrize("args,says", [
    (["agent", "--help"], "--own-tasks"), (["draft", "--help"], "--purpose"), (["login", "--help"], "--base-url"), (["start", "--help"], "--provider"),
    (["doctor", "--help"], "--mcp-config"), (["run", "--help"], "--mcp-config")])
def test_every_command_opens_without_the_repository(unpacked, args, says):
    done = run(unpacked, *args)
    assert done.returncode == 0 and says in done.stdout, done.stderr[-2000:]


def test_unknown_command_shows_how_to_use(unpacked):
    done = run(unpacked, "nope")
    assert done.returncode == 2 and "slotagent-runner agent" in done.stderr


def test_real_tools_are_read_without_the_repository(unpacked, tmp_path):
    """계약 검사(contracts)와 MCP 연결까지."""
    server = Path(__file__).with_name("customer_orders_server.py")
    (tmp_path / "servers.json").write_text(json.dumps({"servers": {"shop": [sys.executable, "-X", "utf8", str(server)]}}), encoding="utf-8")
    done = run(unpacked, "tools", str(tmp_path / "servers.json"), "--out", str(tmp_path / "eval.json"))
    assert done.returncode == 0 and "read list_products" in done.stdout, done.stderr[-2000:]
