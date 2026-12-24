"""Read exactly one public GitHub JSON/YAML file; never execute or persist it."""

import base64
import binascii
import json
import re
import time
from urllib.parse import quote

import httpx

from slotagent.common.checks import CheckError

MAX_BYTES = 1024 * 1024
MAX_RESPONSE = 2 * MAX_BYTES  # GitHub JSON envelope plus base64 and line breaks


def _fail(message: str) -> CheckError:
    return CheckError("invalid_spec", [message])


def _http() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(10, connect=5), trust_env=False, follow_redirects=False)


def _location(repository: str, ref: str, path: str) -> tuple[str, str]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repository):
        raise _fail("저장소는 owner/repository 형식으로 입력해 주세요.")
    owner, repo = repository.split("/")
    if repo in {".", ".."} or repo.endswith(".git"):
        raise _fail("저장소 이름을 확인해 주세요.")
    if ref and (not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", ref)
                or any(part in {"", ".", ".."} for part in ref.split("/"))):
        raise _fail("브랜치, 태그 또는 커밋을 확인해 주세요.")
    parts = path.split("/")
    if (not path or len(path) > 1024 or any(part in {"", ".", ".."} for part in parts)
            or any(ord(c) < 32 or ord(c) == 127 or c in "\\%?#" for c in path)
            or not re.search(r"\.(json|ya?ml)$", parts[-1], re.IGNORECASE)):
        raise _fail("저장소 안의 JSON·YAML 파일 경로를 확인해 주세요.")
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{quote(path, safe='/')}"
    return url, parts[-1]


def fetch_spec(repository: str, path: str, ref: str = "") -> dict[str, str]:
    url, filename = _location(repository, ref, path)
    try:
        with _http() as client, client.stream(
            "GET", url, params={"ref": ref} if ref else None,
            headers={"Accept": "application/vnd.github+json", "Accept-Encoding": "identity",
                     "X-GitHub-Api-Version": "2022-11-28"},
        ) as response:
            if response.status_code == 404:
                raise _fail("공개 저장소에서 파일을 찾지 못했어요. 비공개 저장소는 직접 파일을 올려 주세요.")
            if response.status_code in {403, 429}:
                raise _fail("GitHub 조회 제한에 걸렸어요. 잠시 뒤 다시 시도하거나 파일을 직접 올려 주세요.")
            if response.status_code != 200:
                raise _fail("GitHub에서 파일을 가져오지 못했어요.")
            if int(response.headers.get("content-length", "0")) > MAX_RESPONSE:
                raise _fail("1MB 이하의 설정 파일만 가져올 수 있어요.")
            data = bytearray()
            deadline = time.monotonic() + 15
            for chunk in response.iter_bytes(chunk_size=65536):
                if time.monotonic() > deadline:
                    raise _fail("GitHub 응답 시간이 너무 길어요. 다시 시도해 주세요.")
                if len(data) + len(chunk) > MAX_RESPONSE:
                    raise _fail("1MB 이하의 설정 파일만 가져올 수 있어요.")
                data.extend(chunk)
        item = json.loads(data)
        if (not isinstance(item, dict) or item.get("type") != "file" or item.get("path") != path
                or item.get("name") != filename or item.get("encoding") != "base64"
                or type(item.get("size")) is not int or not 0 <= item["size"] <= MAX_BYTES
                or not isinstance(item.get("content"), str)):
            raise _fail("1MB 이하의 JSON·YAML 파일만 가져올 수 있어요.")
        raw = base64.b64decode("".join(item["content"].splitlines()), validate=True)
        if len(raw) != item["size"] or len(raw) > MAX_BYTES:
            raise _fail("파일 크기를 확인하지 못했어요.")
        return {"filename": filename, "content": raw.decode("utf-8")}
    except CheckError:
        raise
    except (httpx.HTTPError, ValueError, TypeError, binascii.Error, RecursionError):
        # Do not echo upstream bodies, supplied locations, or raw content into errors.
        raise _fail("GitHub 파일을 읽지 못했어요. UTF-8 설정 파일인지 확인하고 다시 시도해 주세요.") from None
