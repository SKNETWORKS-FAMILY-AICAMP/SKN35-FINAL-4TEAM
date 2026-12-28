"""① servers.json 읽기. 워커와 러너가 같이 씁니다. 워커 코드(채점·통계)를 안 불러와야 러너 설치 파일이 작습니다."""

from __future__ import annotations

import json
from pathlib import Path

from slotagent.engine.eng_docker import DockerServer, DockerStdioConfig, ReadOnlyMount
from slotagent.engine.eng_stdio import LocalStdioConfig


def load_stdio(path: str | Path, *, allow_url: bool = True):
    """servers.json → LocalStdioConfig 또는 DockerStdioConfig. 값 검사는 각 클래스가 합니다.

    allow_url=False 면 주소(url) 서버를 거절합니다(워커). 러너는 고객 도구 평가(④ B안)에 주소 서버를 씁니다.
    """
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or not isinstance(spec.get("servers"), dict):
        raise ValueError("servers 칸이 있는 JSON 객체가 필요합니다.")
    timeouts = {k: spec[k] for k in ("timeout_sec", "startup_timeout_sec") if k in spec}
    if spec.get("kind") == "local":
        config = LocalStdioConfig(spec["servers"], **timeouts)
        if config.headers and not allow_url:
            # 워커는 우리 평가팩만 돌립니다. 정답이 연습 자료에 묶여 있어 고객 주소 서버로 보내지 않습니다(② 12/18).
            # 주소 서버는 러너(고객 PC)와 외부 평가의 고객 문항 파일(--pack)에서만 씁니다.
            raise ValueError("워커 설정에는 주소(url) 서버를 쓸 수 없습니다. 러너나 고객 문항 파일(--pack)로 평가하세요.")
        return config
    if spec.get("kind") == "docker":
        servers = {
            name: DockerServer(**{**s, "mounts": tuple(ReadOnlyMount(**m) for m in s.get("mounts", ()))})
            for name, s in spec["servers"].items()
        }
        return DockerStdioConfig(servers, scope=spec.get("scope"), **timeouts)
    raise ValueError("kind 는 local 또는 docker 여야 합니다.")
