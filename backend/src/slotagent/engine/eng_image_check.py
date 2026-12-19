"""① 에이전트 이미지와 넣을 설정 파일에 평가팩·정답이 들어 있는지 검색합니다(② 12/19 합의).

  python -m slotagent.engine.eng_image_check <이미지> [설정 파일 ...]   (backend 에서, PYTHONPATH=src)

eng_agent_connect.py --container-image 는 실행할 때마다 이 검사를 하고 결과의 isolation.leak_check 에 남깁니다.
찾는 것: 저장소 이름, pack.json·QUESTIONS.md 파일, 우리 문항 코드, 팩 해시(파일 이름과 내용, UTF-16 포함).
압축 파일(zip·gz·xz·bz2·tar)은 세 겹까지 풀어 봅니다. 시간·크기·파일 수 상한을 넘으면 멈추고 다 못 본 것으로 남깁니다.
한계: 암호화하거나 바꿔 적어 숨긴 자료는 못 찾습니다. clean=false 이거나 못 읽은 압축 파일이 있으면 순위에 넣지 않습니다.
"""

from __future__ import annotations

import bz2
import gzip
import hashlib
import io
import json
import lzma
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from functools import cache
from pathlib import Path, PurePosixPath

from slotagent.engine.eng_agent_container import ROOT, _docker
from slotagent.packs.loader import pack_content_hash

REPO = "skn35-final-4team"
NAMES = {"pack.json", "questions.md"}
_WORDS = re.compile(rb"(?i)" + REPO.encode() + rb"|(?<![a-z0-9_])[a-z][a-z0-9_]{4,80}-x?[0-9]{3}(?![0-9])"
                    rb"|(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
# 큰 이미지도 몇 분 안에 보도록 문항 코드는 드문 끝부분(-001)을 먼저 찾고 앞을 봅니다. 앞에서부터 맞추면 1MB 에 0.15초가 넘습니다.
_TAIL, _HEAD = re.compile(rb"-x?[0-9]{3}(?![0-9])"), re.compile(rb"(?<![a-z0-9_])[a-z][a-z0-9_]{4,80}\Z")
_CHUNK, _OVERLAP, _DEPTH, _MAX = 1 << 22, 512, 3, 1 << 31
_TOTAL, _FILES, _SECONDS, _ZIP_LIST = 1 << 35, 2_000_000, 600, 1 << 28   # 검사 전체의 상한. 넘으면 clean 이 아님
_PACKED = {b"PK\x03\x04": "zip", b"\x1f\x8b": "gz", b"\xfd7zXZ\x00": "xz", b"BZh": "bz2"}


@cache
def known() -> dict[str, str]:
    """우리 팩의 문항 코드와 해시. 결과에는 종류만 적고 코드는 적지 않습니다(held)."""
    words = {}
    for path in (ROOT / "packs").glob("*/*/pack.json"):
        raw = path.read_bytes()
        pack = json.loads(raw)
        words.update({t["code"].lower(): "task_code" for t in pack.get("tasks", [])})
        for digest in (hashlib.sha256(raw).hexdigest(), pack_content_hash(pack).removeprefix("sha256:")):
            words[digest] = "pack_hash"
    if not words:
        raise RuntimeError("검색할 평가팩을 찾지 못했습니다.")
    return words


class _Limit(Exception):
    """검사 전체의 상한을 넘음."""


def _zip_list_size(copy) -> int:
    """압축 목록의 크기. 목록은 통째로 메모리에 올라가므로 열기 전에 봅니다."""
    copy.seek(0, io.SEEK_END)
    copy.seek(max(0, copy.tell() - 65_557))
    end = copy.read()
    at = end.rfind(b"PK\x05\x06")
    copy.seek(0)
    return int.from_bytes(end[at + 12:at + 16], "little") if at >= 0 else 0


class _Scan:
    def __init__(self, words: dict[str, str]):
        self.words, self.found, self.files, self.unread = words, {}, 0, []
        self.plain = [(REPO.encode(), "repository"), *((w.encode(), kind) for w, kind in words.items() if kind != "task_code")]
        self.bytes, self.deadline = 0, time.monotonic() + _SECONDS

    def hit(self, path: str, kind: str):
        self.found.setdefault(path, set()).add(kind)

    def look(self, path: str, data: bytes):
        low = data.lower()
        for word, kind in self.plain:
            if word in low:
                self.hit(path, kind)
        for tail in _TAIL.finditer(low):
            head = _HEAD.search(low[max(0, tail.start() - 82):tail.start()])
            if head and (kind := self.words.get((head[0] + tail[0]).decode("ascii"))):
                self.hit(path, kind)

    def name(self, path: str):
        """이름만으로 아는 것. 링크도 봅니다."""
        self.files += 1
        if self.files > _FILES:
            raise _Limit("파일 수")
        if PurePosixPath(path.replace("!", "/")).name.lower() in NAMES:
            self.hit(path, "file_name")
        self.look(path, path.encode("utf-8", "replace"))

    def file(self, path: str, stream, depth: int = 0):
        self.name(path)
        with tempfile.SpooledTemporaryFile(max_size=1 << 24) as copy:
            size, tail = 0, b""
            while chunk := stream.read(_CHUNK):
                size += len(chunk)
                self.bytes += len(chunk)
                if self.bytes > _TOTAL or time.monotonic() > self.deadline:
                    raise _Limit("크기나 시간")
                if size > _MAX:
                    self.unread.append(path)
                    return
                self.look(path, tail + chunk)
                if b"\0" in chunk:   # UTF-16 글
                    self.look(path, (tail + chunk).translate(None, b"\0"))
                tail = (tail + chunk)[-_OVERLAP:]
                copy.write(chunk)
            copy.seek(0)
            head = copy.read(512)
            copy.seek(0)
            kind = next((k for magic, k in _PACKED.items() if head.startswith(magic)), "tar" if head[257:262] == b"ustar" else None)
            if kind is None:
                return
            if depth >= _DEPTH:
                self.unread.append(path)
                return
            try:
                self._open(path, kind, copy, depth + 1)
            except (OSError, EOFError, ValueError, RuntimeError, NotImplementedError, lzma.LZMAError, tarfile.TarError,
                    zipfile.BadZipFile):   # 암호가 걸렸거나 깨진 압축
                self.unread.append(path)

    def _open(self, path: str, kind: str, copy, depth: int):
        if kind == "zip":
            if _zip_list_size(copy) > _ZIP_LIST:
                raise ValueError("압축 목록이 너무 큼")
            with zipfile.ZipFile(copy) as box:
                for item in box.infolist():
                    if item.is_dir():
                        self.name(f"{path}!{item.filename.rstrip('/')}")
                    else:
                        with box.open(item) as inner:
                            self.file(f"{path}!{item.filename}", inner, depth)
        elif kind == "tar":
            self.tar(path + "!", copy, depth)
        else:
            with {"gz": gzip, "xz": lzma, "bz2": bz2}[kind].open(copy) as inner:
                self.file(path + "!", inner, depth)

    def tar(self, prefix: str, stream, depth: int = 0):
        with tarfile.open(fileobj=stream, mode="r|") as box:
            for item in box:
                if item.isfile():
                    self.file(prefix + item.name, box.extractfile(item), depth)
                else:   # 링크·폴더
                    self.name(prefix + item.name)
                    self.look(prefix + item.name, item.linkname.encode("utf-8", "replace"))

    def _shown(self, path: str) -> str:
        """결과에 적을 경로. 문항 코드가 든 이름은 가립니다(held)."""
        def hide(match):
            return "[가림]" if match[0].decode("ascii").lower() in self.words else match[0].decode("ascii")
        return re.sub(_WORDS.pattern.decode(), lambda m: hide({0: m[0].encode()}), path)

    def result(self) -> dict:
        return {"clean": not self.found and not self.unread, "files": self.files, "known_words": len(self.words),
                "found": {self._shown(path): sorted(kinds) for path, kinds in sorted(self.found.items())[:50]}, "found_files": len(self.found),
                "unread": sorted(map(self._shown, self.unread))[:50], "unread_files": len(self.unread)}


def check_image(image: str, files: list[Path] = ()) -> dict:
    """이미지 id 로 컨테이너를 만들기만 하고(실행 안 함) 파일을 꺼내 검색합니다."""
    scan = _Scan(known())
    image_id = _docker("image", "inspect", "--format", "{{.Id}}", image)
    # 환경 변수·실행 명령·만든 과정에 적힌 글도 에이전트가 볼 수 있음
    scan.file("(이미지 설정)", io.BytesIO(_docker("image", "inspect", image_id).encode()))
    name = _docker("create", "--network", "none", image_id, "true")
    try:
        with subprocess.Popen(["docker", "export", name], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as export:
            timer = threading.Timer(_SECONDS, export.kill)   # 꺼내기가 멈춰도 검사는 끝남
            timer.start()
            try:
                scan.tar("/", export.stdout)
                while export.stdout.read(_CHUNK):
                    pass
            except (_Limit, tarfile.TarError, OSError) as exc:
                scan.unread.append(f"(끝까지 못 봄: {exc})")
                export.kill()
            finally:
                timer.cancel()
        if export.returncode != 0 and not scan.unread:
            raise RuntimeError("이미지의 파일을 끝까지 꺼내지 못했습니다.")
    finally:
        _docker("rm", "-f", name)
    for path in files:
        with Path(path).open("rb") as stream:
            scan.file(f"/agent/{Path(path).name}", stream)
    return {"image_id": image_id, "agent_files": sorted(Path(p).name for p in files), **scan.result()}


if __name__ == "__main__":
    report = check_image(sys.argv[1], [Path(p) for p in sys.argv[2:]])
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["clean"] else 1)
