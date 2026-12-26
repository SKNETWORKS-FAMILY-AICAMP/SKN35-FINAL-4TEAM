"""① 외부 에이전트 후보(config_snapshot.whole_agent, run_by=cli) 풀이 하나를 워커에서 실행합니다.

격리 컨테이너 + 모델 중계 + 관문을 모두 쓰는 후보만 받습니다. 그래야 관문 밖에서 자료를 보지 못해 보통 풀이와 같은 채점을 쓸 수 있습니다.
(관문 밖을 못 본 시행의 보류 규칙은 로컬 실행(eng_agent_connect.py)에만 있고 DB 채점에는 없음)

실행 명령과 설정 파일은 DB 에 없고 해시(setup_hash)만 있습니다. 워커 PC 의 파일(--agents agents.json)에서 같은 해시를 찾아 실행하고,
없거나 내용이 바뀌었으면 실행하지 않습니다.

  {"agents": [{"command": ["/docker-agent", "run", "/agent/single.yaml", "{prompt}"],
               "env": {"OPENAI_API_BASE": "{model_url}"}, "files": ["D:/agents/single.yaml"], "upstream": "https://..."}]}

  env       에이전트가 쓰는 이름에 연결 값({mcp_url} {mcp_token} {model_url} {model_root} {model_key})을 넣음. 고정 값은 해시에 안 들어가
            적을 수 없음(명령이나 설정 파일에 적을 것)
  upstream  모델 업체 주소. 없으면 업체마다 정한 주소. 해시에는 안 들어감. 업체가 여럿이면 {"openai": "https://...", ...}
  strict_tools  true 면 관문이 도구를 OpenAI strict 모양으로 보여 줌(eng_strict_tools). Responses API 로 strict 를 강제하는
            에이전트(Docker Agent + OpenAI 모델)용. true 일 때만 setup_hash 에 들어가고, 풀이 기록에 strict_tools 가 남음.
            shortcut: 실행 설정(워커 PC)에 둠. 팀이 실험마다 값 하나로 두기로 정하면 그쪽으로 옮김(12/21).
  text_answer   true 면 제출 도구를 안 부르고 정상으로 끝났을 때 표준 출력의 JSON 객체 하나를 답으로 받음(문장은 미제출).
            문항 끝에 안내 한 줄이 붙어 조건이 달라지므로, 비교할 외부 에이전트는 모두 켜거나 모두 끌 것.
            true 일 때만 setup_hash 에 들어가고, 풀이 기록에 gateway.text_answer 가 남음.
  등록할 setup_hash 보기: python -m slotagent.engine.eng_external agents.json

모델은 여러 개여도 됩니다. 역할 구조(순차·분배·동시 실행·토론)는 묻지 않고, 단계 한도(max_steps = 모델 호출 + 도구 호출, 우리 엔진과
같음)는 모든 역할이 같이 씁니다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sys
from contextlib import suppress
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import DEEPSEEK_BASE_URL, GEMINI_BASE_URL, KEY_NAMES, Price
from slotagent.engine import fixed_tools
from slotagent.engine.eng_agent_container import AgentContainer, check_files, reserved_env
from slotagent.engine.eng_agent_push import end_reason, launch, local_gateway, push_args
from slotagent.engine.eng_gateway import TrialKey
from slotagent.engine.eng_image_check import check_image
from slotagent.engine.eng_model_relay import ModelRelay, Route, outside_tools
from slotagent.engine.eng_stdio_pack import StdioPack
from slotagent.engine.write_proxy import SUBMIT

_UPSTREAM = {"openai": "https://api.openai.com/v1", "anthropic": "https://api.anthropic.com/v1",
             "deepseek": DEEPSEEK_BASE_URL, "google": GEMINI_BASE_URL.rstrip("/")}
_SWITCHES = ("strict_tools", "text_answer")
_MARKS = re.compile(r"(?:\{(?:mcp|model)_[a-z0-9_]+\})+")


class AgentSetups:
    """워커 PC 에 있는 실행 방법. 이미지 검사 결과는 (이미지, 설정)이 같으면 다시 쓰고, 컨테이너 망은 풀이마다 새로 만듭니다."""

    def __init__(self, agents: list[dict]):
        if not isinstance(agents, list) or not agents:
            raise ValueError("agents 목록이 필요합니다.")
        for item in agents:
            if not isinstance(item, dict) or not {"command"} <= set(item) <= {"command", "env", "files", "upstream", *_SWITCHES}:
                raise ValueError(f"에이전트마다 command 와 선택 칸 env·files·upstream·{'·'.join(_SWITCHES)} 만 적습니다.")
            for name in _SWITCHES:
                if not isinstance(item.get(name, False), bool):
                    raise ValueError(f"{name} 는 true 나 false 입니다.")
            push_args(item["command"], "질문", "http://127.0.0.1/mcp", container=True)
            for name, value in item.get("env", {}).items():
                if reserved_env(name) or not _MARKS.fullmatch(value):
                    raise ValueError(f"환경 변수 {name}: 연결 값 자리 표시만 넣을 수 있습니다. 고정 값은 명령이나 설정 파일에 적으세요.")
            upstream = item.get("upstream", {})
            if isinstance(upstream, dict) and not set(upstream) <= set(_UPSTREAM):
                raise ValueError(f"upstream 의 업체 이름은 {', '.join(_UPSTREAM)} 중에서 적습니다.")
            if not all(isinstance(url, str) and url.startswith("https://")
                       for url in (upstream.values() if isinstance(upstream, dict) else [upstream])):
                raise ValueError("모델 업체 주소는 https 여야 합니다.")
            check_files([Path(p) for p in item.get("files", [])])
        self.agents, self._leaks = agents, {}

    @classmethod
    def load(cls, path: str | Path) -> AgentSetups:
        return cls(json.loads(Path(path).read_text(encoding="utf-8"))["agents"])

    @staticmethod
    def hash_of(item: dict) -> str:
        """component_spec.whole_agent.setup_hash. 파일은 지금 내용으로 계산합니다."""
        files = check_files([Path(p) for p in item.get("files", [])])
        return canonical_hash({"command": item["command"], "env": sorted(item.get("env", {})),
                               "files": {name: "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                                         for name, path in files.items()},
                               **{name: True for name in _SWITCHES if item.get(name)}})   # false 는 전과 같은 해시

    def find(self, setup_hash: str) -> dict:
        found = next((a for a in self.agents if self.hash_of(a) == setup_hash), None)
        if found is None:
            raise ValueError("등록한 setup_hash 와 같은 실행 설정이 이 워커에 없습니다. 명령이나 설정 파일이 바뀌었는지 확인하세요.")
        return found

    def hashes(self) -> list[str]:
        """지금 실행할 수 있는 setup_hash. 파일이 없어진 설정은 뺍니다."""
        found = []
        for item in self.agents:
            with suppress(ValueError, OSError):
                found.append(self.hash_of(item))
        return found

    def leak_check(self, image: str, setup_hash: str, files: list[Path]) -> dict:
        key = image, setup_hash
        if key not in self._leaks:
            self._leaks[key] = check_image(image, files)
        return self._leaks[key]


def check_runnable(agent: dict) -> list[dict]:
    """whole_agent(cli) 에서 실행에 쓸 모델들 [{provider, name}]. 지금 실행할 수 없는 조건이면 거절합니다."""
    if agent["image_digest"] is None or agent["network"] != "sealed" or agent["model_access"] != "relay":
        raise ValueError("외부 에이전트는 격리 컨테이너(sealed)와 모델 중계(relay)를 쓰는 후보만 실행합니다.")
    names = [m["name"] for m in agent["models"]]
    if not names or len(set(names)) != len(names):   # 중계와 가격표가 모델 이름으로 찾음
        raise ValueError("외부 에이전트 후보에는 이름이 서로 다른 모델이 하나 이상 있어야 합니다.")
    return agent["models"]


def _routes(models: list[dict], upstream: str | dict | None, prices: dict[str, Price]) -> dict[str, Route]:
    if isinstance(upstream, str):
        if len({m["provider"] for m in models}) > 1:
            raise ValueError("모델 업체가 여럿이면 upstream 을 업체마다 적어야 합니다.")
        upstream = {models[0]["provider"]: upstream}
    routes = {}
    for model in models:
        key = os.environ.get(KEY_NAMES[model["provider"]])
        if not key:
            raise ValueError(f"{KEY_NAMES[model['provider']]} 가 없습니다.")
        routes[model["name"]] = Route((upstream or {}).get(model["provider"]) or _UPSTREAM[model["provider"]], key, prices[model["name"]])
    return routes


class _TrialPack:
    """관문이 읽는 평가팩 모양. 문항은 DB 행, 자료는 워커가 연 연습 서버입니다."""

    environment, sha256 = "worker", ""
    same_builtins = True   # 쓰기 도구가 없어도 우리 실행 루프처럼 사용자 확인 도구를 보여 줌
    _reply = staticmethod(StdioPack._reply)

    def __init__(self, snap: dict, row: dict, call_tool):
        self.tools, self._call_tool = snap["tools"], call_tool
        self.clarify_invalid_calls = bool(snap["runtime"].get("clarify_invalid_calls"))   # 틀린 호출에 주는 글을 우리 루프와 같게
        self._fixed = {t["name"]: t for t in self.tools if fixed_tools.is_fixed_read(t)}
        self._validators = {t["name"]: Draft202012Validator(t["parameters"]) for t in self.tools}
        self._task = {"code": row["task_code"], "template": "", "prompt": row["prompt"],
                      "confirmation": row["confirmation"], "write_scenario": row["write_scenario"]}
        self.scopes = {"": "in_scope"}   # 범위는 실행 전에 정해 DB 에 있음(P-01)

    def task(self, code: str) -> dict:
        return self._task

    def connect(self, code: str, cancelled):
        return None, self._call_tool

    def disconnect(self, data):
        pass

    async def call(self, data, name: str, args: dict, seconds: float):
        if name in self._fixed and next(self._validators[name].iter_errors(args), None) is None:
            text = fixed_tools.match(self._fixed[name], args)
            return self._reply(text, None) if text is not None else self._reply(fixed_tools.no_match(), "tool_error")
        return await StdioPack.call(self, data, name, args, seconds)


def _storable(value):
    """모델이 낸 글을 DB(text·jsonb)에 넣을 수 있게. NUL 과 짝 없는 대리 문자만 바꿉니다."""
    return value.replace("\0", "\ufffd").encode("utf-8", "replace").decode("utf-8") if isinstance(value, str) else value


def _known(call: dict) -> bool:
    return type(call.get("in_tokens")) is int and type(call.get("out_tokens")) is int


def _billed_unknown(call: dict) -> bool:
    """과금됐을 수 있는데 사용량을 모르는 호출. 업체가 오류로 답한 호출은 과금되지 않음."""
    return not _known(call) and (call["status"] or 0) < 400


def _reserve(calls: list[dict], prices: dict[str, Price]) -> Decimal:
    """사용량을 모르는 호출을 넉넉하게 잡은 금액. 예산 확인에만 쓰고 비용으로 저장하지 않습니다.
    입력은 2바이트를 1토큰으로, 출력은 요청한 상한(없으면 8,000토큰)을 다 쓴 것으로 봅니다."""
    return sum((prices[c["requested_model"]].calculate(c["request_bytes"] // 2, c["max_output"] or 8000)
                for c in calls if _billed_unknown(c)), Decimal(0))


def _llm_span(trial, call: dict, price: Price) -> dict:
    fields = {"output": _storable(call.get("text") or "")}
    attributes = {"model.source": "relay", "relay.status": call["status"], "relay.complete": bool(call.get("complete")),
                  **({"relay.overlaps": call["overlaps"]} if call.get("overlaps") else {}),   # 동시에 실행된 다른 호출
                  **({"model.resolved": _storable(call["model"])} if call.get("model") else {}),
                  **({"agent.role": call["role"], "agent.role_source": "credential"} if call.get("role") else {}),
                  "tool_calls": [{"id": f"{call['call']}-{n}", "type": "function",
                                  "function": {"name": _storable(c["name"]), "arguments": _storable(c["arguments"])}}
                                 for n, c in enumerate(call.get("tool_calls", []))]}
    if _known(call):
        cost = price.calculate(call["in_tokens"], call["out_tokens"])
        trial.recorder.cost += cost
        fields |= {"in_tokens": call["in_tokens"], "out_tokens": call["out_tokens"]}
        attributes["cost_krw"] = str(cost)
    if call.get("error") or (call["status"] or 0) >= 400:
        fields["error"] = "model_call_failed"
    return trial.recorder.add("llm", call["requested_model"], datetime.fromisoformat(call["started_at"]), call["duration_sec"],
                              **fields, attributes=attributes)


def _graph(agent: dict, calls: list[dict]) -> dict:
    """등록한 연결(whole_agent.edges)과 실제 모델 호출 순서의 차이. 진단용이라 판정에 안 씀.

    역할은 접속 키로 알므로 모델을 부르지 않는 코드 단계와 분기 조건은 보이지 않습니다. 같은 역할이 이어 부른 호출은 한 번으로 묶습니다.
    호출이 겹쳤으면 순서를 단정할 수 없어 order_verified=false 이고 undeclared 를 비웁니다."""
    names, edges = [r["name"] for r in agent["roles"]], {(e["from"], e["to"]) for e in agent["edges"]}
    path = []
    for call in calls:
        if (role := call.get("role")) and (not path or path[-1] != role):
            path.append(role)
    unlabelled = sum(not c.get("role") for c in calls)
    ordered = bool(path) and not unlabelled and not any(c.get("overlaps") for c in calls)
    steps = [("", path[0]), *zip(path, path[1:], strict=False)] if ordered else []
    return {"path": path, "order_verified": ordered, "unlabelled_calls": unlabelled,
            "undeclared": [list(s) for s in dict.fromkeys(steps) if s not in edges and s != ("", names[0])]}


def run_external(snap: dict, row: dict, call_tool, setups: AgentSetups, prices: dict[str, Price], *,
                 cancelled, before_model_call, on_model_span, earlier: Decimal = Decimal(0)) -> tuple[dict, dict]:
    """(trace, sa_trials 에 더 적을 값). prices 는 {모델 이름: 가격}. 콜백은 모두 이 스레드에서 부르므로 워커의 DB 연결을 그대로 써도 됩니다."""
    agent = snap["whole_agent"]
    models = check_runnable(agent)
    setup = setups.find(agent["setup_hash"])
    files = [Path(p) for p in setup.get("files", [])]
    routes = _routes(models, setup.get("upstream"), prices)
    leak = setups.leak_check(agent["image_digest"], agent["setup_hash"], files)
    record = {"agent_version": agent["agent"]["version"], "confirmed_by": "sa_candidates.confirmed_by"}
    handoff, memo = agent.get("handoff_tools"), agent.get("memo_tools")
    failure: list[BaseException] = []

    def stopped_by(work) -> bool:
        """서버 안에서 난 오류(예산 도달·비용 저장 실패)를 잡아 두었다가 풀이를 멈추고 다시 올립니다."""
        try:
            work()
        except BaseException as exc:
            failure.append(exc)
        return bool(failure)

    async def solve():
        first = routes[models[0]["name"]]
        relay = ModelRelay(first.base_url, first.api_key, models[0]["name"], price=first.price, more=routes,
                           max_calls=snap["runtime"]["max_steps"])
        async with local_gateway(_TrialPack(snap, row, call_tool), relay, strict_tools=bool(setup.get("strict_tools"))) as gateway:
            with AgentContainer(agent["image_digest"], urlsplit(gateway.url).port, files) as box:
                if box.image_id != leak["image_id"]:
                    raise ValueError("검사한 이미지와 실행할 이미지가 다릅니다.")
                async with gateway.open(
                    TrialKey(agent["agent"]["name"], row["task_code"], 1), timeout_sec=snap["runtime"]["timeout_sec"],
                    roles=agent.get("roles"),
                    handoff={**record, "tools": handoff} if handoff else None,
                    memo={**record, "image_id": leak["image_id"], "basis": "\n".join(t["basis"] for t in memo),
                          "tools": [{k: v for k, v in t.items() if k != "basis"} for t in memo]} if memo else None,
                ) as trial:
                    def received(call):
                        span = _llm_span(trial, call, prices[call["requested_model"]])
                        if "in_tokens" in span:
                            stopped_by(lambda: on_model_span(span))

                    trial.max_steps = snap["runtime"]["max_steps"]
                    trial.before_model = lambda: "agent_max_steps" if trial.out_of_steps() else "trial_stopped" if failure or stopped_by(
                        lambda: before_model_call(earlier + _reserve(trial.model_calls, prices))) else None
                    trial.on_model = received
                    launched, diagnostics = await launch(
                        gateway, trial, setup["command"], agent_env=setup.get("env"), container=box,
                        text_answer=bool(setup.get("text_answer")), cancelled=lambda: bool(failure) or cancelled())
        # 관문을 닫은 뒤라 늦게 끝난 모델 호출까지 모두 기록돼 있습니다.
        return trial, launched, diagnostics, box.evidence

    try:
        trial, launched, diagnostics, evidence = asyncio.run(solve())
    except BaseException as exc:
        if failure:
            raise failure[0] from exc
        while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:   # 관문의 작업 묶음이 감싼 취소를 그대로 돌려줌
            exc = exc.exceptions[0]
        raise exc
    if failure:
        raise failure[0]

    names = [*trial.allowed, *trial.proxy.builtins, SUBMIT]
    memos = trial.memo_names(sealed=True, clean=leak["clean"])   # 격리와 중계는 check_runnable 이 이미 요구함
    outside = outside_tools(trial.model_calls, names, trial._handoff_names() | memos)["called"]
    # 우리 밖 도구를 쓴 풀이는 답이 맞아도 실패(② 12/18). first_fail_type 의 새 값은 ② 가 정하기 전이라 있는 종료 사유를 씀.
    reason = "agent_invalid_tool_call" if outside else end_reason(trial, launched)
    at = datetime.fromisoformat(trial.submission["accepted_at"]) if trial.submission else datetime.now().astimezone()
    trial.recorder.add("plan", "gateway", at, 0, attributes={
        **({"gateway.submission": "accepted"} if trial.answer is not None else {}),
        **({"gateway.memo_calls": trial.memo_calls(memos)} if memo else {}),
        **({"gateway.strict_tools": True} if trial.strict_tools else {}),   # 도구를 strict 모양으로 보여 줌
        **({"gateway.text_answer": trial.submission["name"] if trial.submission else None} if setup.get("text_answer") else {}),   # 답이 온 길
        **({"gateway.graph": _graph(agent, trial.model_calls)} if agent.get("edges") else {}),
        "gateway.outside_tools": outside, "gateway.rejected_calls": list(trial.rejected_calls),
        "gateway.role_violations": list(trial.role_violations), "gateway.model_rejections": list(trial.model_rejections),
        **({"gateway.unmeasured_krw": str(reserve)} if (reserve := _reserve(trial.model_calls, prices)) else {}),
        "gateway.launch": {"reason": launched, "exit_code": diagnostics.get("exit_code")},
        "gateway.isolation": {**evidence, "leak_check": leak}})
    trace = trial.recorder.finish(checks.run_outcome_for(reason, row["prereg"]), reason, trial.answer, trial.proxy.intents)
    trace = trial._redact(trace)
    # 사용량을 모르는 호출이 있으면 합계를 지어내지 않고 비움.
    measured = not any(map(_billed_unknown, trial.model_calls))
    if not measured:
        for name in ("in_tokens", "out_tokens", "cost_krw"):
            del trace["usage"][name]
    del trace["usage"]["api_retries"]   # 에이전트 안의 재시도는 안 보임
    end = trial.accepted if trial.accepted is not None else trial.finished
    return trace, {"wall_sec": Decimal(str(round(end - trial.started, 3))), "cost_source": "measured" if measured else "none",
                   "container_used": True, "relay_used": bool(trial.model_calls), "leak_check_clean": leak["clean"]}


if __name__ == "__main__":
    for entry in AgentSetups.load(sys.argv[1]).agents:
        print(AgentSetups.hash_of(entry), entry["command"][0])
