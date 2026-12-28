"""Task-scoped extension server; old routes and public interface stay compatible."""

import argparse
import asyncio
import copy
import importlib.util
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
        if arguments.get("case_id") != self.material["case_id"]:
            raise legacy.RequestError("wrong_case_id")
        group = self.material["route_groups"][name]
        rows = self.material["routes"][group]
        position = self.positions.get(group, 0)
        self.positions[group] = position + 1
        return copy.deepcopy(rows[min(position, len(rows) - 1)])


call_result = legacy.call_result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-code", required=True)
    parser.add_argument("--pack-dir", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    asyncio.run(legacy.serve(PackData(args.task_code, args.pack_dir)))
