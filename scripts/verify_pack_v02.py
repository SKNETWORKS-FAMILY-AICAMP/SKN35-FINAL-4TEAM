"""Verify actual Docker MCP reads with engine-fake writes; never calls a paid model or DB."""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.2"
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(PACK / "reference"))

from runtime import TOOLS, grade, replay  # noqa: E402
from slotagent.engine.eng_stdio import StdioTools  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(image):
    image_id = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    ).stdout.strip()
    pack, plans = read(PACK / "pack.json"), read(PACK / "reference/plans.json")
    training = read(PACK / "reference/tool_exercises.json")
    tasks = [
        t for t in pack["tasks"] if t["code"] in plans and t["code"].endswith("-001")
    ]
    bindings = [(t, plans[t["code"]], False) for t in tasks]
    bindings += [(entry["task"], entry["plan"], True) for entry in training.values()]
    results = []
    for task, plan, exercise in bindings:
        binding = "--exercise-id" if exercise else "--task-code"
        command = [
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
            image_id,
            binding,
            task["code"],
        ]
        reads = [t for t in TOOLS if t["access"] == "read"]
        manifest = read(PACK / "practice/servers.json")
        expected = {
            key: manifest[key]
            for key in (
                "server_id",
                "version",
                "fixture_hash",
                "legacy_fixture_hash",
                "exercise_fixture_hash",
            )
        }
        with StdioTools(
            command,
            reads,
            timeout_sec=20,
            startup_timeout_sec=30,
            expect_manifest=expected,
        ) as call:
            trace = replay(task, plan, call_tool=call, exercise=exercise)
        assert trace["run_outcome"] == "completed", task["code"]
        if not exercise:
            assert grade(task, trace)["success"], task["code"]
        assert all(w["user_confirmed"] for w in trace["write_intents"]), task["code"]
        results.append(
            {
                "id": task["code"],
                "exercise": exercise,
                "actual_mcp_reads": sum(
                    s["kind"] == "tool" and s["name"] in {t["name"] for t in reads}
                    for s in trace["spans"]
                ),
                "fake_writes": len(trace["write_intents"]),
                "passed": True,
            }
        )
    # Inspect the image without mounting the repository or exposing an engine/database socket.
    probe = "from pathlib import Path; p=Path('/workspace/packs/it_ops/v0.2'); assert not (p/'pack.json').exists(); assert not (p/'golden').exists(); assert not (p/'reference/plans.json').exists(); assert not (p/'reference/tool_exercises.json').exists()"
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--entrypoint",
            "python",
            image_id,
            "-c",
            probe,
        ],
        check=True,
        timeout=20,
    )
    report = {
        "image_id": image_id,
        "date": datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat(),
        "runs": results,
        "all_passed": True,
        "actual_model_called": False,
        "db_env_checks_recorded": False,
        "database_modified": False,
        "private_pack_and_goldens_absent_from_image": True,
        "scope": "new ten representative tasks and seven independent tool exercises, not all 212 model trials",
    }
    (PACK / "practice/docker_verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "sessions": len(results),
        "reads": sum(r["actual_mcp_reads"] for r in results),
        "fake_writes": sum(r["fake_writes"] for r in results),
        "all_passed": True,
        "image_id": image_id,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="slotagent-it-ops-practice:v0.2")
    args = parser.parse_args()
    print(json.dumps(verify(args.image)))
