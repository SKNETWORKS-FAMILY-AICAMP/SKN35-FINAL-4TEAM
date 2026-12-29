"""① 사용자 PC 에 설치하는 러너. 저장소가 없어도 uv tool install <주소> 로 설치합니다.

POST /api/runner/install                     웹 로그인 + Plus. 10분 동안 쓰는 받기 주소
GET  /api/runner/install/<표>/<파일 이름>.whl   그 주소로 받음. uv 는 로그인 쿠키를 못 보내 서명한 표로 확인

돌고 있는 서버의 코드에서 러너가 불러오는 파일만 골라 그때 묶으므로 서버와 판이 어긋나지 않습니다.
받은 사람은 내용을 볼 수 있어 판정기·통계·평가팩·정답이 들어가면 안 됩니다. 시험(test_eng_runner_package)이 지킵니다.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import io
import sys
import time
import tomllib
import zipfile
from functools import cache
from importlib.metadata import version as installed
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import Response

from slotagent.api import eng_auth, eng_intake, eng_limits
from slotagent.common import session
from slotagent.common.checks import CheckError
from slotagent.engine import eng_remote_gateway

ROOT = Path(__file__).resolve().parents[4]
SOURCES = (ROOT / "backend/src", ROOT / "scripts")
VERSION = "0.1.0"
FILE_NAME = f"slotagent_runner-{VERSION}-py3-none-any.whl"
TICKET_SEC = 600
START = ("eng_runner_app", "eng_cli_runner", "eng_customer_eval", "slotagent.runner", "slotagent.runner_login",
         "slotagent.runner_doctor", "slotagent.runner_run")
# 러너가 이름 하나만 쓰는데 서버 코드를 통째로 끌고 오는 파일. 설치 파일에는 이 내용으로 넣음
REPLACED = {
    # shortcut: ④ 가 runner_execute 에서 engine.eng_servers 를 직접 부르면 지움
    "slotagent.workers.eng_serve": "from slotagent.engine.eng_servers import load_stdio  # noqa: F401\n",
    # 러너는 주소와 환경 변수 이름만 씀. 나머지는 서버 관문
    "slotagent.engine.eng_remote_gateway": f"PREFIX = {eng_remote_gateway.PREFIX!r}\nTOKEN_ENV = {eng_remote_gateway.TOKEN_ENV!r}\n",
    # 최종 평가 취급 유형의 이름을 밖에 안 냄. 설치한 러너는 우리 평가팩을 열지 않아 빈 값이면 됨
    "slotagent.grading.eng_explain": "TREAT_AS_HELD = PUBLIC_ONLY = frozenset()\n",
}
IMPORT_NAMES = {"dotenv": "python-dotenv", "rank_bm25": "rank-bm25"}

router = APIRouter(prefix="/api/runner")


def _path(module: str) -> Path | None:
    for source in SOURCES:
        base = source.joinpath(*module.split("."))
        for path in (base.with_suffix(".py"), base / "__init__.py"):
            if path.is_file():
                return path
    return None


def _imports(code: str, package: str):
    for node in ast.walk(ast.parse(code)):   # 함수 안에서 늦게 부르는 것까지
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")
            base = ".".join([*(parts[:len(parts) - node.level + 1] if node.level else ()), *([node.module] if node.module else ())])
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names)


def collect() -> tuple[dict[str, str], set[str]]:
    """(설치 파일 안의 경로 → 내용, 필요한 외부 라이브러리)."""
    todo, files, outside, seen = list(START), {}, set(), set()
    while todo:
        module = todo.pop()
        if module in seen:
            continue
        seen.add(module)
        path = _path(module)
        if path is None:
            top = module.partition(".")[0]
            if top not in sys.stdlib_module_names and _path(top) is None:
                outside.add(IMPORT_NAMES.get(top, top))
            continue
        code = REPLACED.get(module)
        code = path.read_text(encoding="utf-8") if code is None else code
        source = next(s for s in SOURCES if path.is_relative_to(s))
        files[path.relative_to(source).as_posix()] = ast.unparse(ast.parse(code)) + "\n"   # 주석은 뺌. 평가 문항 이름과 내부 메모가 있음
        parts = module.split(".")
        todo += [".".join(parts[:i]) for i in range(1, len(parts))]
        todo += _imports(code, module if path.name == "__init__.py" else module.rpartition(".")[0])
    for schema in sorted((ROOT / "contracts/schemas").glob("*.schema.json")):
        files[f"slotagent/_contracts/{schema.name}"] = schema.read_text(encoding="utf-8")
    return files, outside


def _requirement(name: str) -> str:
    """시험한 판 그대로. psycopg 처럼 추가 묶음이 필요한 것은 pyproject 에 적은 대로."""
    declared = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    extra = next((d[len(name):d.index("]") + 1] for d in declared if d.startswith(f"{name}[")), "")
    return f"{name}{extra}=={installed(name)}"


@cache
def wheel() -> bytes:
    files, outside = collect()
    info = f"slotagent_runner-{VERSION}.dist-info"
    files[f"{info}/METADATA"] = "\n".join([
        "Metadata-Version: 2.1", "Name: slotagent-runner", f"Version: {VERSION}", "Requires-Python: >=3.12,<3.13",
        *(f"Requires-Dist: {_requirement(name)}" for name in sorted(outside)), "", ""])
    files[f"{info}/WHEEL"] = "Wheel-Version: 1.0\nGenerator: slotagent\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    files[f"{info}/entry_points.txt"] = "[console_scripts]\nslotagent-runner = eng_runner_app:main\n"
    record, out = [], io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in sorted(files.items()):
            raw = text.encode("utf-8")
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
            record.append(f"{name},sha256={digest},{len(raw)}")
            archive.writestr(zipfile.ZipInfo(name), raw, zipfile.ZIP_DEFLATED)   # 날짜를 고정해 같은 코드면 같은 파일
        archive.writestr(zipfile.ZipInfo(f"{info}/RECORD"), "\n".join([*record, f"{info}/RECORD,,", ""]))
    return out.getvalue()


def _signed(until: str) -> str:
    secret = eng_auth._auth_secret()
    if secret is None:
        if session.public_url():
            raise NotImplementedError("SLOTAGENT_AUTH_SECRET 이 없습니다.")
        secret = b"local"   # 로그인을 안 켠 내 PC 서버
    return hmac.new(secret, f"runner-install:{until}".encode(), hashlib.sha256).hexdigest()


@router.post("/install")
def ticket_route(request: Request):
    user = eng_intake._user()
    with request.app.state.connect() as conn, conn.transaction():
        eng_limits.check_runner_link(conn, user)
    until = str(int(time.time()) + TICKET_SEC)
    return {"path": f"/api/runner/install/{until}.{_signed(until)}/{FILE_NAME}", "minutes": TICKET_SEC // 60}


@router.get(f"/install/{{ticket}}/{FILE_NAME}")
def download_route(ticket: str):
    until, _, signature = ticket.partition(".")
    if not hmac.compare_digest(signature.encode(), _signed(until).encode()) or int(until) <= time.time():
        raise CheckError("not_found", ["설치 주소가 끝났습니다. 화면에서 새로 받아 주세요."])
    return Response(wheel(), media_type="application/octet-stream", headers={"Cache-Control": "private, no-store"})
