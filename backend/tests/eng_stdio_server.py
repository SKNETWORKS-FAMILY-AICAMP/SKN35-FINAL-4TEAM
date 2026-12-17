"""① 외부 접근 없는 stdio 검증 서버. 제품 평가팩 서버가 아닙니다."""

import errno
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

config = json.loads(sys.argv[1])
if config.pop("grandchild", False):
    child = subprocess.Popen(
        [sys.executable, "-u", __file__, json.dumps(config)],
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if config.get("launcher_exit"):
        sys.exit(0)
    sys.exit(child.wait(timeout=60))
if config.get("pid_file"):
    Path(config["pid_file"]).write_text(str(os.getpid()), encoding="utf-8")
mode = config.get("mode", "ok")
tools = config["tools"]
time.sleep(config.get("eng_start_delay", 0))
initialized = False
calls = 0
for _ in range(100):
    line = sys.stdin.readline()
    if not line:
        break
    request = json.loads(line)
    method = request["method"]
    if method == "notifications/initialized":
        initialized = True
        continue
    if method == "initialize":
        if mode == "init_timeout":
            time.sleep(30)
        result = {
            "protocolVersion": config.get("protocol", "2025-11-25"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "eng-test", "version": "1"},
        }
    elif method == "resources/read":
        result = {"contents": [{"uri": request["params"]["uri"], "mimeType": "application/json",
                                "text": json.dumps(config.get("manifest", {}))}]}
    elif method == "tools/list":
        assert initialized
        if mode == "rpc_error_list":
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32601, "message": "nope"}}), flush=True)
            continue
        result = {"tools": tools}
        if config.get("paged"):  # 도구 하나씩 여러 페이지로
            at = int(request["params"].get("cursor", 0))
            result = {"tools": tools[at:at + 1]}
            if config["paged"] == "endless" or at + 1 < len(tools):
                result["nextCursor"] = str(at + 1)
            if config["paged"] in ("int", "repeat"):  # 규격 밖: 숫자 커서, 같은 커서 반복
                result["nextCursor"] = 1 if config["paged"] == "int" else "1"
    else:
        assert method == "tools/call" and initialized
        calls += 1
        if mode == "call_timeout":
            time.sleep(30)
        if mode == "exit":
            os._exit(12)
        if mode == "bad_json":
            print("invalid-json", flush=True)
            continue
        if mode == "empty":
            print("", flush=True)
            continue
        if mode == "stderr":
            sys.stderr.write("x" * 100000)
            sys.stderr.flush()
        result = {"content": [{"type": "text", "text": '[{"number":145},{"number":148}]'}]}
        if mode == "isolation_probe":
            network_errno, write_errno = 0, 0
            try:
                with socket.create_connection(("198.51.100.1", 80), timeout=0.2):
                    network_errno = 0
            except OSError as error:
                network_errno = error.errno
            try:
                with Path("/data/check.txt").open("a") as target:
                    target.write("unexpected")
            except OSError as error:
                write_errno = error.errno
            probe = {
                "network_errno": network_errno,
                "network_error": errno.errorcode.get(network_errno),
                "write_errno": write_errno,
                "write_error": errno.errorcode.get(write_errno),
                "data": Path("/data/check.txt").read_text(),
                "has_parent_secrets": any(key in os.environ for key in ("OPENAI_API_KEY", "DATABASE_URL")),
            }
            result = {"content": [{"type": "text", "text": json.dumps(probe)}]}
        if mode == "echo_argv":
            result = {"content": [{"type": "text", "text": json.dumps(sys.argv[2:])}]}
        if mode in ("server_ping", "server_sampling"):  # 응답 전에 서버가 클라이언트에 요청하고 그 답을 결과 글로 돌려줌
            ask = "ping" if mode == "server_ping" else "sampling/createMessage"
            print(json.dumps({"jsonrpc": "2.0", "id": "s-1", "method": ask, "params": {}}), flush=True)
            reply = json.loads(sys.stdin.readline())
            result = {"content": [{"type": "text", "text": json.dumps(reply, sort_keys=True)}]}
        if mode == "noisy":  # 규격 안: 응답 앞뒤로 알림이 많은 서버
            note = json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "x"}})
            print("\n".join([note] * 500), flush=True)
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
            print("\n".join([note] * 500), flush=True)
            continue
        if mode == "flood":  # 응답 없이 알림만 계속
            while True:
                print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}), flush=True)
        if mode in ("rpc_error", "bad_error", "error_and_result"):
            error = {"code": -32603, "message": "Authentication Failed: C:\\internal\\path\nline2"}
            reply = {"jsonrpc": "2.0", "id": request["id"], "error": error if mode != "bad_error" else "x"}
            if mode == "error_and_result":  # 규격 밖: result 와 error 를 함께
                reply["result"] = result
            print(json.dumps(reply), flush=True)
            continue
        if mode == "mixed":
            result = {"content": [{"type": "text", "text": "본문"}, {"type": "image", "data": "AA==", "mimeType": "image/png"},
                                  {"type": "resource", "resource": {"uri": "x:/1", "text": "첨부"}}]}
        if mode == "image_only":
            result = {"content": [{"type": "image", "data": "AA==", "mimeType": "image/png"}]}
        if mode in ("unknown_block", "resource_no_uri"):
            block = {"type": "typo"} if mode == "unknown_block" else {"type": "resource", "resource": {"text": "x"}}
            result = {"content": [{"type": "text", "text": "본문"}, block]}
        if mode == "echo_env_json":  # 서버가 키를 JSON 안에 다시 넣어 이스케이프된 경우
            result = {"content": [{"type": "text", "text": json.dumps({"k": os.environ.get("ENG_TEST_KEY", "")})}]}
        if mode == "echo_env":
            result = {"content": [{"type": "text", "text": "key=" + os.environ.get("ENG_TEST_KEY", "")}]}
        if mode == "bad_content":
            result = {"content": []}
        if mode == "tool_error" or (mode == "tool_error_once" and calls == 1):
            result = {"content": [{"type": "text", "text": "failed"}], "isError": True}
    response = {"jsonrpc": "2.0", "id": request["id"], "result": result}
    if method == "tools/call" and mode == "wrong_id":
        response["id"] += 1
    print(json.dumps(response), flush=True)
