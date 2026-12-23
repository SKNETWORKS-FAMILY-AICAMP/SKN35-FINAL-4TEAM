"""① 외부 CLI 격리 실행의 인자 검사 (Docker 없이). 실제 컨테이너 확인은 test_eng_agent_container_docker.py."""

import importlib
import socket
import sys
import threading
import time

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
container = importlib.import_module("slotagent.engine.eng_agent_container")
connect = importlib.import_module("eng_agent_connect")


def test_only_files_outside_the_repository_can_be_given(tmp_path):
    config = tmp_path / "agent.yaml"
    config.write_text("x", encoding="utf-8")
    assert container.check_files([config]) == {"agent.yaml": config.resolve()}
    secret = tmp_path / ".env"
    secret.write_text("x", encoding="utf-8")
    same_name = tmp_path / "other" / "agent.yaml"
    same_name.parent.mkdir()
    same_name.write_text("x", encoding="utf-8")
    for bad in ([ROOT / "packs/it_ops/v0.5-350-1218/pack.json"], [ROOT / "pyproject.toml"], [tmp_path], [secret],
                [tmp_path / ".." / tmp_path.name / ".env"], [config, same_name], [tmp_path / "none.yaml"]):
        with pytest.raises(ValueError):
            container.check_files(bad)


def test_command_hides_values_and_mounts_only_given_files(tmp_path, monkeypatch):
    config = tmp_path / "agent.yaml"
    config.write_text("x", encoding="utf-8")
    monkeypatch.setattr(container, "_docker", lambda *a, **k: "sha256:abc")
    monkeypatch.setattr(container, "_worker_container", lambda: None)   # 호스트에서 도는 워커
    box = container.AgentContainer("some/agent:1", 8080, [config])
    command, name = box.wrap(["agent", "run", "질문"], ["SLOTAGENT_MCP_TOKEN"], stdin=False)
    assert command[-3:] == ["sha256:abc", "run", "질문"]                      # 이름이 아니라 확인한 이미지로 실행
    assert command[command.index("--entrypoint") + 1] == "agent"
    assert command[command.index("SLOTAGENT_MCP_TOKEN") - 1] == "--env"       # 값 없이 이름만
    mounts = [command[i + 1] for i, arg in enumerate(command) if arg in ("--mount", "-v", "--volume")]
    assert mounts == [f"type=bind,src={config.resolve()},dst=/agent/agent.yaml,readonly"]
    assert "-i" not in command and "--read-only" in command and name in command
    assert box.evidence["image_id"] == "sha256:abc" and box.evidence["network"] == "gateway_only"


def test_container_worker_mounts_files_by_their_host_path():
    """AWS 워커는 컨테이너 안에서 호스트 Docker 를 씀: 붙인 폴더 안 파일만, 호스트 경로로."""
    worker = {"Mounts": [{"Type": "bind", "Source": "/home/ubuntu/final_test/slotagent_work", "Destination": "/work"},
                         {"Type": "bind", "Source": "/home/ubuntu/deep", "Destination": "/work/deep"},
                         {"Type": "volume", "Source": "/var/lib/docker/volumes/x", "Destination": "/data"}]}
    assert container._host_path("/work/agents/holmes.yaml", worker) == "/home/ubuntu/final_test/slotagent_work/agents/holmes.yaml"
    assert container._host_path("/work/deep/a.yaml", worker) == "/home/ubuntu/deep/a.yaml"   # 가장 깊은 것
    for outside in ("/tmp/a.yaml", "/data/a.yaml", "/workshop/a.yaml"):
        with pytest.raises(container.ContainerError):
            container._host_path(outside, worker)
    assert container._host_path("C:/x/a.yaml", None) == "C:/x/a.yaml"


def test_relay_waits_for_answers_slower_than_the_connect_timeout():
    """관문이 5초(연결 제한) 넘게 있다가 답해도 에이전트에 그대로 넘김 (12/22 실험 22 의 시간 초과 원인)."""
    gateway = socket.create_server(("127.0.0.1", 0))
    port = gateway.getsockname()[1]

    def answer():
        conn, _ = gateway.accept()
        with conn:
            conn.recv(100)
            time.sleep(6)
            conn.sendall("느린 답".encode())

    threading.Thread(target=answer, daemon=True).start()
    relay = container._Relay("127.0.0.2", port)
    try:
        with socket.create_connection(("127.0.0.2", port), 15) as agent:
            agent.sendall("질문".encode())
            assert agent.recv(100).decode() == "느린 답"
    finally:
        relay.close()
        gateway.close()


def test_container_cli_options_need_relay_and_refuse_shells(capsys):
    base = ["--local-dev", "--candidate", "a", "--task", "T-001", "--out", "x.jsonl"]
    for extra in (["--container-image", "some/agent:1"], ["--container-file", "a.yaml"]):
        with pytest.raises(SystemExit):
            connect.main([*base, *extra, "--", "agent"])
    assert "모델 중계" in capsys.readouterr().err
    with pytest.raises(ValueError, match="셸"):
        connect.push_args(["/bin/sh", "-c", "{prompt}"], "질문", "http://127.0.0.1:1/mcp", container=True)
    args, stdin = connect.push_args(["/app/agent", "{mcp_url}", "{prompt}"], "질문", "u", container=True)
    assert args == ["/app/agent", "u", "질문"] and stdin is None
    assert container.reserved_env("Docker_Host") and container.reserved_env("path")
    assert not container.reserved_env("OPENAI_API_BASE")
