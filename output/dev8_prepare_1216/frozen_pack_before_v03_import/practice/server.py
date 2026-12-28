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

    def call(self, name, arguments):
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
