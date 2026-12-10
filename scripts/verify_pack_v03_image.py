"""Independent Docker/source parity checks; no candidate model, DB or real writes."""

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.3"
IMAGE = "sha256:3aef3cba7ce555422913e381c5b1022eb0d710d7d765411ba299e9ef7580cb5b"
sys.path[:0] = [
    str(ROOT / "backend/src"),
    str(PACK / "reference"),
    str(ROOT / "scripts"),
]
from pack_v03_cases import TYPES
from slotagent.engine.eng_stdio import StdioTools


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(image=IMAGE):
    info = json.loads(
        subprocess.check_output(["docker", "image", "inspect", image], text=True)
    )[0]
    image = info["Id"]
    assert info["Config"]["User"] == "65534:65534"
    flags = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--memory",
        "256m",
        "--cpus",
        "1",
    ]
    paths = ["backend/src/slotagent/common/hashing.py"] + [
        "packs/it_ops/v0.3/" + p
        for p in [
            "reference/runtime.py",
            "practice/server.py",
            "practice/servers.json",
            "data/new_tasks.json",
            "data/legacy_reads.json",
            "data/tool_exercises.json",
        ]
    ]
    mapping = {p: "/workspace/" + p for p in paths}
    mapping["packs/it_ops/v0.1/practice/requirements.txt"] = "/app/requirements.txt"
    probe = (
        "import hashlib,json,os; from pathlib import Path; m="
        + repr(mapping)
        + "; p=Path('/workspace/packs/it_ops/v0.3'); print(json.dumps({'hashes':{k:hashlib.sha256(Path(v).read_bytes()).hexdigest() for k,v in m.items()}, 'private_present':[str(x.relative_to(p)) for x in p.rglob('*') if x.is_file() and (x.name=='pack.json' or 'golden' in x.parts or (x.parent.name=='reference' and x.name!='runtime.py'))], 'uid':os.getuid()}))"
    )
    observed = json.loads(
        subprocess.check_output(
        flags + ["--entrypoint", "python", image, "-c", probe],
            text=True,
            timeout=30,
        )
    )
    assert observed["uid"] == 65534 and not observed["private_present"]
    for p, digest in observed["hashes"].items():
        assert hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == digest, p
    spec = importlib.util.spec_from_file_location(
        "v03_source_server", PACK / "practice/server.py"
    )
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    manifest = read(PACK / "practice/servers.json")
    plans = read(PACK / "reference/plans.json")
    new_codes = {code for code, _, _ in TYPES}
    selected = [
        code
        for code in plans
        if code.endswith("-001") or code.rsplit("-", 1)[0] in new_codes
    ]
    alternate_tasks = {g["task_code"] for g in read(PACK / "pack.json")["golden"] if g["kind"] == "alt_success"}
    selected = sorted(set(selected) | alternate_tasks)
    bindings = [(code, plans[code], False) for code in selected]
    bindings += [
        (v["task"]["code"], v["plan"], True)
        for v in read(PACK / "reference/tool_exercises.json").values()
    ]
    expected = {
        k: manifest[k]
        for k in [
            "server_id",
            "version",
            "fixture_hash",
            "legacy_fixture_hash",
            "exercise_fixture_hash",
        ]
    }
    results = []
    for code, plan, exercise in bindings:
        local = server.PackData(code, exercise=exercise)
        reads = [t for t in manifest["tools"] if t["access"] == "read"]
        command = flags + [image, "--exercise-id" if exercise else "--task-code", code]
        with StdioTools(
            command,
            reads,
            timeout_sec=20,
            startup_timeout_sec=30,
            expect_manifest=expected,
        ) as call:
            inventory = call._rpc("tools/list", {}, time.monotonic() + 20)["tools"]
            assert len(inventory) == len(manifest["tools"]) == 50
            assert {
                t["name"]: (t["description"], t["inputSchema"]) for t in inventory
            } == {
                t["name"]: (t["description"], t["parameters"])
                for t in manifest["tools"]
            }
            checks = [
                (name, args)
                for name, args in plan["calls"]
                if name in {t["name"] for t in reads}
            ]
            # Separate source state follows the same request order, including repeated reads.
            checks += [(t["name"], {}) for t in manifest["tools"]]
            checks += [("unknown_verification_tool", {})]
            errors = 0
            for name, args in checks:
                actual = call._rpc(
                    "tools/call",
                    {"name": name, "arguments": args},
                    time.monotonic() + 20,
                )
                wanted = server.call_result(local, name, args).model_dump(
                    mode="json", exclude_none=True, by_alias=True
                )
                assert actual.get("isError", False) == wanted.get(
                    "isError", wanted.get("is_error", False)
                ), (code, name, "isError")
                assert actual["content"] == wanted["content"], (
                    code,
                    name,
                    "content mismatch",
                )
                errors += bool(actual.get("isError"))
        results.append(
            {
                "id": code,
                "exercise": exercise,
                "planned_read_calls": len(checks) - 51,
                "empty_argument_calls": 50,
                "unknown_tool_calls": 1,
                "error_responses": errors,
                "passed": True,
            }
        )
        print(
            json.dumps({"completed": len(results), "total": len(bindings)}), flush=True
        )
    report = {
        "status": "passed_independent_automated_image_checks",
        "image_id": image,
        "repo_digests": info.get("RepoDigests"),
        "date": datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat(),
        "file_sha256": observed["hashes"],
        "private_pack_and_goldens_absent_from_image": True,
        "nonroot_user": info["Config"]["User"],
        "network": "none",
        "read_only": True,
        "tool_definitions_checked": 50,
        "manifest_fields_checked": list(expected),
        "runs": results,
        "all_passed": True,
        "actual_model_called": False,
        "database_modified": False,
        "db_env_checks_recorded": False,
        "real_write_calls": 0,
        "scope": "Scripted source parity for planned reads, empty-argument and unknown-tool responses. All new v0.3 bindings plus representative existing planned bindings and tool exercises. No candidate execution, human semantic approval, fake-write replay or DB approval.",
    }
    (PACK / "practice/docker_verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "passed": True,
                "sessions": len(results),
                "planned_reads": sum(r["planned_read_calls"] for r in results),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default=IMAGE)
    verify(parser.parse_args().image)
