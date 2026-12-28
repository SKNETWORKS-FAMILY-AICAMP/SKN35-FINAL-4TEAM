"""P-03-enabled stdio resource/inventory/response parity, optionally against Docker."""

import argparse
import copy
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from repair_dev8_recheck import DEST, RESOURCE
from revise_pack_v03 import module, read, write
from slotagent.engine.eng_stdio import StdioTools
from slotagent.packs.loader import pack_content_hash


def verify(root=DEST, image=None, workers=1, per_type=False):
    if not 1 <= workers <= 8:
        raise ValueError("workers must be between 1 and 8")
    root = Path(root).resolve()
    manifest = read(root / "practice/servers.json")
    pack = read(root / "pack.json")
    selected_tasks = pack["tasks"]
    if per_type:
        selected_tasks = list({task["template"]: task for task in selected_tasks}.values())
    server = module("recheck_parity_server", root / "practice/server.py")
    expected = {key: manifest[key] for key in ("version", "fixture_hash")}
    tools = [copy.deepcopy(t) for t in manifest["tools"] if t["access"] == "read"]
    for tool in tools:
        tool["origin"] = "mcp:dev8-recheck"
    image_details = None
    flags = ["docker", "run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
             "--security-opt", "no-new-privileges", "--pids-limit", "64", "--memory", "256m", "--cpus", "1"]
    if image:
        info = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0]
        image = info["Id"]
        assert info["Config"]["User"] == "65534:65534"
        relative = root.relative_to(ROOT).as_posix()
        mapping = {f"{relative}/{p}": f"/workspace/{relative}/{p}" for p in (
            "practice/server.py", "practice/legacy_server.py", "practice/servers.json",
            "data/business_materials.json", "data/operating_policies.json")}
        mapping[f"{relative}/practice/requirements.txt"] = "/app/requirements.txt"
        if (root / "practice/base_server.py").exists():
            mapping[f"{relative}/practice/base_server.py"] = f"/workspace/{relative}/practice/base_server.py"
        mapping["backend/src/slotagent/common/hashing.py"] = "/workspace/backend/src/slotagent/common/hashing.py"
        probe = ("import hashlib,json,os;from pathlib import Path;m=" + repr(mapping) +
                 ";print(json.dumps({'uid':os.getuid(),'hashes':{k:hashlib.sha256(Path(v).read_bytes()).hexdigest() for k,v in m.items()},"
                 "'private':[str(p) for p in Path('/workspace').rglob('*') if p.is_file() and "
                 "(p.name=='pack.json' or 'golden' in p.parts or 'reference' in p.parts or '.git' in p.parts or p.name.startswith('.env'))]}))")
        image_details = json.loads(subprocess.check_output(
            flags + ["--entrypoint", "python", image, "-c", probe], text=True, timeout=60))
        assert image_details["uid"] == 65534 and not image_details["private"]
        assert all(hashlib.sha256((ROOT / k).read_bytes()).hexdigest() == value
                   for k, value in image_details["hashes"].items())
    def check_task(task):
        code = task["code"]
        command = (flags + [image, "--task-code", code] if image else
                   [sys.executable, "-u", str(root / "practice/server.py"), "--task-code", code, "--pack-dir", str(root)])
        local = server.PackData(code, root)
        golden = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
        trace = read(root / golden["trace"])
        checks = [("get_policy", {})] + [(s["name"], s["tool_args"]) for s in trace["spans"]
                  if s["kind"] == "tool" and s["name"] in local.tools and local.tools[s["name"]]["access"] == "read"]
        checks += [("list_cost_records", {}), ("slack_search", {"case_id": "internal-guess"}), ("unknown_probe", {})]
        with StdioTools(command, tools, timeout_sec=30, startup_timeout_sec=60, expect_manifest=expected) as client:
            resources = client._rpc("resources/list", {}, time.monotonic() + 30)
            assert any(r["uri"] == RESOURCE for r in resources["resources"])
            inventory = client._rpc("tools/list", {}, time.monotonic() + 30)["tools"]
            assert {t["name"]: (t["description"], t["inputSchema"]) for t in inventory} == {
                t["name"]: (t["description"], t["parameters"]) for t in manifest["tools"]}
            for name, args in checks:
                actual = client._rpc("tools/call", {"name": name, "arguments": args}, time.monotonic() + 30)
                wanted = server.call_result(local, name, args).model_dump(mode="json", exclude_none=True, by_alias=True)
                assert actual["content"] == wanted["content"], (code, name)
                assert actual.get("isError", actual.get("is_error", False)) == wanted.get("isError", wanted.get("is_error", False))
        return {"task_code": code, "tool_calls": len(checks), "p03_enabled": True, "matched": True}

    results = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for result in executor.map(check_task, selected_tasks):
            results.append(result)
            if len(results) % 10 == 0:
                print(f"P-03 parity {len(results)}/{len(selected_tasks)}", flush=True)
    report = {"status": "passed", "scope": "MCP transport and source parity, not DB/worker or LLM truth accuracy",
              "pack_version": pack["pack_version"]["version"], "pack_content_hash": pack_content_hash(pack),
              "server_version": manifest["version"], "fixture_hash": manifest["fixture_hash"],
              "image_id": image, "image_details": image_details, "tasks": results,
              "selection": "last_task_per_type" if per_type else "all_tasks",
              "paid_model_calls": 0, "db_accessed": False}
    write(root / ("reference/recheck_docker.json" if image else "reference/recheck_stdio.json"), report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=DEST)
    parser.add_argument("--image")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--per-type", action="store_true", help="Check the last task of every type")
    args = parser.parse_args()
    result = verify(args.pack, args.image, args.workers, args.per_type)
    print(json.dumps({"status": result["status"], "tasks": len(result["tasks"]), "image_id": result["image_id"]}))
