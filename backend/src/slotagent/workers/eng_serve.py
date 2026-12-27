"""① 배포용 반복 워커. run_once·grade_once 를 계속 부르고, 할 일이 없으면 쉬고, 멈춤 신호에 끝냅니다.

실행 (backend 에서, DATABASE_URL·모델 API 키는 환경 변수):
  $env:PYTHONPATH = "src"; uv run python -m slotagent.workers.eng_serve --stdio servers.json [--worker-id w1] [--drain]

servers.json — 운영자가 신뢰한 MCP 서버 설정 (후보·모델에서 추정하지 않음):
  {"kind": "local", "servers": {"github": ["python", "-u", "server.py"]}, "timeout_sec": 20, "startup_timeout_sec": 60}
  {"kind": "local", "servers": {"github": {"command": ["python", "-u", "server.py"], "expect_manifest": {...}}}}
  {"kind": "local", "servers": {"github": {"url": "https://.../mcp", "headers": {"Authorization": "Bearer ${NAME}"}}}}
  {"kind": "docker", "scope": "demo", "servers": {"github": {"image": "...@sha256:...",
     "arguments": [], "mounts": [{"source": "D:/data", "target": "/data"}],
     "expect_manifest": {"version": "0.1.1", "data_version": "...", "snapshot_hashes": {...}}}}}
  startup_timeout_sec(기동 제한)를 안 적으면 timeout_sec 와 같습니다. local 은 둘 다 안 적으면 60초입니다.
  외부 MCP 는 기동이 20초를 넘기도 하니 timeout_sec 를 적을 때 같이 적으세요.
  expect_manifest(P-03 시작 전 검사)는 ② 연습 서버 매니페스트와 맞춰 보고, 안 맞으면 풀이를 시작하지 않습니다.
  서버 인자(local argv·docker arguments)의 "{task_code}" 는 풀이마다 DB 문항 코드(sa_tasks.code)로 바뀝니다.
  예: ② 파일럿 서버 "arguments": ["--task-code", "{task_code}"]. 모델·후보가 고르는 값이 아닙니다.

--agents agents.json 을 주면 외부 에이전트 후보(whole_agent, cli)도 이 PC 의 Docker 로 실행합니다(모양은 engine/eng_external.py).
맞는 설정이 없는 워커는 그 풀이를 잡지 않고 남겨 둡니다(할 일이 없을 때 한 번 알림).

기본은 풀이만 돌립니다. 다음 단계는 옵션으로 켭니다 (미구현·유료 처리를 기본값으로 돌리지 않음):
  --grade  ② 분류 함수(pack_classify.classify)로 채점. judge.settings 가 등록된 도메인이면 판정 모델을 부릅니다.
  --stats  ③ 분석·리포트(registry.HANDLERS). ③ 함수가 미구현이면 그 작업이 바로 failed 가 되니 구현 뒤에 켜세요.
작업 하나가 실패해도 run_once 가 이미 작업을 돌려준 뒤라, 기록만 하고 다음 작업으로 갑니다.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import socket
from functools import partial
from pathlib import Path
from threading import Event

from slotagent.common import db, queue
from slotagent.common.llm import ProviderModel
from slotagent.engine.eng_docker import DockerServer, DockerStdioConfig, ReadOnlyMount
from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.engine.loop import Dependencies
from slotagent.workers.eng_main import STATS_KINDS, grade_once, run_once, stats_once

log = logging.getLogger(__name__)
GRADE_PARALLEL = 4  # 워커 하나가 동시에 판정하는 풀이 수. 늘리면 모델 API 429 와 DB 연결 수(+1개씩)도 늡니다.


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


def _no_fixed_tool(name, args, timeout_sec):
    # 읽기 도구는 stdio 로만 연결합니다. 여기로 오면 설정이 빠진 것입니다.
    raise RuntimeError(f"stdio 설정에 없는 도구입니다: {name}")


def _step(label, fn) -> bool | None:
    """True = 처리함, False = 할 일 없음, None = 실패 (작업은 run_once·grade_once 가 이미 돌려줌)."""
    try:
        return fn()
    except Exception as exc:  # 원문에는 값이 섞일 수 있어 종류만 남깁니다.
        log.error("%s 작업 실패: %s", label, type(exc).__name__)
        return None


def serve(
    connect, worker_id, *, deps, stdio, classify=None, stats=None, idle_sec=2.0, stop: Event | None = None, drain=False, agents=None
):
    """stop 이 켜질 때까지 반복합니다. drain 이면 할 일이 없어지는 순간 끝냅니다. 처리한 작업 수를 돌려줍니다.

    classify 를 주면 채점, stats({"analyze": fn, "report": fn})를 주면 분석·리포트 작업도 같이 처리합니다.
    """
    stop = stop or Event()
    done, warned = 0, False
    while not stop.is_set():
        steps = [_step("풀이", lambda: run_once(connect, worker_id, deps=deps, stdio=stdio, agents=agents))]
        if classify is not None and not stop.is_set():
            steps.append(_step("채점", lambda: grade_once(connect, f"{worker_id}-grade", classify=classify, parallel=GRADE_PARALLEL)))
        if stats is not None and not stop.is_set():
            steps.append(_step("분석", lambda: stats_once(connect, f"{worker_id}-stats", handlers=stats)))
        done += steps.count(True)
        if True in steps:
            continue
        if not warned and None not in steps:
            waiting = _step("확인", lambda: _waiting(connect, agents))
            if warned := bool(waiting):
                log.warning("실행 설정(--agents)이 맞는 워커를 기다리는 외부 에이전트 풀이 %d개", waiting)
        if drain and None not in steps:
            break
        stop.wait(idle_sec)  # 할 일이 없거나 실패(DB 끊김 등)면 쉬었다가 다시 봅니다.
    return done


def _waiting(connect, agents) -> int:
    with connect() as conn:
        return queue.waiting_for_setup(conn, agents.hashes() if agents is not None else [])


def _classify():
    from slotagent.grading.pack_classify import classify  # ② 판정기·모델 어댑터는 켤 때만 불러옵니다

    return classify


def _stats():
    from slotagent.workers.registry import HANDLERS  # ③ 모듈은 켤 때만 불러옵니다

    return {k: HANDLERS[k] for k in STATS_KINDS}


def _agents(path):
    from slotagent.engine.eng_external import AgentSetups

    return AgentSetups.load(path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="slotagent.workers.eng_serve")
    parser.add_argument("--stdio", required=True, help="MCP 서버 설정 JSON 경로")
    parser.add_argument("--agents", help="외부 에이전트 실행 설정 JSON 경로")
    parser.add_argument("--worker-id", default=socket.gethostname())
    parser.add_argument("--idle-sec", type=float, default=2.0)
    parser.add_argument("--drain", action="store_true", help="할 일이 없으면 끝냄")
    parser.add_argument("--grade", action="store_true", help="② 분류 함수로 채점 작업도 처리")
    parser.add_argument("--stats", action="store_true", help="③ 분석·리포트 작업도 처리 (③ 구현 뒤)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())  # 진행 중 풀이는 끝까지 돌고 다음 작업부터 멈춥니다.
    done = serve(
        partial(db.connect, autocommit=True),
        args.worker_id,
        deps=Dependencies(ProviderModel(), _no_fixed_tool),
        stdio=load_stdio(args.stdio, allow_url=False),
        classify=_classify() if args.grade else None,
        stats=_stats() if args.stats else None,
        idle_sec=args.idle_sec,
        stop=stop,
        drain=args.drain,
        agents=_agents(args.agents) if args.agents else None,
    )
    log.info("워커 종료: 작업 %d건", done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
