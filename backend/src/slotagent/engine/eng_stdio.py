"""① 로컬 검증용 조회 전용 MCP stdio 연결. Docker·팩 환경 검증은 별도 단계입니다.

명령은 신뢰한 호출자가 argv로 명시하며 스냅샷·모델 출력에서 명령을 만들지 않습니다.
MCP initialize/tools/list/tools/call 을 지원합니다. 모델에는 텍스트만 보여 주고 이미지 등은 빠졌다는 표시로 바꿉니다.
시작 전 검사(P-03): expect_manifest 가 있으면 resources/read 로 연습 서버 매니페스트를 읽어 버전·데이터 해시를 맞춰 봅니다.
stdio: https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
연결 자체의 재시도는 없고 실패한 세션은 다시 사용할 수 없습니다.
"""

from __future__ import annotations

import copy
import ctypes
import json
import logging
import math
import os
import re
import signal
import subprocess
import time
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from threading import Event, Lock, Thread

from jsonschema import Draft202012Validator

from slotagent.common import contracts
from slotagent.engine import fixed_tools
from slotagent.engine.eng_tool_check import comparable
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError, ToolExecutionError

log = logging.getLogger(__name__)

VERSION = "2025-11-25"
# 서버가 옛 버전으로 답하면 그 버전을 씁니다. 우리가 쓰는 세 요청의 모양은 네 버전이 같습니다.
VERSIONS = {VERSION, "2025-06-18", "2025-03-26", "2024-11-05"}
MAX_TOOL_PAGES = 50
MIN_SECRET = 8  # 이보다 짧은 값은 보통 글자와 겹쳐 가릴 수 없어 시작하지 않습니다.
MAX_MESSAGE = 1024 * 1024
TREE_WAIT_SEC = 2.0
LOCAL_STARTUP_SEC = 60.0  # 외부 MCP 는 첫 기동에 20초 넘게 걸리기도 함 (12/17 markitdown)
MANIFEST_URI = "slotagent://practice/manifest"  # ② 연습 서버가 내는 매니페스트 자원


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_uint64)
        for name in (
            "ReadOperationCount",
            "WriteOperationCount",
            "OtherOperationCount",
            "ReadTransferCount",
            "WriteTransferCount",
            "OtherTransferCount",
        )
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _JobAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", ctypes.c_uint32),
        ("TotalProcesses", ctypes.c_uint32),
        ("ActiveProcesses", ctypes.c_uint32),
        ("TotalTerminatedProcesses", ctypes.c_uint32),
    ]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ThreadID", ctypes.c_uint32),
        ("th32OwnerProcessID", ctypes.c_uint32),
        ("tpBasePri", ctypes.c_int32),
        ("tpDeltaPri", ctypes.c_int32),
        ("dwFlags", ctypes.c_uint32),
    ]


class _WindowsJob:
    """비상속·익명 Job. 등록 전 자식은 suspended라 손자를 만들 수 없습니다.

    Popen은 주 스레드 핸들을 닫으므로 문서화된 Toolhelp/OpenThread/ResumeThread를 씁니다.
    Popen 직후 등록 전 워커가 사망하면 정지된 자식이 남을 수 있는 틈은 남습니다.
    """

    def __init__(self):
        self.handle = None
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle, dword, boolean, pointer = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_void_p
        signatures = {
            "CreateJobObjectW": ([pointer, ctypes.c_wchar_p], handle),
            "SetInformationJobObject": ([handle, ctypes.c_int, pointer, dword], boolean),
            "AssignProcessToJobObject": ([handle, handle], boolean),
            "TerminateJobObject": ([handle, dword], boolean),
            "QueryInformationJobObject": ([handle, ctypes.c_int, pointer, dword, pointer], boolean),
            "CloseHandle": ([handle], boolean),
            "CreateToolhelp32Snapshot": ([dword, dword], handle),
            "Thread32First": ([handle, ctypes.POINTER(_ThreadEntry)], boolean),
            "Thread32Next": ([handle, ctypes.POINTER(_ThreadEntry)], boolean),
            "OpenThread": ([dword, boolean, dword], handle),
            "ResumeThread": ([handle], dword),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result
        self.handle = self._create()
        try:
            self._configure()
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _check(result):
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def _create(self):
        # NULL 보안 속성은 핸들 상속을 금지합니다. 워커 사망 시 마지막 핸들이 닫힙니다.
        return self._check(self.kernel.CreateJobObjectW(None, None))

    def _configure(self):
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        self._check(self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)))

    def assign(self, process):
        self._check(self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)))

    def resume(self, process):
        snapshot = self.kernel.CreateToolhelp32Snapshot(4, 0)  # TH32CS_SNAPTHREAD
        if snapshot == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            entry = _ThreadEntry()
            entry.dwSize = ctypes.sizeof(entry)
            found = self.kernel.Thread32First(snapshot, ctypes.byref(entry))
            for _ in range(65536):
                if not found:
                    raise OSError("정지한 자식의 주 스레드를 확인하지 못했습니다.")
                if entry.th32OwnerProcessID == process.pid:
                    thread = self._check(self.kernel.OpenThread(2, False, entry.th32ThreadID))
                    try:
                        if self.kernel.ResumeThread(thread) != 1:
                            raise OSError("정지한 자식의 주 스레드를 재개하지 못했습니다.")
                        return
                    finally:
                        self._check(self.kernel.CloseHandle(thread))
                found = self.kernel.Thread32Next(snapshot, ctypes.byref(entry))
            raise OSError("주 스레드 검색 상한을 넘었습니다.")
        finally:
            self._check(self.kernel.CloseHandle(snapshot))

    def terminate(self):
        self._check(self.kernel.TerminateJobObject(self.handle, 1))

    def active_processes(self):
        info = _JobAccounting()
        self._check(
            self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None)
        )
        return info.ActiveProcesses

    def close(self):
        if self.handle is not None:
            self._check(self.kernel.CloseHandle(self.handle))
            self.handle = None


TASK_CODE = "{task_code}"  # 운영 설정 인자 자리. 워커가 DB 문항 코드(sa_tasks.code)로 채웁니다.


def bind_task_code(argv, execution):
    """argv 의 {task_code} 인자를 현재 풀이의 문항 코드로 바꿉니다. 모델·후보가 준 값은 쓰지 않습니다."""
    if TASK_CODE not in argv:
        return tuple(argv)
    code = (execution or {}).get("task_code")
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", code):
        raise ValueError("문항별 서버 인자에 넣을 문항 코드가 없습니다.")
    return tuple(code if arg == TASK_CODE else arg for arg in argv)


def _duration(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("제한 시간은 유한한 양수여야 합니다.")
    return value


class StdioTools:
    """풀이 시도마다 새 인스턴스를 만들고 with 또는 finally에서 close합니다.

    start를 모델 호출 전에 수행합니다. 확인한 후보 도구만 호출할 수 있으며 서버의
    추가 도구는 모델에 노출하지 않습니다. 한 세션의 동시 호출은 오류로 거부합니다.
    """

    def __init__(
        self,
        command,
        tools,
        *,
        timeout_sec=5.0,
        startup_timeout_sec=None,
        cancelled: Callable[[], bool] = lambda: False,
        cancel_signals=(),
        expect_manifest=None,
        env=(),
        check=None,
        cwd=None,
    ):
        if expect_manifest is not None and (not isinstance(expect_manifest, dict) or not expect_manifest):
            raise ValueError("expect_manifest 는 비지 않은 객체여야 합니다.")
        self.expect_manifest = copy.deepcopy(expect_manifest)
        if (
            not isinstance(command, (list, tuple))
            or not command
            or any(not isinstance(arg, str) or not arg.strip() or "\0" in arg for arg in command)
        ):
            raise ValueError("신뢰한 실행 파일과 인자를 argv 목록으로 지정하세요.")
        if not isinstance(tools, list) or not tools:
            raise ValueError("검사할 후보 도구가 필요합니다.")
        origins = set()
        self.tools = {}
        for tool in copy.deepcopy(tools):
            contracts.validate("common", tool, part="tool_def")
            if tool["access"] != "read" or not tool["origin"].startswith("mcp:"):
                raise ValueError("MCP 조회 도구만 연결할 수 있습니다.")
            if tool["name"] in self.tools:
                raise ValueError("후보 도구 이름이 중복됐습니다.")
            Draft202012Validator.check_schema(tool["parameters"])
            self.tools[tool["name"]] = tool
            origins.add(tool["origin"])
        if len(origins) != 1:
            raise ValueError("한 세션에는 같은 MCP 서버의 도구만 지정하세요.")
        self.command = list(command)
        self.cwd = cwd
        self.timeout_sec = _duration(timeout_sec)
        self.startup_timeout_sec = _duration(timeout_sec if startup_timeout_sec is None else startup_timeout_sec)
        self.cancelled = cancelled
        self.cancel_signals = tuple(cancel_signals)
        if not callable(cancelled) or any(not callable(callback) for callback in self.cancel_signals):
            raise ValueError("취소 신호는 호출 가능한 함수여야 합니다.")
        # 제공자 키·DATABASE_URL 등 부모의 환경을 상속하지 않습니다. PATH 는 없으면 시작하다 죽는 서버가 있어 넘깁니다.
        self.environment = {
            key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if key in os.environ
        }
        self.environment["PYTHONUTF8"] = "1"
        self.env_names = _env_names(env)
        self.check = _check_spec(check)
        self.process = None
        self._job = None
        self._state = "new"
        self._sequence = 0
        self._lock = Lock()
        self._io = None
        self.request_sent = Event()
        self.secrets = None   # 화면에서 받은 접속 키. 있으면 env 이름을 이 서버의 환경 변수에서 찾지 않음

    @property
    def state(self):
        return self._state

    def _cancelled(self):
        return self.cancelled() or any(callback() for callback in self.cancel_signals)

    def _transition(self, target):
        allowed = {
            "new": {"starting", "closed"},
            "starting": {"ready", "broken", "closed"},
            "ready": {"broken", "closed"},
            "broken": {"closed"},
            "closed": set(),
        }
        if target not in allowed[self.state]:
            raise ValueError(f"허용되지 않은 stdio 상태 전이: {self.state} → {target}")
        self._state = target

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.close()
        except Exception as cleanup_error:
            if exc is None:
                raise
            exc.add_note(f"stdio 정리 실패: {type(cleanup_error).__name__}")

    def _launch(self):
        if os.name == "nt":
            self._job = _WindowsJob()
        self.process = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self.environment,
            cwd=self.cwd,
            shell=False,
            creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x4) if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
        if self._job is not None:
            self._job.assign(self.process)
            self._job.resume(self.process)

    def start(self):
        if not self._lock.acquire(blocking=False):
            raise ValueError("한 stdio 세션의 동시 요청은 지원하지 않습니다.")
        try:
            if self.state != "new":
                raise ValueError("새 세션만 시작할 수 있습니다.")
            self._transition("starting")
            try:
                deadline = time.monotonic() + self.startup_timeout_sec
                if self._cancelled():
                    raise RunCancelled("MCP 시작이 취소됐습니다.")
                source = os.environ if self.secrets is None else self.secrets
                missing = [key for key in self.env_names if not source.get(key)]
                if missing:
                    raise ToolEnvironmentError(detail=f"서버에 넘길 환경 변수가 없음: {', '.join(missing)}")
                if any(len(source[key]) < MIN_SECRET for key in self.env_names):
                    raise ToolEnvironmentError(detail=f"서버에 넘길 환경 변수 값이 {MIN_SECRET}자보다 짧음")
                self.environment.update({key: source[key] for key in self.env_names})
                self._launch()
                result = self._rpc(
                    "initialize",
                    {
                        "protocolVersion": VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "slotagent-local", "version": "0.1"},
                    },
                    deadline,
                )
                if (
                    not isinstance(result.get("protocolVersion"), str)
                    or result["protocolVersion"] not in VERSIONS
                    or not isinstance(result.get("capabilities"), dict)
                    or not isinstance(result["capabilities"].get("tools"), dict)
                    or not isinstance(result.get("serverInfo"), dict)
                ):
                    raise ToolEnvironmentError(detail="MCP 버전 또는 initialize 응답이 맞지 않음")
                listed, cursor, seen = [], None, set()
                for page in range(MAX_TOOL_PAGES):
                    inventory = self._rpc("tools/list", {"cursor": cursor} if page else {}, deadline, initialized=not page)
                    if not isinstance(inventory.get("tools"), list):
                        raise ToolEnvironmentError(detail="도구 목록 형식이 맞지 않음")
                    listed += inventory["tools"]
                    cursor = inventory.get("nextCursor")
                    if cursor is None:  # 칸이 없거나 null 이면 마지막 페이지
                        break
                    if not isinstance(cursor, str) or cursor in seen:
                        raise ToolEnvironmentError(detail="도구 목록의 nextCursor 가 문자열이 아니거나 반복됨")
                    seen.add(cursor)
                else:
                    raise ToolEnvironmentError(detail=f"도구 목록이 {MAX_TOOL_PAGES}페이지를 넘음")
                if not listed:
                    raise ToolEnvironmentError(detail="도구 목록이 비었음")
                actual = {}
                for entry in listed:
                    if (
                        not isinstance(entry, dict)
                        or not isinstance(entry.get("name"), str)
                        or entry["name"] in actual
                        or not isinstance(entry.get("inputSchema"), dict)
                    ):
                        raise ToolEnvironmentError(detail="도구 목록 형식이 맞지 않음")
                    actual[entry["name"]] = entry["inputSchema"]

                if any(
                    name not in actual or comparable(actual[name]) != comparable(tool["parameters"])
                    for name, tool in self.tools.items()
                ):
                    raise ToolEnvironmentError(detail="등록한 도구가 서버에 없거나 인자 스키마가 다름")
                if self.expect_manifest is not None:
                    self._check_manifest(deadline)
                if self.check is not None:
                    self._check_call({entry["name"]: entry for entry in listed}, deadline)
                self._transition("ready")
                self.request_sent.clear()
            except OSError:
                self._abort()
                failure = ToolEnvironmentError(detail="서버 프로세스를 시작하지 못함")
                _log_failure("시작", failure)
                raise failure from None
            except BaseException as exc:
                _log_failure("시작", exc)
                self._abort()
                raise
        finally:
            self._lock.release()

    def _check_manifest(self, deadline):
        """서버 매니페스트에서 기대한 칸이 모두 같아야 시작합니다. 안 맞으면 실행하지 않습니다."""
        read = self._rpc("resources/read", {"uri": MANIFEST_URI}, deadline)
        contents = read.get("contents")
        if not isinstance(contents, list) or len(contents) != 1 or not isinstance(contents[0], dict):
            raise ToolEnvironmentError(detail="매니페스트 형식이 맞지 않음")
        try:
            actual = json.loads(contents[0].get("text"))
        except (TypeError, ValueError):
            raise ToolEnvironmentError(detail="매니페스트 형식이 맞지 않음") from None
        if not isinstance(actual, dict) or any(k not in actual or actual[k] != v for k, v in self.expect_manifest.items()):
            raise ToolEnvironmentError(detail="서버 버전 또는 데이터 해시가 기대값과 다름")

    def _check_call(self, listed, deadline):
        """모델을 부르기 전에 조회 도구를 한 번 불러 키·권한을 확인합니다. 서버가 낸 글은 남기지 않습니다."""
        entry = listed.get(self.check["tool"])
        if entry is None:
            raise ToolEnvironmentError(detail="시작 확인에 쓸 도구가 서버에 없음")
        if (entry.get("annotations") or {}).get("readOnlyHint") is False:
            raise ToolEnvironmentError(detail="시작 확인에 쓸 도구를 서버가 조회 전용이 아니라고 밝힘")
        result = self._rpc("tools/call", {"name": self.check["tool"], "arguments": self.check["arguments"]}, deadline)
        content = result.get("content")
        if not isinstance(content, list):
            raise ToolEnvironmentError(detail="도구 응답 형식이 맞지 않음")
        text = "\n".join(_block_text(block)[0] for block in content)
        # 실패를 isError 없이 일반 글로 주는 서버도 있어 성공했을 때만 나오는 글을 찾습니다.
        if result.get("isError", False) is not False or self.check["expect"] not in text:
            raise ToolEnvironmentError(detail="시작 확인 호출이 기대한 응답을 주지 않음 (키·권한 확인 필요)")

    def __call__(self, name, arguments, timeout_sec):
        seconds = min(_duration(timeout_sec), self.timeout_sec)
        if not isinstance(name, str) or name not in self.tools or not isinstance(arguments, dict):
            raise ValueError("후보에 있는 도구와 객체 인자가 필요합니다.")
        if list(Draft202012Validator(self.tools[name]["parameters"]).iter_errors(arguments)):
            raise ValueError("도구 인자가 입력 스키마와 다릅니다.")
        if not self._lock.acquire(blocking=False):
            raise ValueError("한 stdio 세션의 동시 요청은 지원하지 않습니다.")
        try:
            if self.state != "ready":
                raise ValueError("시작 검사를 통과한 세션만 호출할 수 있습니다.")
            try:
                result = self._rpc("tools/call", {"name": name, "arguments": arguments}, time.monotonic() + seconds)
                content = result.get("content")
                is_error = result.get("isError", False)
                if not isinstance(is_error, bool) or not isinstance(content, list) or not content:
                    raise ToolEnvironmentError(detail="도구 응답 형식이 맞지 않음")
                parts = [_block_text(block) for block in content]
                text = self._mask("\n".join(text for text, _ in parts))
                if not text.strip():
                    raise ToolEnvironmentError(detail="빈 도구 응답")
                if is_error:
                    raise ToolExecutionError(text)
                if not any(seen for _, seen in parts):
                    # 모델이 볼 수 있는 내용이 없으면 정상 호출로 세지 않고 도구 오류로 남깁니다.
                    raise ToolExecutionError(text)
                return text
            except ToolExecutionError:
                raise
            except BaseException as exc:
                _log_failure("호출", exc)
                self._abort()
                raise
        finally:
            self._lock.release()

    def _mask(self, text):
        """서버가 키를 응답에 섞어도 모델·실행 기록에 남기지 않습니다.

        shortcut: 원문과 JSON 이스케이프 형태만 가림. base64 등 바뀐 값은 못 가리므로 서버는 신뢰한 로컬 프로세스여야 함.
        """
        forms = {}
        for key in self.env_names:
            value = self.environment[key]
            for form in (value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]):
                forms[form] = key
        for form in sorted(forms, key=len, reverse=True):  # 긴 값부터: 한 값이 다른 값을 품어도 다 가림
            text = text.replace(form, f"[{forms[form]} 가림]")
        return text

    def _rpc(self, method, params, deadline, *, initialized=False):
        self._sequence += 1
        request_id = self._sequence
        request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        payload = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
        if initialized:
            payload = b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n' + payload
        if len(payload) > MAX_MESSAGE:
            raise ValueError("MCP 요청 크기 상한을 넘었습니다.")
        done, output = Event(), []
        self.request_sent.clear()

        def exchange():
            try:
                self.process.stdin.write(payload)
                self.process.stdin.flush()
                self.request_sent.set()
                while True:  # 알림이 많은 정상 서버도 있어 개수로 끊지 않습니다. 제한 시간이 지나면 프로세스를 끝냅니다.
                    line = self.process.stdout.readline(MAX_MESSAGE + 1)
                    if not line:
                        raise EOFError
                    if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                        raise ToolEnvironmentError()
                    message = json.loads(line)
                    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
                        raise ToolEnvironmentError()
                    if "id" not in message and isinstance(message.get("method"), str):
                        continue
                    if "method" in message:
                        # 서버 → 클라이언트 요청: ping 만 받고, 밝히지 않은 기능(sampling 등)은 거절한 뒤 원래 응답을 기다립니다.
                        if (
                            not isinstance(message["method"], str)
                            or type(message["id"]) not in (int, str)
                            or "result" in message
                            or "error" in message
                        ):
                            raise ToolEnvironmentError()
                        reply = {"jsonrpc": "2.0", "id": message["id"]}
                        if message["method"] == "ping":
                            reply["result"] = {}
                        else:
                            reply["error"] = {"code": -32601, "message": "Method not found"}
                        encoded = (json.dumps(reply) + "\n").encode("utf-8")
                        if len(encoded) > MAX_MESSAGE:
                            raise ToolEnvironmentError()
                        self.process.stdin.write(encoded)
                        self.process.stdin.flush()
                        continue
                    if type(message.get("id")) is not int or message["id"] != request_id:
                        raise ToolEnvironmentError()
                    if "error" in message:
                        error = message["error"]
                        if (
                            "result" in message  # 규격: result 와 error 는 둘 중 하나만
                            or not isinstance(error, dict)
                            or type(error.get("code")) is not int
                            or not isinstance(error.get("message"), str)
                        ):
                            raise ToolEnvironmentError()
                        # 오류 코드로는 모델 탓인지 서버 탓인지 가릴 수 없어 예전처럼 환경 오류로 끝냅니다.
                        # 서버 메시지는 경로·내부 주소를 담을 수 있어 남기지 않고, 메서드와 코드만 남깁니다.
                        output.append(ToolEnvironmentError(detail=f"서버가 {method} 요청에 오류로 답함 (코드 {error['code']})"))
                        return
                    if not isinstance(message.get("result"), dict):
                        raise ToolEnvironmentError()
                    output.append(message["result"])
                    return
            except (OSError, EOFError):
                # 종료 코드는 정리 전에 읽어야 우리가 끝낸 것과 구분됩니다.
                try:
                    detail = f"서버 프로세스가 종료됨 (종료 코드 {self.process.wait(timeout=0.5)})"
                except subprocess.TimeoutExpired:
                    detail = "서버가 입출력을 닫음"
                output.append(ToolEnvironmentError(detail=detail))
            except Exception:
                # 외부 오류 원문은 키·경로 등을 담을 수 있어 모델·로그에 전달하지 않습니다.
                output.append(ToolEnvironmentError(detail="서버 메시지가 MCP 형식과 맞지 않음"))
            finally:
                done.set()

        self._io = Thread(target=exchange, name="eng-stdio", daemon=True)
        self._io.start()
        while True:
            if self._cancelled():
                raise RunCancelled("MCP 응답 대기가 취소됐습니다.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # MCP 초기화·호출 무응답은 풀이 자체의 시간 초과와 구분합니다.
                raise ToolEnvironmentError(reason="env_mcp_server_down", detail=f"제한 시간 안에 {method} 응답이 없음")
            if done.wait(min(remaining, 0.02)):
                if isinstance(output[0], Exception):
                    raise output[0]
                return output[0]

    def _abort(self):
        self._transition("broken")
        self.close()

    def _terminate_tree(self):
        if self._job is not None and self._job.handle is not None:
            self._job.terminate()
        if self.process is not None:
            if os.name != "nt":
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    # 이미 빈 그룹은 정리가 끝난 상태이며 뒤의 확인 단계도 수행합니다.
                    return
            elif self.process.poll() is None:
                # Job 등록 실패로 아직 Job 밖에 있는 suspended 자식도 반드시 종료합니다.
                self.process.kill()

    def _verify_tree_stopped(self):
        deadline = time.monotonic() + TREE_WAIT_SEC
        if self.process is not None:
            self.process.wait(timeout=TREE_WAIT_SEC)
        if self._job is not None and self._job.handle is not None:
            while self._job.active_processes():
                if time.monotonic() >= deadline:
                    raise RuntimeError("Job 안의 프로세스가 종료되지 않았습니다.")
                time.sleep(0.01)

    def close(self):
        if self.state == "closed":
            return
        errors = []

        def attempt(action):
            try:
                action()
            except Exception as exc:
                errors.append(exc)

        try:
            attempt(self._terminate_tree)
            # 한 정리 단계가 실패해도 Job 핸들은 반드시 닫고 프로세스 종료 확인을 시도합니다.
            attempt(self._verify_tree_stopped)
            if self._job is not None:
                attempt(self._job.close)
            if self.process is not None:
                attempt(lambda: self.process.wait(timeout=TREE_WAIT_SEC))
            if self._io is not None:
                attempt(lambda: self._io.join(timeout=0.5))
                alive = self._io.is_alive()
                if alive:
                    errors.append(RuntimeError("stdio IO 스레드를 정리하지 못했습니다."))
            else:
                alive = False
            # 살아 있는 스레드가 잡은 파이프 lock을 기다리며 무한 정지하지 않습니다.
            if self.process is not None and not alive:
                attempt(self.process.stdin.close)
                attempt(self.process.stdout.close)
        finally:
            self._transition("closed")
        if errors:
            failure = RuntimeError("stdio 트리 정리에 실패했습니다.")
            for error in errors:
                failure.add_note(type(error).__name__)
            raise failure from errors[0]


def _env_names(names):
    """서버에 넘길 환경 변수의 이름만 받습니다. 값은 설정 파일·명령에 적지 않습니다."""
    if not isinstance(names, (list, tuple)) or any(
        not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) for key in names
    ):
        raise ValueError("env 는 환경 변수 이름의 목록이어야 합니다.")
    return tuple(names)


def _block_text(block):
    """(모델에 보여 줄 글, 모델이 본 내용인지). 못 보여 주는 내용은 빠졌다는 사실을 기록에 남깁니다.

    MCP 규격의 다섯 종류만 받고, 모르는 종류나 필수 칸이 빠진 블록은 형식 오류로 닫습니다.
    """
    kind = block.get("type") if isinstance(block, dict) else None
    resource = block.get("resource") if isinstance(block, dict) else None
    if kind == "text" and isinstance(block.get("text"), str):
        return block["text"], True
    if kind == "resource" and isinstance(resource, dict) and isinstance(resource.get("uri"), str):
        if isinstance(resource.get("text"), str):
            return resource["text"], True
        if isinstance(resource.get("blob"), str):
            return "[텍스트가 아닌 응답(resource)은 모델에 전달되지 않았습니다]", False
    if kind in ("image", "audio") and isinstance(block.get("data"), str) and isinstance(block.get("mimeType"), str):
        return f"[텍스트가 아닌 응답({kind})은 모델에 전달되지 않았습니다]", False
    if kind == "resource_link" and isinstance(block.get("uri"), str) and isinstance(block.get("name"), str):
        return "[텍스트가 아닌 응답(resource_link)은 모델에 전달되지 않았습니다]", False
    raise ToolEnvironmentError(detail="도구 응답 형식이 맞지 않음")


def _log_failure(stage, exc):
    """계약의 실패 사유는 하나(env_mcp_server_down)라 원인은 로그로만 구분합니다. 서버가 낸 글은 남기지 않습니다."""
    if isinstance(exc, ToolEnvironmentError):
        log.warning("MCP %s 실패: %s", stage, exc.detail or exc.reason)


def _check_spec(check):
    if check is None:
        return None
    if (
        not isinstance(check, dict)
        or set(check) != {"tool", "arguments", "expect"}
        or not isinstance(check["arguments"], dict)
        or any(not isinstance(check[key], str) or not check[key].strip() for key in ("tool", "expect"))
    ):
        raise ValueError("check 는 tool(이름)·arguments(객체)·expect(성공했을 때만 나오는 글)가 필요합니다.")
    return copy.deepcopy(check)


class LocalStdioConfig:
    """운영자가 신뢰한 로컬 명령이나 서버 주소만 등록합니다. 후보/모델에서 추정하지 않습니다.

    워커는 풀이 시작 검사 뒤 open을 호출하며, 각 attempt에 새 세션을 만듭니다.
    서버 값은 argv 목록, 또는 {"command": argv, "expect_manifest": {...}, "env": [...], "check": {...}} 입니다(뒤 세 칸 중 하나 이상).
    이미 떠 있는 서버는 {"url": "https://...", "headers": {"Authorization": "Bearer ${환경변수이름}"}} 로 적습니다(headers 와
    expect_manifest·check 는 선택). 키는 파일에 적지 않습니다. 서버 상태는 풀이마다 새로 시작하지 않습니다(eng_http_mcp).
    expect_manifest 는 Docker 없이 여는 러너도 시작 전 검사(P-03)로 서버 버전·데이터 해시를 맞춰 보게 합니다.
    env 는 서버에 넘길 환경 변수의 이름입니다(API 키 등). 값은 이 PC 의 환경 변수에서 읽습니다.
    check 는 풀이마다 모델을 부르기 전에 한 번 하는 조회 호출입니다: {"tool", "arguments", "expect"}.
    expect 는 성공했을 때만 나오는 글이어야 합니다. 운영자가 조회 도구인지 확인하고 적습니다.
    """

    def __init__(self, commands, *, timeout_sec=None, startup_timeout_sec=None, working_dirs=None):
        if not isinstance(commands, dict) or not commands:
            raise ValueError("서버 이름별 신뢰한 argv 설정이 필요합니다.")
        self.commands, self.manifests, self.env, self.checks, self.headers = {}, {}, {}, {}, {}
        self.working_dirs = dict(working_dirs or {})
        for name, command in commands.items():
            manifest, env, check = None, (), None
            if isinstance(command, dict) and "url" in command:
                from slotagent.engine.eng_http_mcp import check_spec  # 순환 import 방지

                if not set(command) <= {"url", "headers", "expect_manifest", "check"}:
                    raise ValueError("주소로 접속하는 서버에는 url·headers·expect_manifest·check 만 적습니다.")
                headers = command.get("headers", {})
                check_spec(command["url"], headers)
                self.headers[name] = dict(headers)
                command = {"command": [command["url"]], "env": (),
                           **{key: command[key] for key in ("expect_manifest", "check") if key in command}}
            if isinstance(command, dict):
                extra = set(command) - {"command"}
                if "command" not in command or not extra or not extra <= {"expect_manifest", "env", "check"}:
                    raise ValueError("서버 설정은 command 와 expect_manifest·env·check 중 하나 이상이 필요합니다.")
                env = _env_names(command.get("env", ()))
                if "expect_manifest" in command:
                    manifest = command["expect_manifest"]
                    if not isinstance(manifest, dict) or not manifest:
                        raise ValueError("expect_manifest 는 비지 않은 객체여야 합니다.")
                if "check" in command:
                    if command["check"] is None:
                        raise ValueError("check 를 적었으면 비울 수 없습니다.")
                    check = _check_spec(command["check"])
                command = command["command"]
            if not isinstance(name, str) or not name or not isinstance(command, (list, tuple)) or not command:
                raise ValueError("서버 이름과 argv 목록이 필요합니다.")
            if any(not isinstance(arg, str) or not arg.strip() or "\0" in arg for arg in command):
                raise ValueError("실행 파일과 인자는 비어 있지 않은 문자열이어야 합니다.")
            self.commands[name] = tuple(command)
            self.manifests[name] = copy.deepcopy(manifest)
            self.env[name] = env
            self.checks[name] = check
        # timeout_sec 만 적으면 기동 제한도 그 값을 따르고(기존 동작), 둘 다 안 적으면 기동만 넉넉히 둡니다.
        if startup_timeout_sec is None:
            startup_timeout_sec = LOCAL_STARTUP_SEC if timeout_sec is None else timeout_sec
        self.timeout_sec = _duration(5.0 if timeout_sec is None else timeout_sec)
        self.startup_timeout_sec = _duration(startup_timeout_sec)

    def _http(self, name, tools, options):
        from slotagent.engine.eng_http_mcp import HttpTools  # 순환 import 방지

        return HttpTools(self.commands[name][0], self.headers[name], tools, **options)

    @contextmanager
    def open(self, snapshot, *, cancel_signals=(), execution=None):
        grouped = {}
        declared = {server["name"]: server for server in snapshot["mcp_servers"]}
        for tool in snapshot["tools"]:
            if tool["access"] != "read" or fixed_tools.is_fixed_read(tool):
                continue  # 쓰기는 write_proxy, 자체 조회 도구는 실행 코어의 고정 응답이 처리합니다.
            if not tool["origin"].startswith("mcp:"):
                raise NotImplementedError("로컬 stdio 연결은 MCP·자체 조회 도구만 지원합니다.")
            name = tool["origin"][4:]
            transport = "http" if name in self.headers else "stdio"
            if name not in self.commands or name not in declared or declared[name].get("transport", "stdio") != transport:
                raise ValueError("후보 MCP 서버에 맞는 신뢰한 stdio 명령이나 주소가 없습니다.")
            grouped.setdefault(name, []).append(tool)
        if not grouped and not any(fixed_tools.is_fixed_read(t) for t in snapshot["tools"]):
            raise ValueError("연결할 조회 도구가 없습니다.")
        with ExitStack() as stack:
            routes = {}
            for name, tools in grouped.items():
                options = {
                    "timeout_sec": self.timeout_sec,
                    "startup_timeout_sec": self.startup_timeout_sec,
                    "cancel_signals": cancel_signals,
                    "expect_manifest": self.manifests[name],
                    "check": self.checks[name],
                }
                if name in self.headers:
                    client = self._http(name, tools, options)
                else:
                    argv = bind_task_code(self.commands[name], execution)
                    if name in self.working_dirs:
                        options["cwd"] = self.working_dirs[name]
                    client = StdioTools(argv, tools, env=self.env[name], **options)
                client = stack.enter_context(client)
                routes.update((tool["name"], client) for tool in tools)

            def call_tool(name, arguments, timeout_sec):
                if name not in routes:
                    raise ValueError("이 풀이에 연결하지 않은 도구입니다.")
                return routes[name](name, arguments, timeout_sec)

            yield call_tool
