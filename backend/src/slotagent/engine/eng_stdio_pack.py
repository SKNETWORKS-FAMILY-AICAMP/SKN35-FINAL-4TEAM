"""① 고객 문항 파일 하나로 여는 평가팩. 자료는 고객이 지정한 MCP 서버가 내고, 게이트웨이가 조회를 중계합니다.

파일(JSON) 모양
  servers  서버 이름별 실행 명령이나 주소({"url": ...}). 러너의 servers.json 과 같습니다(LocalStdioConfig).
  tools    읽기·쓰기를 사람이 확인한 도구 정의(계약 common.tool_def). origin 은 mcp:<서버 이름>.
  tasks    [{code, prompt, conditions: [{kind, spec}]}]. 조건은 평가팩과 같은 계약입니다.
           쓰기 문항은 confirmation(가짜 사용자 답)·write_scenario(가짜 쓰기 결과)를 더 적을 수 있습니다.

쓰기 도구는 고객 서버로 보내지 않습니다. 게이트웨이가 가로채 기록하고 가짜 결과를 돌려줍니다.

문항 파일에는 정답이 들어 있으므로 에이전트가 읽을 수 있는 폴더에 두지 않습니다.
shortcut: 쓰기는 fake 만 받음. 고객 시험 공간에 실제로 쓰는 방식(test_space)은 러너와 이은 뒤 받음.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from mcp import types

from slotagent.common import checks, contracts
from slotagent.common.llm import storage_text
from slotagent.engine.eng_gateway import HELD_KINDS, _grade, write_proxy
from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.engine.loop import ToolEnvironmentError
from slotagent.engine.write_proxy import SUBMIT, ToolExecutionError


def _task(task, tools) -> dict:
    required, writing = {"code", "prompt", "conditions"}, {"confirmation", "write_scenario"}
    if not isinstance(task, dict) or not required <= set(task) <= required | writing:
        raise ValueError("문항에는 code·prompt·conditions 와 쓰기용 confirmation·write_scenario 만 적습니다.")
    if any(not isinstance(task[key], str) or not task[key].strip() for key in ("code", "prompt")):
        raise ValueError("문항의 code 와 prompt 는 빈 글일 수 없습니다.")
    for condition in task["conditions"]:
        contracts.validate("answer_condition", condition["spec"], part=condition["kind"])
    checks.check_task_conditions(task["conditions"])
    # 어느 쓰기 도구에도 없는 기능을 적으면 승인이 영영 안 나와 모든 에이전트가 떨어지므로 미리 거절합니다.
    needed = {r["capability"] for r in (task.get("confirmation") or {}).get("responses", [])}
    needed |= {w["capability"] for w in (task.get("write_scenario") or {}).get("writes", [])}
    needed |= {w["capability"] for c in task["conditions"] if c["kind"] == "exact_writes" for w in c["spec"]["writes"]}
    writes = [tool for tool in tools if tool["access"] == "write"]
    if needed - {name for tool in writes for name in tool.get("capabilities", [])} or (writing & set(task) and not writes):
        raise ValueError("쓰기 문항이 요구하는 기능 이름표를 가진 쓰기 도구가 없습니다.")
    write_proxy(tools, task)   # confirmation·write_scenario 모양과 내장 도구 이름 겹침을 검사
    task = {**task, "template": task["code"], "conditions": [
        {"seq": seq, "kind": c["kind"], "spec": c["spec"]} for seq, c in enumerate(task["conditions"], 1)]}
    # 하지 말아야 할 것만 적은 문항은 아무것도 안 한 에이전트도 통과시킵니다.
    nothing = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": "{}", "run_outcome": "completed"}
    if _grade(task, nothing, tools, True)["failure_reason"] in (None, "truth_judge_required"):
        raise ValueError(f"{task['code']}: 도구를 하나도 안 부르고 빈 답만 내도 통과합니다. 꼭 해야 할 일을 조건에 적으세요.")
    return task


class StdioPack:
    clarify_invalid_calls = True   # 틀린 호출의 이유를 알려 줌. 우리 팩은 선언(interface)을 따름

    def __init__(self, path: Path, *, timeout_sec: float = 30.0, startup_timeout_sec: float = 60.0):
        raw = path.read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"servers", "tools", "tasks"}:
            raise ValueError("문항 파일에는 servers·tools·tasks 가 필요합니다.")
        self.tools = data["tools"]
        for tool in self.tools:
            contracts.validate("common", tool, part="tool_def")
            if not tool["origin"].startswith("mcp:") or tool.get("write_mode", "fake") != "fake":
                raise ValueError("MCP 도구만, 쓰기는 fake 로만 연결할 수 있습니다.")
        names = [tool["name"] for tool in self.tools]
        if not names or len(set(names)) != len(names) or SUBMIT in names:
            raise ValueError(f"도구 이름이 없거나 겹칩니다. {SUBMIT} 은 제출 도구 이름이라 쓸 수 없습니다.")
        self.tasks = {task["code"]: task for task in (_task(task, self.tools) for task in data["tasks"])}
        if not self.tasks or len(self.tasks) != len(data["tasks"]):
            raise ValueError("문항이 없거나 code 가 겹칩니다.")
        # 고객 문항에는 필요한 기능 이름표가 없어 범위 밖 판정(P-01)을 하지 않습니다.
        self.scopes = dict.fromkeys(self.tasks, "in_scope")
        self._config = LocalStdioConfig(data["servers"], timeout_sec=timeout_sec, startup_timeout_sec=startup_timeout_sec)
        # 주소로 접속한 서버는 풀이마다 새로 시작하지 않아 자료가 그대로라는 보장이 없습니다. 결과에 남깁니다.
        self.environment = "customer_http" if self._config.headers else "customer_stdio"
        # 주소 서버에서는 info·exact_writes 를 판정 보류해서, 이 관문이 있으면 맞게 풀어도 성공이 안 나옵니다(_grade).
        self.always_pending = sorted(
            code for code, task in self.tasks.items() if self.environment == "customer_http"
            and any(c["kind"] in HELD_KINDS for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"])))
        self._validators = {tool["name"]: Draft202012Validator(tool["parameters"]) for tool in self.tools}

    def task(self, code: str) -> dict:
        if code not in self.tasks:
            raise ValueError("문항 파일에 없는 code 입니다.")
        return self.tasks[code]

    def connect(self, code: str, cancelled):
        """시행마다 서버를 새로 띄우거나 새로 접속합니다. 도구 이름·인자가 확인한 것과 다르면 시작하지 않습니다."""
        servers = {tool["origin"][4:] for tool in self.tools if tool["access"] == "read"}
        declared = [{"name": name, "transport": "http" if name in self._config.headers else "stdio"} for name in servers]
        session = self._config.open({"mcp_servers": declared, "tools": self.tools}, cancel_signals=(cancelled,))
        return session, session.__enter__()

    def disconnect(self, data):
        data[0].__exit__(None, None, None)

    async def call(self, data, name: str, args: dict, seconds: float) -> tuple[types.CallToolResult, str | None]:
        if next(self._validators[name].iter_errors(args), None) is not None:
            return self._reply('{"error": "invalid_tool_arguments"}', "agent_invalid_tool_call")
        running = asyncio.ensure_future(asyncio.to_thread(data[1], name, args, seconds))
        try:
            text = await asyncio.shield(running)
            storage_text(text)
        except asyncio.CancelledError:
            await asyncio.wait([running])   # 서버를 닫기 전에 쓰고 있는 스레드가 끝나야 함
            raise
        except ToolExecutionError as exc:
            return self._reply(exc.text, "tool_error")
        except ValueError:
            raise ToolEnvironmentError(detail="저장할 수 없는 도구 응답") from None
        return self._reply(text, None)

    @staticmethod
    def _reply(text: str, error: str | None) -> tuple[types.CallToolResult, str | None]:
        return types.CallToolResult(isError=error is not None,
                                    content=[types.TextContent(type="text", text=text)]), error
