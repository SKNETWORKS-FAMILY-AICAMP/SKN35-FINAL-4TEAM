"""① 외부 에이전트 CLI 를 저장소·평가팩이 안 보이는 컨테이너에서 실행합니다 (eng_agent_connect.py --container-image).

왜: 호스트에서 바로 띄우면 CLI 가 팩 파일(업무 자료·정답 조건)과 .env 를 읽을 수 있었습니다(12/19 확인).

    에이전트 ─(127.0.0.1:포트, 망 공유)─ 입구 ─(내부 망)─ 다리 ─ 호스트의 게이트웨이 포트 하나

- 파일: 호스트 폴더를 붙이지 않습니다. --container-file 로 준 파일만 /agent/<이름> 에 읽기 전용으로 보입니다.
- 네트워크: 게이트웨이(MCP·모델 중계)만 닿습니다. 인터넷과 호스트의 다른 포트는 막힙니다.
- 환경 변수: 연결 값과 --agent-env 만 넘깁니다. 호스트의 나머지 환경 변수는 안 보입니다.
- 입구가 127.0.0.1 로 듣기 때문에 주소와 게이트웨이의 Host 검사는 호스트 실행과 같습니다.
- 이미지 안에 든 파일은 검사하지 못합니다. 평가팩이 든 이미지를 쓰면 막을 수 없습니다.

Docker Desktop 기준입니다(host.docker.internal 이 호스트의 127.0.0.1 에 닿음).
워커가 컨테이너 안에서 호스트 Docker 소켓으로 돌 때(AWS)는 다리 컨테이너 대신 워커가 내부 망에 직접 붙고,
그 망 주소에서 자기 127.0.0.1 게이트웨이로 넘깁니다. 파일은 워커에 붙은 폴더의 호스트 경로로 바꿔 붙입니다.
"""

from __future__ import annotations

import functools
import json
import shutil
import socket
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path, PurePosixPath
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[4]
FORWARDER_IMAGE = "python@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b"
# 받은 연결을 정해 둔 주소 하나로만 넘깁니다. 목적지는 시작할 때 고정이라 에이전트가 바꿀 수 없습니다.
_FORWARD = """
import asyncio, sys
host, port, to_host, to_port = sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data); await writer.drain()
        writer.write_eof()
    except OSError:
        writer.close()
async def handle(reader, writer):
    try:
        up_reader, up_writer = await asyncio.open_connection(to_host, to_port)
    except OSError:
        writer.close(); return
    await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
    writer.close(); up_writer.close()
async def main():
    server = await asyncio.start_server(handle, host, port)
    print("ready", flush=True)
    await server.serve_forever()
asyncio.run(main())
"""
_LABEL = "slotagent.agent-port"   # 값 = 이 망이 붙은 관문의 포트
_OWNER = "slotagent.agent-owner"  # 값 = 만든 워커(호스트 이름). 같은 Docker 를 쓰는 다른 워커 컨테이너의 것은 안 지움
_HARDEN = ("--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pull", "never",
           "--user", "65534:65534")


class ContainerError(RuntimeError):
    """격리 환경을 만들지 못함. 호스트 실행으로 넘어가지 않고 멈춥니다."""


def _docker(*args: str, timeout: float = 60) -> str:
    executable = shutil.which("docker")
    if executable is None:
        raise ContainerError("docker 를 찾을 수 없습니다.")
    try:
        done = subprocess.run([executable, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ContainerError(f"docker {args[0]} 실행 실패: {type(exc).__name__}") from None
    if done.returncode != 0:
        raise ContainerError(f"docker {args[0]} 실패: {done.stderr.strip()[-400:]}")
    return done.stdout.strip()


def _listening(port: int) -> bool:
    """접속해 보는 대신 자리를 잡아 봄. Windows 는 닫힌 포트의 거절이 2초쯤 늦게 옴."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


@functools.cache
def _worker_container() -> dict | None:
    """워커가 컨테이너 안이면 자기 inspect 결과(호스트 Docker 소켓을 붙인 AWS 워커). 호스트에서 돌면 None."""
    if not Path("/.dockerenv").exists():
        return None
    return json.loads(_docker("inspect", socket.gethostname()))[0]


def _host_path(path: Path, worker: dict | None) -> str:
    """bind mount 경로는 호스트 Docker 가 읽으므로, 워커 안 경로를 워커에 붙은 폴더의 호스트 경로로 바꿉니다."""
    if worker is None:
        return str(path)
    inner = PurePosixPath(path)
    for mount in sorted(worker.get("Mounts", []), key=lambda m: -len(m["Destination"])):
        if mount.get("Type") == "bind" and inner.is_relative_to(mount["Destination"]):
            return str(PurePosixPath(mount["Source"]) / inner.relative_to(mount["Destination"]))
    raise ContainerError(f"컨테이너 워커에서는 호스트와 같이 붙인 폴더(예: /work)의 파일만 넣을 수 있습니다: {path}")


def _reclaim_orphans():
    """강제로 꺼진 실행이 남긴 컨테이너와 망을 지웁니다. 컨테이너가 있는 동안 관문은 늘 켜져 있으므로, 관문 포트가 닫힌 것만 남은 것입니다.
    shortcut: 그 포트를 다른 프로그램이 쓰고 있으면 다음번까지 남음. 워커 컨테이너를 새로 만들면(호스트 이름이 바뀜) 옛 것은 남음."""
    owner, worker = socket.gethostname(), _worker_container()
    for listing, remove in ((("ps", "-a"), ("rm", "-f")), (("network", "ls"), ("network", "rm"))):
        names = "{{.Names}}" if listing[0] == "ps" else "{{.Name}}"
        for line in _docker(*listing, "--filter", f"label={_LABEL}", "--filter", f"label={_OWNER}={owner}",
                            "--format", names + '\t{{.Label "' + _LABEL + '"}}').splitlines():
            name, _, port = line.partition("\t")
            if port.isdigit() and not _listening(int(port)):
                with suppress(ContainerError):   # 다른 실행이 먼저 지웠을 수 있음
                    if worker and listing[0] == "network":
                        with suppress(ContainerError):
                            _docker("network", "disconnect", "-f", name, worker["Id"])
                    _docker(*remove, name)


class _Relay:
    """컨테이너 워커용: 내부 망의 워커 주소 하나에서 듣고 127.0.0.1 관문으로만 넘깁니다(다리 컨테이너 대신)."""

    def __init__(self, host: str, port: int):
        self.port, self.server = port, socket.create_server((host, port))
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return   # close() 로 멈춤
            threading.Thread(target=self._pair, args=(client,), daemon=True).start()

    def _pair(self, client: socket.socket):
        try:
            upstream = socket.create_connection(("127.0.0.1", self.port), 5)
        except OSError:
            client.close()
            return
        upstream.settimeout(None)   # 5초는 연결에만. 남겨 두면 5초 넘게 걸리는 모델 답이 에이전트에 안 넘어감(12/22 실험 22)
        threading.Thread(target=self._pipe, args=(upstream, client), daemon=True).start()
        self._pipe(client, upstream)

    @staticmethod
    def _pipe(src: socket.socket, dst: socket.socket):
        try:
            while data := src.recv(65536):
                dst.sendall(data)
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            with suppress(OSError):
                dst.close()

    def close(self):
        self.server.close()


def check_files(files: list[Path]) -> dict[str, Path]:
    """컨테이너에 넣을 설정 파일. 저장소 안의 파일과 폴더는 거절합니다(팩·정답·.env)."""
    mounts = {}
    for given in files:
        path = Path(given).resolve()
        if not path.is_file():
            raise ValueError(f"파일이 아닙니다: {given}")
        if path.is_relative_to(ROOT) or path.name.lower().startswith(".env"):
            raise ValueError(f"저장소 안의 파일이나 .env 는 컨테이너에 넣을 수 없습니다: {given}")
        if "," in str(path):
            raise ValueError(f"경로에 쉼표가 있으면 넣을 수 없습니다: {given}")
        if path.name in mounts:
            raise ValueError(f"파일 이름이 겹칩니다: {path.name}")
        mounts[path.name] = path
    return mounts


class AgentContainer:
    """게이트웨이 하나에 붙는 격리 망. 에이전트 컨테이너는 시행마다 새로 만듭니다."""

    def __init__(self, image: str, port: int, files: list[Path] = ()):
        self.mounts, self.port = check_files(list(files)), port
        self.worker = _worker_container()
        self.sources = {name: _host_path(path, self.worker) for name, path in self.mounts.items()}
        self._relay: _Relay | None = None
        self.name = f"slotagent-agent-{uuid4().hex[:12]}"
        self._net, self._bridge, self._entry = (f"{self.name}-{part}" for part in ("net", "bridge", "entry"))
        self.image_id = _docker("image", "inspect", "--format", "{{.Id}}", image)   # 이름이 바뀌어도 같은 이미지로 실행
        self.evidence = {"kind": "container", "image": image, "image_id": self.image_id, "network": "gateway_only",
                         "files": sorted(self.mounts)}

    def __enter__(self):
        _reclaim_orphans()
        try:
            # isolated: 내부 망에서 Docker 호스트 주소로 나가는 길도 없앱니다.
            _docker("network", "create", "--internal", "--label", f"{_LABEL}={self.port}", "--label", f"{_OWNER}={socket.gethostname()}",
                    "--opt", "com.docker.network.bridge.gateway_mode_ipv4=isolated", self._net)
            if self.worker is None:
                self._forwarder(self._bridge, "bridge", "0.0.0.0", "host.docker.internal")
                _docker("network", "connect", self._net, self._bridge)
                target = self._bridge
            else:   # 워커가 이 망에 직접 붙음. 에이전트에게는 워커의 이 주소·관문 포트 하나만 열림
                _docker("network", "connect", self._net, self.worker["Id"])
                target = _docker("inspect", "--format", '{{(index .NetworkSettings.Networks "' + self._net + '").IPAddress}}',
                                 self.worker["Id"])
                self._relay = _Relay(target, self.port)
            self._forwarder(self._entry, self._net, "127.0.0.1", target)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self._relay:
            self._relay.close()
            self._relay = None
        steps = [("rm", "-f", self._entry, self._bridge)]
        if self.worker:
            steps.append(("network", "disconnect", "-f", self._net, self.worker["Id"]))
        for args in (*steps, ("network", "rm", self._net)):
            try:
                _docker(*args)
            except ContainerError:
                pass   # 시작하다 실패한 경우 일부만 있을 수 있음

    def _forwarder(self, name: str, network: str, host: str, target: str):
        _docker("run", "-d", "--name", name, "--label", f"{_LABEL}={self.port}", "--label", f"{_OWNER}={socket.gethostname()}", "--network", network, *_HARDEN, "--memory", "128m", "--pids-limit", "64",
                FORWARDER_IMAGE, "python", "-c", _FORWARD, host, str(self.port), target, str(self.port))
        deadline = time.monotonic() + 15
        while "ready" not in _docker("logs", name):
            if time.monotonic() > deadline:
                raise ContainerError("격리 망의 연결 통로가 시작되지 않았습니다.")
            time.sleep(0.1)

    def wrap(self, command: list[str], env_names: list[str], *, stdin: bool) -> tuple[list[str], str]:
        """docker run 명령과 컨테이너 이름. 값은 명령 인자에 안 쓰고 이름만 넘깁니다(토큰이 목록에 안 보이게)."""
        name = f"{self.name}-{uuid4().hex[:8]}"
        args = ["docker", "run", "--rm", "--name", name, "--label", f"{_LABEL}={self.port}", "--label", f"{_OWNER}={socket.gethostname()}", "--network", f"container:{self._entry}", *_HARDEN,
                "--memory", "4g", "--pids-limit", "512", "--workdir", "/work",
                "--tmpfs", "/work:rw,exec,nosuid,nodev,size=512m,mode=1777", "--tmpfs", "/tmp:rw,nosuid,nodev,size=512m",
                "--env", "HOME=/work"]
        if stdin:
            args.append("-i")
        for env_name in env_names:
            args += ["--env", env_name]
        for file_name, source in self.sources.items():
            args += ["--mount", f"type=bind,src={source},dst=/agent/{file_name},readonly"]
        args[0] = shutil.which("docker") or "docker"
        return [*args, "--entrypoint", command[0], self.image_id, *command[1:]], name

    @staticmethod
    def remove(name: str):
        """docker CLI 를 끝내도 컨테이너는 남으므로 시행이 끝나면 직접 지웁니다."""
        try:
            _docker("rm", "-f", name)
        except ContainerError:   # --rm 이 먼저 지우는 중이면 실패로 답함. 정말 남았을 때만 알림
            if _docker("ps", "-q", "--filter", f"name=^{name}$"):
                raise


def reserved_env(name: str) -> bool:
    """docker CLI 자신의 동작을 바꾸는 이름. 같은 환경으로 docker 를 부르므로 받지 않습니다."""
    upper = name.upper()
    return upper in {"PATH", "HOME", "USERPROFILE", "APPDATA", "PATHEXT", "SYSTEMROOT"} or upper.startswith("DOCKER_")
