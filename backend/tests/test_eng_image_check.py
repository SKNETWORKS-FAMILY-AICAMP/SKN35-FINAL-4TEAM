"""① 에이전트 이미지의 정답 검색(② 12/19 합의). Docker 안 씀."""

import gzip
import io
import json
import tarfile
import zipfile

import pytest
from test_eng_gateway import connect  # noqa: F401  (scripts 경로를 넣음)

import eng_image_check as check  # isort: skip

CODE, HASH = "SAMPLE_SECRET_TASK-X001", "ab" * 32
WORDS = {CODE.lower(): "task_code", HASH: "pack_hash"}


def scan(**files):
    found = check._Scan(WORDS)
    with io.BytesIO() as raw:
        with tarfile.open(fileobj=raw, mode="w") as box:
            for name, data in files.items():
                item = tarfile.TarInfo(name.replace("__", "/"))
                item.size = len(data)
                box.addfile(item, io.BytesIO(data))
        raw.seek(0)
        found.tar("/", raw)
    return found.result()


def zipped(data, name="inner.txt"):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr(name, data)
    return raw.getvalue()


def test_ordinary_files_are_clean():
    other = b"OTHER_PRODUCT_CODE-001 pack.json " + b"cd" * 32 + CODE.encode() + b"9"   # 우리 것이 아닌 코드·해시, 더 긴 번호
    result = scan(app__main=other, app__lib=zipped(b"plain"))
    assert result["clean"] and result["files"] == 3


@pytest.mark.parametrize(("data", "kind"), [
    (CODE.encode(), "task_code"), (b"x" * (check._CHUNK - 10) + b" " + CODE.encode(), "task_code"),   # 읽는 경계에 걸침
    (f"sha256:{HASH}".encode(), "pack_hash"), (b"github.com/SKNETWORKS/skn35-FINAL-4team.git", "repository"),
    (gzip.compress(CODE.encode()), "task_code"), (zipped(gzip.compress(CODE.encode())), "task_code"),
    (zipped(b"{}", "data/pack.json"), "file_name"), (zipped(b"x", "QUESTIONS.md"), "file_name"),
    (CODE.lower().encode(), "task_code"), (CODE.encode("utf-16"), "task_code"), (CODE.encode("utf-16-be"), "task_code"),
    (zipped(b"x", f"{CODE}.txt"), "task_code"),
])
def test_pack_traces_are_found(data, kind):
    result = scan(opt__thing=data)
    assert not result["clean"] and [kind] in result["found"].values()
    assert CODE.lower() not in json.dumps(result).lower()   # 어느 문항인지는 결과에 안 적음


def test_unreadable_archives_are_not_called_clean():
    deep = CODE.encode()
    for _ in range(check._DEPTH + 1):
        deep = gzip.compress(deep)
    for data in (b"PK\x03\x04broken", gzip.compress(b"x" * 99)[:-12], deep):
        result = scan(a=data)
        assert not result["clean"] and result["unread_files"] == 1


def test_links_are_checked_by_name():
    found = check._Scan(WORDS)
    with io.BytesIO() as raw:
        with tarfile.open(fileobj=raw, mode="w") as box:
            link = tarfile.TarInfo("opt/pack.json")
            link.type, link.linkname = tarfile.SYMTYPE, "/data/x"
            box.addfile(link)
        raw.seek(0)
        found.tar("/", raw)
    assert found.result()["found"] == {"/opt/pack.json": ["file_name"]}


@pytest.mark.parametrize(("name", "value"), [("_TOTAL", 10), ("_FILES", 1), ("_SECONDS", -1)])
def test_whole_scan_is_bounded(monkeypatch, name, value):
    monkeypatch.setattr(check, name, value)
    with pytest.raises(check._Limit):
        scan(a=b"x" * 50, b=b"y")


def test_huge_zip_listing_is_not_loaded(monkeypatch):
    monkeypatch.setattr(check, "_ZIP_LIST", 10)
    assert scan(a=zipped(b"x"))["unread_files"] == 1


def test_known_words_come_from_our_packs():
    words = check.known()
    assert {"task_code", "pack_hash"} == set(words.values())
    assert all(check._WORDS.fullmatch(word.encode()) for word in words), "검색 모양에 안 맞는 문항 코드"
