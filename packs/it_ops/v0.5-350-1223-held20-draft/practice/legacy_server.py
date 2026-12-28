"""Task-scoped semantic reads. This file is copied into the development pack's MCP server."""

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

PACK = Path(__file__).resolve().parents[1]
# Generated location: packs/it_ops/<version>/practice/server.py.
ROOT = PACK.parents[2] if PACK.parent.name == "it_ops" else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from slotagent.common.hashing import canonical_hash


class RequestError(ValueError):
    pass


class PackData:
    def __init__(self, task_code, root=PACK):
        self.root = Path(root)
        self.manifest = json.loads((self.root / "practice/servers.json").read_text(encoding="utf-8"))
        if task_code not in self.manifest["task_tools"]:
            raise ValueError("Unknown task")
        # Candidate tool schemas are fixed for the whole pack, not selected per task.
        self.tools = {t["name"]: t for t in self.manifest["tools"]}
        self.manifest = {**self.manifest, "tools": list(self.tools.values())}
        material = json.loads((self.root / "data/business_materials.json").read_text(encoding="utf-8"))
        policies = json.loads((self.root / "data/operating_policies.json").read_text(encoding="utf-8"))
        if canonical_hash({"materials": material, "policies": policies}) != self.manifest["fixture_hash"]:
            raise ValueError("Practice fixture mismatch")
        self.material, self.policy = material[task_code], policies[task_code]

    def call(self, name, arguments):
        if name not in self.tools:
            raise RequestError("unknown_tool")
        definition = self.tools[name]
        Draft202012Validator(definition["parameters"]).validate(arguments)
        if definition["access"] == "write":
            raise RequestError("writes_require_engine_proxy")
        if name == "get_policy":
            return copy.deepcopy(self.policy)
        if name == "get_write_case":
            if not self.material.get("work_cases") and not self.material.get("work_case"):
                return {"ok": False, "error": "not_found"}
            cases = self.material.get("work_cases", [self.material.get("work_case")])
            if "scenario_id" not in arguments:
                return {"items": copy.deepcopy(cases)}
            work = next((w for w in cases if w["id"] == arguments["scenario_id"]), None)
            if work is None:
                return {"ok": False, "error": "not_found"}
            return copy.deepcopy(work if name == "get_write_case" else {"work": work})
        kind = {"list_deployments": "deployments", "list_releases": "releases"}.get(name)
        if kind is None or kind not in self.material:
            return {"ok": False, "error": "not_found"}
        rows = [copy.deepcopy(row) for row in self.material[kind]
                if all(row.get(key) == value for key, value in arguments.items())]
        # Different read tools can return the same facts in different envelopes.
        return {"items": rows}

    def metadata(self):
        return {"version": self.manifest["version"], "fixture_hash": self.manifest["fixture_hash"],
                "supported_tools": list(self.tools)}


def call_result(data, name, arguments):
    try:
        value = data.call(name, arguments)
    except (ValueError, ValidationError) as exc:
        value = {"ok": False, "error": str(exc) if isinstance(exc, RequestError) else "invalid_tool_arguments"}
        if data.manifest.get("interface", {}).get("clarify_invalid_calls"):
            value["message"] = "허용된 도구 이름과 인자 형식·허용값을 확인하세요. 잘못된 요청을 빈 업무 결과로 처리하지 않았습니다."
            if name in data.tools:
                value["input_schema"] = data.tools[name]["parameters"]
            else:
                value["available_tools"] = sorted(data.tools)
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=json.dumps(value))])
    return types.CallToolResult(isError=False, content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))])


async def serve(data):
    async def list_tools(context, params):
        return types.ListToolsResult(tools=[types.Tool(name=t["name"], description=t["description"], inputSchema=t["parameters"])
                                           for t in data.tools.values()])

    async def call_tool(context, params):
        return call_result(data, params.name, params.arguments or {})


    async def list_resources(context, params):
        return types.ListResourcesResult(resources=[types.Resource(
            uri="slotagent://practice/manifest", name="practice_manifest", mimeType="application/json")])

    async def read_resource(context, params):
        if str(params.uri) != "slotagent://practice/manifest":
            raise ValueError("Unknown resource")
        return types.ReadResourceResult(contents=[types.TextResourceContents(
            uri="slotagent://practice/manifest", mimeType="application/json",
            text=json.dumps(data.metadata(), ensure_ascii=False))])

    server = Server("slotagent-fair-dev", version=data.manifest["version"], on_list_tools=list_tools, on_call_tool=call_tool, on_list_resources=list_resources, on_read_resource=read_resource)
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-code", required=True)
    parser.add_argument("--pack-dir", type=Path, default=PACK)
    args = parser.parse_args()
    asyncio.run(serve(PackData(args.task_code, args.pack_dir)))
