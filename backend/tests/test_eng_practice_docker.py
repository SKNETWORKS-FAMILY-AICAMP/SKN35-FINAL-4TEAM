"""① ② 연습 서버 이미지(P-03)를 실제 Docker 로 띄워 시작 전 검사(매니페스트)를 확인합니다.

이미지가 없으면 건너뜁니다. 빌드 (루트에서):
  docker build -t slotagent-it-ops-practice:0.1.1 -f packs/it_ops/v0.1/practice/Dockerfile .
"""

import json
import subprocess
from pathlib import Path

import pytest
from test_eng_docker import docker_cli as docker_cli
from test_eng_docker import execution

from slotagent.engine import eng_docker
from slotagent.engine.loop import ToolEnvironmentError

IMAGE = "slotagent-it-ops-practice:0.1.1"
PRACTICE = Path(__file__).resolve().parents[2] / "packs" / "it_ops" / "v0.1" / "practice"
DATA = PRACTICE.parent / "data"


@pytest.fixture(scope="module")
def image(docker_cli):
    if subprocess.run([docker_cli, "image", "inspect", IMAGE], capture_output=True, timeout=30).returncode != 0:
        pytest.skip(f"{IMAGE} 이미지가 없어 건너뜁니다.")
    return docker_cli


def expected():
    """② servers.json 에서 기대값을 만듭니다. 이미지 안 매니페스트와 같은 원본입니다."""
    spec = json.loads((PRACTICE / "servers.json").read_text(encoding="utf-8"))
    server = spec["services"][0]
    return {"server_id": server["server_id"], "version": server["version"], "data_version": server["data_version"],
            "snapshot_hashes": {s["id"]: s["content_hash"] for s in spec["snapshots"]}}


def tools():
    plan = json.loads((PRACTICE / "ab_plan.json").read_text(encoding="utf-8"))
    return plan["candidate_specs"]["A"]["tools"]


def open_practice(cli, manifest):
    server = eng_docker.DockerServer(
        image=IMAGE,
        mounts=tuple(eng_docker.ReadOnlyMount(str(DATA / f), f"/data/{f}")
                     for f in ("deployments.json", "issues.json", "operations.json")),
        allowed_data_roots=(str(DATA),),
        expect_manifest=manifest,
    )
    setting = eng_docker.DockerStdioConfig({"github": server}, scope="eng-practice-test", docker=cli,
                                           timeout_sec=20)
    snapshot = {"mcp_servers": [{"name": "github", "transport": "stdio"}], "tools": tools()}
    return setting.open(snapshot, execution=execution())


def test_practice_manifest_match(image):
    with open_practice(image, expected()) as call_tool:
        rows = json.loads(call_tool("list_deployments", {}, 20))
    assert rows and all("run_id" in r for r in rows)


@pytest.mark.parametrize("change", [
    {"data_version": "it-ops-github-data-v9"},
    {"snapshot_hashes": {"deployments": "sha256:" + "0" * 64}},
])
def test_practice_manifest_mismatch(image, change):
    with pytest.raises(ToolEnvironmentError):
        with open_practice(image, {**expected(), **change}):
            pass
