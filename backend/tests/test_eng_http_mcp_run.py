"""① 워커·러너는 주소로 접속하는 MCP 서버를 받지 않습니다(② 12/18).

워커·러너는 우리 평가팩만 돌리고, 평가팩의 정답은 우리 연습 자료에 묶여 있습니다. 고객 주소 서버는 자료가
고정되지 않으므로 외부 평가의 고객 문항 파일(--pack)에서만 씁니다(test_eng_http_mcp·test_eng_stdio_pack).
12/17 의 워커·러너 완주 시험은 이 결정으로 거절 시험으로 바뀌었습니다.
"""

import json
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from slotagent import runner_execute
from slotagent.workers import eng_serve


def servers_file(tmp_path):
    path = tmp_path / "servers.json"
    path.write_text(json.dumps({"kind": "local", "timeout_sec": 5, "servers": {
        "github": {"url": "http://127.0.0.1:9/mcp", "headers": {"Authorization": "Bearer ${CUSTOMER_KEY}"}}}}),
        encoding="utf-8")
    return path


def test_worker_refuses_url_server(tmp_path):
    with pytest.raises(ValueError, match="--pack"):
        eng_serve.load_stdio(servers_file(tmp_path))


def test_runner_cli_refuses_url_server_before_contacting_platform(monkeypatch, tmp_path, capsys):
    pem = tmp_path / "runner.pem"
    pem.write_bytes(Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.setattr(sys, "argv", ["runner_execute", "--base-url", "http://127.0.0.1:9", "--private-key", str(pem),
                                      "--outbox", str(tmp_path / "out.json"), "--stdio", str(servers_file(tmp_path))])
    with pytest.raises(SystemExit) as exited:
        runner_execute.main()
    # 플랫폼에 접속하기 전(ConnectError 가 아니라 설정 검사)에 멈춤
    assert exited.value.code == 1 and "(ValueError)" in capsys.readouterr().err
    assert not (tmp_path / "out.json").exists()
