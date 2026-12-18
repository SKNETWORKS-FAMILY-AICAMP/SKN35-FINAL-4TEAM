"""Task-scoped extension server; old routes and public interface stay compatible."""

import argparse
import asyncio
import copy
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator

spec = importlib.util.spec_from_file_location("expansion_legacy", Path(__file__).with_name("legacy_server.py"))
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)


class PackData(legacy.PackData):
    def __init__(self, task_code, root=legacy.PACK):
        super().__init__(task_code, root)
        self.positions = {}

    def message_from_search(self, arguments):
        """Reopen a message that slack_search can return; the same visibility rules apply."""
        table = self.material["import_tables"][self.material["import_tool_map"]["slack_search"]]
        if table.get("ok") is False:
            return {"ok": False, "error": table.get("error", table.get("reason", "unavailable"))}
        unavailable = table.get("unavailable_channels", [])
        if arguments.get("channel") in unavailable:
            return {"ok": False, "error": "permission_denied", "channel": arguments["channel"]}
        pages = table.get("pages", [table.get("items", [])])
        rows = [copy.deepcopy(r) for page in pages for r in page if r.get("channel") not in unavailable
                and all(r.get(k) == v for k, v in arguments.items())]
        return {"items": rows}

    def call(self, name, arguments):
        if name not in self.tools:
            raise legacy.RequestError("unknown_tool")
        Draft202012Validator(self.tools[name]["parameters"]).validate(arguments)
        if self.tools[name]["access"] == "write":
            raise legacy.RequestError("writes_require_engine_proxy")
        imported = self.material.get("import_tool_map", {})
        if name in imported:
            if name not in self.tools:
                raise legacy.RequestError("unknown_tool")
            Draft202012Validator(self.tools[name]["parameters"]).validate(arguments)
            args = copy.deepcopy(arguments)
            table_name = imported[name]
            if table_name == "business_context":
                return {"context": copy.deepcopy(self.material["business_context"])}
            table = copy.deepcopy(self.material["import_tables"][table_name])
            if table.get("ok") is False:
                table.setdefault("error", table.get("reason", "unavailable"))
                return table
            if table_name == "slack_search":
                unavailable = table.get("unavailable_channels", [])
                if args.get("channel") in unavailable:
                    return {"ok": False, "error": "permission_denied", "channel": args["channel"]}
                cursor = args.pop("cursor", "0")
                pages = table.get("pages", [table.get("items", [])])
                if not cursor.isdecimal() or int(cursor) >= len(pages):
                    raise legacy.RequestError("invalid_cursor")
                index = int(cursor)
                query = args.pop("query", "").casefold()
                rows = [r for r in pages[index] if r.get("channel") not in unavailable
                        and (not query or query in json.dumps(r, ensure_ascii=False).casefold())
                        and all(r.get(k) == v for k, v in args.items())]
                return {"items": rows, "next_cursor": str(index + 1) if index + 1 < len(pages) else None,
                        **({"unavailable_channels": unavailable} if unavailable else {})}
            rows = [r for r in table.get("items", []) if all(r.get(k) == v for k, v in args.items())]
            return {**table, "items": rows}
        if name == "slack_message" and "slack_search" in imported:
            return self.message_from_search(arguments)
        if name not in self.material.get("route_groups", {}):
            return super().call(name, arguments)
        if name not in self.tools:
            raise legacy.RequestError("unknown_tool")
        Draft202012Validator(self.tools[name]["parameters"]).validate(arguments)
        if arguments.get("case_id", self.material["case_id"]) != self.material["case_id"]:
            raise legacy.RequestError("wrong_case_id")
        group = self.material["route_groups"][name]
        rows = self.material["routes"][group]
        position = self.positions.get(group, 0)
        self.positions[group] = position + 1
        return copy.deepcopy(rows[min(position, len(rows) - 1)])


legacy_call_result = legacy.call_result


def call_result(data, name, arguments):
    result = legacy_call_result(data, name, arguments)
    # New MCP SDKs expose is_error; older constructor spelling can be ignored.
    # Preserve the error envelope and its public schema feedback in either SDK.
    body = json.loads("\n".join(block.text for block in result.content))
    if isinstance(body, dict) and body.get("ok") is False and "is_error" in type(result).model_fields:
        result = result.model_copy(update={"is_error": True})
    return result


legacy.call_result = call_result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-code", required=True)
    parser.add_argument("--pack-dir", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    asyncio.run(legacy.serve(PackData(args.task_code, args.pack_dir)))
