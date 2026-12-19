"""MCP extension for the 70-type draft. Public task-scoped records, fixed inventory."""

import argparse
import asyncio
import copy
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator

spec = importlib.util.spec_from_file_location("pack70_base", Path(__file__).with_name("base_server.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


class PackData(base.PackData):
    def call(self, name, arguments):
        if "expanded_tables" not in self.material or name == "get_policy":
            return super().call(name, arguments)
        if name not in self.tools:
            raise base.legacy.RequestError("unknown_tool")
        definition = self.tools[name]
        Draft202012Validator(definition["parameters"]).validate(arguments)
        if definition["access"] == "write":
            raise base.legacy.RequestError("writes_require_engine_proxy")
        context = self.material["business_context"]
        if name == "get_business_context":
            return {"context": copy.deepcopy(context)}
        table = copy.deepcopy(self.material["expanded_tables"].get(name))
        if table is None and name == "slack_message" and "slack_search" in self.material["expanded_tables"]:
            # Reopen a message slack_search returns (same behaviour as the reviewed 15-type server).
            rows = self.material["expanded_tables"]["slack_search"].get("items", [])
            return {"items": [copy.deepcopy(r) for r in rows if all(r.get(k) == v for k, v in arguments.items())]}
        if table is None:
            return {"ok": False, "error": "not_found"}
        if "by_repo" in table:
            repo = arguments.get("repo", context["repo"])
            if repo not in table["by_repo"]:
                return {"ok": False, "error": "not_found"}
            sequence, state_key = table["by_repo"][repo], (name, repo)
            position = self.positions.get(state_key, 0)
            self.positions[state_key] = position + 1
            return sequence[min(position, len(sequence) - 1)]
        if "responses" in table:
            position = self.positions.get(name, 0)
            self.positions[name] = position + 1
            table = table["responses"][min(position, len(table["responses"]) - 1)]
            if isinstance(table, dict) and not any(k in table for k in ("items", "pages", "ok")):
                return table
        if table.get("ok") is False:
            return table
        args = copy.deepcopy(arguments)
        cursor = args.pop("cursor", "0")
        if cursor is None:
            cursor = "0"
        pages = table.get("pages", [table.get("items", [])])
        if not str(cursor).isdecimal() or int(cursor) >= len(pages):
            raise base.legacy.RequestError("invalid_cursor")
        index = int(cursor)
        query = args.pop("query", "").casefold()
        # 12/19: list_issue_links records the commit as closed_by. A filter on a field this table does not
        # record cannot exclude anything, so it is not applied (it used to hide every row).
        if name == "list_issue_links" and "commit" in args:
            args["closed_by"] = args.pop("commit")
        recorded = {key for page in pages for row in page for key in row} | set(context)
        args = {key: value for key, value in args.items() if key in recorded}
        rows = [row for row in pages[index] if (not query or query in json.dumps(row, ensure_ascii=False).casefold())
                and all(row.get(k, context.get(k)) == value for k, value in args.items())]
        return {"items": rows, "next_cursor": str(index + 1) if index + 1 < len(pages) else None}


call_result = base.call_result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-code", required=True)
    parser.add_argument("--pack-dir", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    asyncio.run(base.legacy.serve(PackData(args.task_code, args.pack_dir)))
