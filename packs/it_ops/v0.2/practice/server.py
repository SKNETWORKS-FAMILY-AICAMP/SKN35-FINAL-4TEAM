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
        if key not in self.routes:
            return {"ok": False, "error": "unsupported_task_query"}
        rows = self.routes[key]
        index = min(self.used[key], len(rows) - 1)
        self.used[key] += 1
        return copy.deepcopy(rows[index])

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
        try:
            result = data.call(params.name, params.arguments or {})
        except (ValueError, KeyError, TypeError, ValidationError) as exc:
            code = str(exc) if isinstance(exc, RequestError) else "invalid_tool_arguments"
            return types.CallToolResult(
                isError=True,
                content=[types.TextContent(type="text", text=json.dumps({"ok": False, "error": code}))],
            )
        # A domain outcome (permission denied / missing data) is returned as data, not an MCP transport failure.
        return types.CallToolResult(
            isError=False,
            content=[
                types.TextContent(
                    type="text", text=json.dumps(result, ensure_ascii=False)
                )
            ],
        )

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
