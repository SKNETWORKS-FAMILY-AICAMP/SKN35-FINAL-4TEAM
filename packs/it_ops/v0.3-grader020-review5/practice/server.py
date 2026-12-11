"""Frozen task-scoped MCP reads for v0.2. Writes are always engine-fake-only."""

# ruff: noqa: E402

import argparse
import asyncio
import copy
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK.parents[2] / "backend/src"))
sys.path.insert(0, str(PACK / "reference"))

from runtime import PracticeData

from slotagent.common.hashing import canonical_hash

RESOURCE = "slotagent://practice/manifest"
ERROR_MESSAGES = {
    "unknown_tool": "도구 목록에서 도구 이름을 확인하세요.",
    "invalid_tool_arguments": "도구의 인자 스키마에서 필수 항목·자료형·빈 문자열 허용 여부를 확인하세요.",
    "writes_require_engine_proxy": "쓰기는 이 조회 서버가 아니라 엔진의 승인·fake 쓰기 경로로 수행해야 합니다.",
    "unsupported_task_query": "이 업무에서는 해당 도구·인자 조합을 지원하지 않습니다. 자료가 없다는 뜻이 아닙니다. 업무 요청과 도구 설명을 확인해 다른 도구나 인자를 선택하세요.",
}


class RequestError(ValueError):
    pass


class PackData:
    def __init__(self, task_code, root=PACK, *, exercise=False):
        self.root = Path(root)
        self.manifest = json.loads(
            (self.root / "practice/servers.json").read_text(encoding="utf-8")
        )
        if task_code not in self.manifest["exercise_ids" if exercise else "task_codes"]:
            raise ValueError("Unknown task")
        self.tools = {t["name"]: t for t in self.manifest["tools"]}
        self.used = Counter()
        if exercise or task_code in json.loads(
            (self.root / "data/new_tasks.json").read_text(encoding="utf-8")
        ):
            self.new = PracticeData(task_code, self.root, exercise=exercise)
            self.routes = None
        else:
            self.new = None
            fixture = json.loads(
                (self.root / "data/legacy_reads.json").read_text(encoding="utf-8")
            )
            if canonical_hash(fixture) != self.manifest["legacy_fixture_hash"]:
                raise ValueError("Frozen legacy fixture mismatch")
            self.routes = fixture[task_code]

    def call(self, name, arguments):
        if name not in self.tools:
            raise RequestError("unknown_tool")
        definition = self.tools[name]
        Draft202012Validator(definition["parameters"]).validate(arguments)
        if definition["access"] == "write":
            raise RequestError("writes_require_engine_proxy")
        if self.new is not None:
            if name not in self.new.tools:
                return {"ok": False, "error": "unsupported_task_query"}
            return self.new.call(name, arguments)
        key = json.dumps([name, arguments], sort_keys=True, ensure_ascii=False)
        lookup_key = key
        filter_run = False
        if key not in self.routes and name == "get_incident_logs" and "run_id" in arguments:
            # The public schema allows this filter; older fixtures froze only the repo-wide read.
            base = {k: v for k, v in arguments.items() if k != "run_id"}
            base_key = json.dumps([name, base], sort_keys=True, ensure_ascii=False)
            if base_key in self.routes and all(isinstance(value, list) for value in self.routes[base_key]):
                lookup_key, filter_run = base_key, True
        if lookup_key not in self.routes:
            return {"ok": False, "error": "unsupported_task_query"}
        rows = self.routes[lookup_key]
        index = min(self.used[key], len(rows) - 1)
        self.used[key] += 1
        result = copy.deepcopy(rows[index])
        if filter_run:
            result = [row for row in result if row.get("run_id") == arguments["run_id"]]
        return result

    def metadata(self):
        return {
            "server_id": self.manifest["server_id"],
            "version": self.manifest["version"],
            "fixture_hash": self.manifest["fixture_hash"],
            "legacy_fixture_hash": self.manifest["legacy_fixture_hash"],
            "exercise_fixture_hash": self.manifest["exercise_fixture_hash"],
            "tools": [
                {
                    "name": t["name"],
                    "input_schema": t["parameters"],
                    "access": t["access"],
                    "capabilities": t.get("capabilities", []),
                }
                for t in self.tools.values()
            ],
        }


def call_result(data, name, arguments):
    """Keep protocol errors distinct from task-scoped domain outcomes."""
    try:
        result = data.call(name, arguments)
    except (ValueError, KeyError, TypeError, ValidationError) as exc:
        code = str(exc) if isinstance(exc, RequestError) else "invalid_tool_arguments"
        return types.CallToolResult(
            isError=True,
            content=[types.TextContent(type="text", text=json.dumps(
                {"ok": False, "error": code, "message": ERROR_MESSAGES[code]}, ensure_ascii=False))],
        )
    # 지원하지 않는 조회는 자료가 아니라 호출 실패 (엔진 tool_error·반복 차단, 실험 2 와 같은 기준). 다른 ok:false 는 데이터.
    unsupported = isinstance(result, dict) and result.get("error") == "unsupported_task_query"
    if unsupported:
        result = {**result, "message": ERROR_MESSAGES["unsupported_task_query"]}
    return types.CallToolResult(
        isError=unsupported,
        content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
    )


async def serve(data):
    async def list_tools(context, params):
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=t["name"],
                    description=t["description"],
                    inputSchema=t["parameters"],
                    annotations=types.ToolAnnotations(
                        readOnlyHint=t["access"] == "read", openWorldHint=False
                    ),
                )
                for t in data.tools.values()
            ]
        )

    async def call_tool(context, params):
        return call_result(data, params.name, params.arguments or {})

    async def list_resources(context, params):
        return types.ListResourcesResult(
            resources=[
                types.Resource(
                    uri=RESOURCE, name="practice_manifest", mimeType="application/json"
                )
            ]
        )

    async def read_resource(context, params):
        if str(params.uri) != RESOURCE:
            raise ValueError("Unknown resource")
        return types.ReadResourceResult(
            contents=[
                types.TextResourceContents(
                    uri=RESOURCE,
                    mimeType="application/json",
                    text=json.dumps(data.metadata(), ensure_ascii=False),
                )
            ]
        )

    server = Server(
        "slotagent-v02-practice",
        version=data.manifest["version"],
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_read_resource=read_resource,
    )
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    binding = parser.add_mutually_exclusive_group(required=True)
    binding.add_argument(
        "--task-code", help="Trusted launcher evaluation task; never model-supplied"
    )
    binding.add_argument(
        "--exercise-id",
        help="Independent tool training example, outside the evaluation split",
    )
    parser.add_argument("--pack-dir", type=Path, default=PACK)
    args = parser.parse_args()
    asyncio.run(
        serve(
            PackData(
                args.exercise_id or args.task_code,
                args.pack_dir,
                exercise=bool(args.exercise_id),
            )
        )
    )
