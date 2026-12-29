"""① 고객 도구로 문제와 정답 초안을 만들고, 사람이 확인한 문제로만 구성을 비교합니다 (12/27, 화면·DB 없는 첫 판).

LLM 은 질문과 "정답을 어디서 어떻게 읽는지"만 적습니다. 정답 값은 코드가 고객 서버를 다시 불러 계산하므로 모델이 지어낼 수 없습니다.
확인(approved)하지 않은 문제는 비교에 들어가지 않고, 판정에는 LLM 을 쓰지 않습니다.
"""
from __future__ import annotations

import json
import random
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from slotagent.common import contracts
from slotagent.engine.eng_gateway import _grade
from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.engine.eng_stdio_pack import StdioPack
from slotagent.engine.loop import Dependencies, RunCancelled, ToolEnvironmentError, ToolExecutionError, run_agent
from slotagent.engine.tool_search import SEARCH

RUNTIME = {"max_steps": 60, "timeout_sec": 300, "max_api_retries": 2, "answer_tool": True, "require_tool_call": True}
PREREG = {"outcome_rules": {"env_error_reasons": ["env_mcp_server_down"]}}
OPS = ("value", "count", "sum", "min", "max", "list")
# 목록이 잘렸다는 표시. 이런 응답으로 개수·합계를 내면 정답이 틀림
_PARTIAL = {"next_cursor", "nextcursor", "next_page", "nextpage", "has_more", "hasmore", "truncated"}

DRAFT = """당신은 업무 에이전트를 시험할 문제를 만듭니다. 도구로 실제 자료를 먼저 살펴본 뒤, 자료로 답이 하나로 정해지는 문제를 냅니다.
- 실제 담당자가 물어볼 만한 말로 씁니다. 도구 이름, 조회 순서, 정답 값을 질문에 쓰지 않습니다.
- 값 하나 찾기, 조건에 맞는 것 고르기, 개수·합계, 여러 자료 잇기를 섞습니다. 날짜와 조건은 질문에 분명히 적습니다.
- 정답 값은 쓰지 않습니다. 어느 도구를 어떤 인자로 불러 어디를 읽으면 되는지만 적습니다. 그 값은 프로그램이 다시 읽습니다.
- 개수·합계·목록은 잘리지 않은 전체 목록에서만 냅니다.
submit_answer 의 answer 는 {"tasks": [{"prompt": "질문", "fields": {"칸이름": {"description": "이 칸에 적을 것과 단위",
 "tool": "도구 이름", "arguments": {}, "path": "a.b[0].c", "op": "value", "where": [], "field": ""}}}]} 모양입니다.
op 는 value(path 의 값 하나) 또는 count·sum·min·max·list 입니다. 뒤의 다섯은 path 가 목록이고, where 로 거른 뒤 field 를 읽습니다(count 는 field 없음).
where 는 [{"field": "status", "cmp": "eq|ne|gt|gte|lt|lte", "value": "..."}] 입니다. 칸 이름은 영문 소문자로 시작하고 소문자·숫자·_ 만 씁니다.
응답 전체가 목록이면 path 는 "" 입니다."""


class TaskError(ValueError):
    """사람에게 그대로 보여 줘도 되는 이유."""


class DraftError(TaskError):
    """이 문제는 쓸 수 없습니다. 이유를 사람에게 보여 줍니다."""


# ---- 도구 목록 -------------------------------------------------------------

async def _list(session) -> list:
    await session.initialize()
    tools, cursor = [], None
    while True:
        page = await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
        data = page.model_dump(mode="json", by_alias=True)
        tools += data["tools"]
        cursor = data.get("nextCursor")
        if not cursor:
            return tools


async def list_tools(servers: dict) -> list[dict]:
    """서버마다 도구를 읽습니다. 서버가 조회 전용이라고 밝힌 도구만 read, 나머지는 write 로 두고 사람이 고칩니다."""
    import os

    config, out = LocalStdioConfig(servers), []
    for name, command in config.commands.items():
        if name in config.headers:
            headers = {k: re.sub(r"\$\{(\w+)\}", lambda m: os.environ[m[1]], v) for k, v in config.headers[name].items()}
            async with httpx2.AsyncClient(headers=headers) as http, streamable_http_client(command[0], http_client=http) as streams:
                async with ClientSession(*streams) as session:
                    found = await _list(session)
        else:
            env = {key: os.environ[key] for key in config.env[name]}
            params = StdioServerParameters(command=command[0], args=list(command[1:]), env=env or None)
            async with stdio_client(params) as streams, ClientSession(*streams) as session:
                found = await _list(session)
        for tool in found:
            read = (tool.get("annotations") or {}).get("readOnlyHint") is True
            out.append({"name": tool["name"], "description": tool.get("description") or tool["name"], "parameters": tool["inputSchema"],
                        "service": re.sub(r"[^a-z0-9_]", "_", name), "access": "read" if read else "write", "origin": f"mcp:{name}"})
    for tool in out:
        contracts.validate("common", tool, part="tool_def")
    return out


# ---- 정답을 자료에서 읽기 ----------------------------------------------------

def _read(data, path: str):
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        try:
            data = data[int(part[1:-1])] if part[0] == "[" else data[part]
        except (KeyError, IndexError, TypeError):
            raise DraftError(f"응답에 {path} 가 없습니다.") from None
    return data


def _partial(data) -> bool:
    if isinstance(data, dict):
        return any(k.lower() in _PARTIAL and v not in (None, False, "", 0) or _partial(v) for k, v in data.items())
    return isinstance(data, list) and any(_partial(v) for v in data)


def _keep(item, rule: dict) -> bool:
    left, right, cmp = _read(item, rule["field"]), rule["value"], rule.get("cmp", "eq")
    if cmp in ("eq", "ne"):
        return (left == right and isinstance(left, bool) == isinstance(right, bool)) == (cmp == "eq")
    number = (int, float)
    if left is None:
        return False
    if isinstance(left, str) != isinstance(right, str) or not isinstance(left, (str, *number)) or isinstance(left, bool):
        raise DraftError(f"{rule['field']} 을(를) 비교할 수 없습니다.")
    try:
        return {"gt": left > right, "gte": left >= right, "lt": left < right, "lte": left <= right}[cmp]
    except KeyError:
        raise DraftError(f"모르는 비교: {cmp}") from None


def compute(text: str, field: dict):
    """도구 응답 원문에서 정답 값 하나. 숫자·글·목록만 정답으로 씁니다."""
    try:
        data = json.loads(text, parse_float=Decimal)
    except ValueError:
        raise DraftError("JSON 이 아닌 응답이라 정답을 읽지 못합니다.") from None
    op, found = field.get("op", "value"), _read(data, field.get("path", ""))
    if op not in OPS:
        raise DraftError(f"모르는 계산: {op}")
    if op != "value":
        if not isinstance(found, list):
            raise DraftError("개수·합계·목록은 목록에서만 냅니다.")
        if _partial(data):
            raise DraftError("뒤에 더 있는 목록이라 개수·합계·목록을 정답으로 쓸 수 없습니다.")
        found = [item for item in found if all(_keep(item, rule) for rule in field.get("where") or [])]
        if op == "count":
            return len(found)
        found = [_read(item, field.get("field") or "") for item in found]
        if not found:
            raise DraftError("조건에 맞는 것이 없습니다.")
        if op == "sum" and any(isinstance(v, bool) or not isinstance(v, (int, Decimal)) for v in found):
            raise DraftError("숫자가 아닌 값은 더할 수 없습니다.")
        try:
            found = {"sum": sum, "min": min, "max": max, "list": list}[op](found)
        except TypeError:
            raise DraftError("크기를 비교할 수 없는 값입니다.") from None
    values = found if isinstance(found, list) else [found]
    if any(isinstance(v, bool) or not isinstance(v, (int, Decimal, str)) or v == "" for v in values):
        raise DraftError("정답은 숫자, 글, 그 목록만 쓸 수 있습니다.")
    plain = [float(v) if isinstance(v, Decimal) else v for v in values]
    return plain if isinstance(found, list) else plain[0]


def answers(fields: dict, call) -> dict:
    out = {}
    for key, field in fields.items():
        try:
            out[key] = compute(call(field["tool"], field.get("arguments") or {}, 60), field)
        except ToolExecutionError as exc:
            raise DraftError(f"{key}: 도구가 오류를 돌려줬습니다. {exc.text[:200]}") from None
        except (ValueError, KeyError, TypeError) as exc:   # 없는 도구, 틀린 인자, 빠진 칸
            raise DraftError(f"{key}: {exc}") from None
    return out


def build_task(code: str, raw: dict, call, names: set[str]) -> dict:
    """초안 하나 → 문항. 답 칸 안내는 코드가 붙여 모든 구성에 똑같이 줍니다."""
    prompt, fields = raw.get("prompt"), raw.get("fields")
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(fields, dict) or not fields \
            or not all(isinstance(f, dict) for f in fields.values()):
        raise DraftError("prompt 와 fields 가 필요합니다.")
    if shown := sorted(n for n in names if n in prompt):
        raise DraftError(f"질문에 도구 이름이 있습니다: {', '.join(shown)}")
    expected = answers(fields, call)
    for key, value in expected.items():
        if any(isinstance(v, str) and len(v) > 2 and v in prompt for v in (value if isinstance(value, list) else [value])):
            raise DraftError(f"질문에 {key} 의 정답이 들어 있습니다.")
    guide = "\n".join(f"- {k} ({'목록' if isinstance(v, list) else '글' if isinstance(v, str) else '숫자'}): "
                      f"{fields[k].get('description', '')}" for k, v in expected.items())
    return {"code": code, "prompt": f"{prompt.strip()}\n\n답은 아래 칸으로 냅니다.\n{guide}", "approved": False, "evidence": fields,
            "conditions": _conditions(expected)}


def _conditions(expected: dict) -> list[dict]:
    return [{"kind": "info", "spec": {"schema_version": 1, "key": k, "expected": v, "match": (
        "set_equal" if isinstance(v, list) else "normalized" if isinstance(v, str) else "number")}} for k, v in expected.items()]


def confirmed(code: str, prompt: str, expected: dict, evidence: dict) -> dict:
    """화면에서 사람이 확인한 문항. 정답마다 근거가 있어야 하고, 값은 비교 앞뒤에 changed 가 다시 계산해 맞춰 봅니다."""
    if set(expected) != set(evidence):
        raise TaskError(f"{code}: 정답과 근거의 칸이 다릅니다.")
    return {"code": code, "prompt": prompt, "approved": True, "evidence": evidence, "conditions": _conditions(expected)}


# ---- 실행 ------------------------------------------------------------------

def _cost(span: dict) -> Decimal:
    return Decimal(str(span.get("attributes", {}).get("cost_krw") or 0))


class Meter:
    """여러 풀이가 같이 쓰는 예산. 넘으면 다음 모델 호출 전에 멈춥니다. 이미 보낸 호출만큼은 넘을 수 있습니다."""

    def __init__(self, budget_krw: float):
        self.budget, self.spent, self._lock = Decimal(str(budget_krw)), Decimal(0), threading.Lock()

    def check(self):
        if self.spent >= self.budget:
            raise RunCancelled("예산을 다 썼습니다.")

    def add(self, span: dict):
        with self._lock:
            self.spent += _cost(span)


def snapshot(data: dict, setup: dict) -> dict:
    """구성 하나의 실행 설정. setup: {label, provider, model, instructions, tools(생략하면 전부), search(true 면 숨기고 검색)}"""
    keep = set(setup.get("tools") or [t["name"] for t in data["tools"]])
    if missing := keep - {t["name"] for t in data["tools"]}:
        raise TaskError(f"없는 도구: {', '.join(sorted(missing))}")
    tools = [t for t in data["tools"] if t["name"] in keep]
    if setup.get("search") and SEARCH in keep:
        raise TaskError(f"도구 이름이 검색 도구와 겹칩니다: {SEARCH}")
    return contracts.validate("config_snapshot", {
        "schema_version": 1, "source": {"agent_version_id": 1, "slot_id": 1, "candidate_id": 1, "agent_spec_hash": "sha256:" + "0" * 64,
                                        "component_spec_hash": "sha256:" + "0" * 64},
        "model": {"provider": setup["provider"], "name": setup["model"], "temperature": setup.get("temperature", 1)},
        "instructions": setup.get("instructions", "도구로 확인한 내용만 답합니다."), "tools": tools,
        "write_tools": sorted(t["name"] for t in tools if t["access"] == "write"),
        "mcp_servers": [{"name": n, "version": "unknown", "transport": "http" if isinstance(s, dict) and "url" in s else "stdio"}
                        for n, s in data["servers"].items()],
        "runtime": {**RUNTIME, **setup.get("runtime", {})},
        **({"tool_search": {"method": "bm25", "top_k": 5, "deferred": sorted(keep)}} if setup.get("search") else {})})


def _open(data: dict, snap: dict):
    """connection 이 있으면(화면에서 받은 주소) 그것으로, 없으면 파일에 적힌 서버로 연결합니다."""
    return (data.get("connection") or LocalStdioConfig(data["servers"], timeout_sec=30, startup_timeout_sec=60)).open(snap)


def _solve(data: dict, snap: dict, prompt: str, model, price, meter: Meter, seed: int) -> dict:
    with _open(data, snap) as call:
        return run_agent(snap, prompt, seed, Dependencies(model, call, price, on_model_span=meter.add, before_model_call=meter.check),
                         prereg=PREREG).trace


def _reads(data: dict) -> dict:
    tools = [t for t in data["tools"] if t["access"] == "read"]
    if not tools:
        raise TaskError("조회 도구가 없습니다. tools 에서 조회만 하는 도구의 access 를 read 로 고쳐 주세요.")
    return {**data, "tools": tools}


def draft(data: dict, *, purpose: str, count: int, setup: dict, model, price, meter: Meter) -> dict:
    """조회 도구만 주고 문제를 받아, 정답을 다시 계산해 붙입니다. 쓸 수 없는 것은 이유와 함께 rejected 로."""
    reads = _reads(data)
    snap = snapshot(reads, {**setup, "instructions": DRAFT, "tools": None, "search": False})
    trace = _solve(reads, snap, f"에이전트가 하는 일: {purpose}\n문제를 {count}개 만들어 주세요.", model, price, meter, 0)
    raw = (json.loads(trace["final_answer"]) if trace["final_answer"] else {}).get("tasks")
    if not isinstance(raw, list):
        raise TaskError(f"문제를 받지 못했습니다 ({trace['run_outcome']}, {trace.get('outcome_reason')}).")
    tasks, rejected, names = [], [], {t["name"] for t in data["tools"]}
    with _open(data, snap) as call:
        for item in raw:
            try:
                tasks.append(build_task(f"Q{len(tasks) + 1:02}", item if isinstance(item, dict) else {}, call, names))
            except DraftError as exc:
                rejected.append({"reason": str(exc), "draft": item})
    return {**data, "tasks": tasks, "rejected": rejected}


def changed(data: dict, tasks: list[dict]) -> set[str]:
    """지금 자료로 다시 계산한 답이 확정한 답과 다른 문항. 사람이 답을 고친 칸(evidence 없음)은 볼 수 없습니다."""
    reads, out = _reads(data), set()
    with _open(data, snapshot(reads, {"provider": "openai", "model": "none"})) as call:
        for task in tasks:
            expected = {c["spec"]["key"]: c["spec"]["expected"] for c in task["conditions"] if c["kind"] == "info"}
            try:
                now = answers(task.get("evidence") or {}, call)
            except DraftError:
                now = None
            if now is None or any(now[k] != expected.get(k) for k in now):
                out.add(task["code"])
    return out


def _object(text: str | None):
    try:
        return json.loads(text or "")
    except ValueError:
        return None


def compare(data: dict, setups: list[dict], **options) -> dict:
    """setups 로 구성을 만들어 비교합니다. 첫 구성이 기준."""
    if len({s["label"] for s in setups}) != len(setups):
        raise TaskError("이름이 서로 다른 구성이 2개 이상 필요합니다.")
    return compare_snapshots(data, {s["label"]: snapshot(data, s) for s in setups}, **options)


def ready(data: dict) -> list[dict]:
    """확인한 문항. 확정한 정답이 지금 자료와 다르면 시작하지 않습니다."""
    chosen = [t for t in data["tasks"] if t.get("approved") is True]
    if not chosen:
        raise TaskError("확인한 문제가 없습니다. 문제와 정답을 보고 approved 를 true 로 바꿔 주세요.")
    if before := changed(data, chosen):
        raise TaskError(f"확정한 정답과 지금 자료가 다릅니다: {', '.join(sorted(before))}. 다시 확인해 주세요.")
    return chosen


def open_pack(data: dict, chosen: list[dict]) -> StdioPack:
    """문항 검사(빈 답 통과, 조건 모양)를 기존 코드로 한 번에."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "pack.json"
        path.write_text(json.dumps({"servers": data["servers"], "tools": data["tools"], "tasks": [
            {k: v for k, v in t.items() if k not in ("approved", "evidence")} for t in chosen]}, ensure_ascii=False), encoding="utf-8")
        return StdioPack(path)


def judge(task: dict, trace: dict, tools: list[dict], graded: dict) -> dict:
    status = "pass" if graded["rule_success"] else "pending" if graded["failure_reason"] in ("data_not_frozen", "rule_undecidable") else "fail"
    # 주소 서버의 정답 조건은 보류가 맞지만(② 결정), 확정한 정답과 같은지는 참고로 따로 남김. 성공으로 세지 않음
    same = status == "pass" if status != "pending" else (
        _grade(task, trace, tools, True)["rule_success"] if graded["failure_reason"] == "data_not_frozen" else None)
    return {"status": status, "matches": same, "reason": trace.get("outcome_reason") or graded["failure_reason"], "answer": trace["final_answer"],
            "tool_calls": sum(s["kind"] == "tool" for s in trace["spans"])}


def compare_snapshots(data: dict, snaps: dict[str, dict], *, reps: int, model, price: dict, meter: Meter, workers: int = 2) -> dict:
    """확인한 문제만 구성마다 reps 번. 실행 앞뒤로 자료가 바뀐 문제는 빼고 셉니다."""
    if len(snaps) < 2:
        raise TaskError("이름이 서로 다른 구성이 2개 이상 필요합니다.")
    chosen = ready(data)
    pack = open_pack(data, chosen)
    jobs = [(label, code, rep) for code in pack.tasks for rep in range(1, reps + 1) for label in snaps]
    random.Random(0).shuffle(jobs)

    def one(job):
        label, code, rep = job
        task, snap = pack.task(code), snaps[label]
        row = {"label": label, "task": code, "rep": rep}
        try:
            trace = _solve(data, snap, task["prompt"], model, price if snap.get("roles") else price[snap["model"]["name"]], meter, rep)
        except RunCancelled:
            return {**row, "status": "budget"}
        except ToolEnvironmentError:
            return {**row, "status": "env_error"}
        if trace["run_outcome"] == "env_error":
            return {**row, "status": "env_error"}
        if not isinstance(_object(trace["final_answer"]), dict):
            trace["final_answer"] = None   # 글로만 답한 것은 관문과 같이 미제출(실패)로 셈
        graded = _grade(task, trace, snap["tools"], True, held=pack.environment == "customer_http")
        return {**row, **judge(task, trace, snap["tools"], graded), "cost_krw": float(sum(map(_cost, trace["spans"])))}

    with ThreadPoolExecutor(workers) as pool:
        rows = sorted(pool.map(one, jobs), key=lambda r: (r["task"], r["label"], r["rep"]))
    moved = changed(data, chosen)
    return {"rows": rows, "data_changed": sorted(moved), "live_data": pack.environment == "customer_http",
            "summary": summarize(rows, list(snaps), moved)}


def summarize(rows: list[dict], labels: list[str], moved: set[str]) -> dict:
    """확정한 정답과 같은 수와, 모든 구성에서 결과가 다 나온 문항만의 짝 비교. 채택·기각은 내지 않습니다(문제 수가 적고 통계는 ③)."""
    judged = [r for r in rows if r.get("matches") is not None and r["task"] not in moved]
    full = {task for task in {r["task"] for r in rows} if all(r in judged for r in rows if r["task"] == task)}
    rate = {(label, task): sum(r.get("matches") is True for r in rows if (r["label"], r["task"]) == (label, task)) for label in labels for task in full}
    out = {"tasks_compared": len(full), "tasks_left_out": sorted({r["task"] for r in rows} - full), "setups": {}}
    for label in labels:
        mine = [r for r in judged if r["label"] == label and r["task"] in full]
        out["setups"][label] = {
            "passed": sum(r["matches"] for r in mine), "tried": len(mine),
            "avg_cost_krw": round(sum(r["cost_krw"] for r in mine) / len(mine), 2) if mine and all(r["cost_krw"] is not None for r in mine) else None,
            "better_than_first": sorted(t for t in full if rate[label, t] > rate[labels[0], t]),
            "worse_than_first": sorted(t for t in full if rate[label, t] < rate[labels[0], t])}
    return out
