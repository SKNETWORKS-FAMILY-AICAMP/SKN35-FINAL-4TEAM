"""Registered successful-path read ablations; no model, DB or tool execution.

This is a rule-gate proxy, not a proof of minimal tools across all valid paths or
of truth-judge requirements. Detailed output is internal held authoring material.
"""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from audit_pack350_read_gates import grade, read, remove_reads
from slotagent.packs.loader import pack_content_hash


def task_measure(job):
    task, goldens, tools, hidden_s, hidden_f = job
    access = {t["name"]: t["access"] for t in tools}
    paths = []
    for path, trace in goldens:
        assert grade(task, trace, tools)["success"], path
        required = []
        names = {s["name"] for s in trace["spans"] if s["kind"] == "tool" and access.get(s["name"]) == "read"}
        for name in sorted(names):
            seqs = {s["seq"] for s in trace["spans"] if s["kind"] == "tool" and s["name"] == name}
            if not grade(task, remove_reads(trace, seqs), tools)["success"]:
                required.append(name)
        paths.append({"path": path, "required_reads": required, "hidden_f": sorted(set(required) & hidden_f),
                      "hidden_s": sorted(set(required) & hidden_s)})
    best = min(paths, key=lambda r: (len(r["hidden_f"]), r["path"]))
    return {"task_code": task["code"], "template": task["template"], "minimum_f": len(best["hidden_f"]),
            "minimum_s": min(len(r["hidden_s"]) for r in paths), "paths": paths}


def measure(root):
    root = Path(root)
    pack, manifest = read(root / "pack.json"), read(root / "practice/servers.json")
    hidden_s = {t["name"] for t in manifest["tools"] if (t["service"], t["access"]) == ("github", "read")}
    hidden_f = hidden_s - {"get_business_context"}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    selected = [t for t in pack["tasks"] if splits[t["template"]] == "held"]
    jobs = [(t, [(g["trace"], read(root / g["trace"])) for g in pack["golden"]
                 if g["task_code"] == t["code"] and g["kind"] in {"success", "alt_success"}],
             manifest["tools"], hidden_s, hidden_f) for t in selected]
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(task_measure, jobs, chunksize=5))
    return {"pack_content_hash": pack_content_hash(pack), "fixture_hash": manifest["fixture_hash"],
            "tasks": len(rows), "successful_paths": sum(len(r["paths"]) for r in rows), "github_read_tools": len(hidden_s),
            "f_hidden_tools": len(hidden_f), "distribution_f": dict(sorted(Counter(r["minimum_f"] for r in rows).items())),
            "distribution_s": dict(sorted(Counter(r["minimum_s"] for r in rows).items())),
            "at_least_two_f": sum(r["minimum_f"] >= 2 for r in rows), "model_calls": 0, "db_accessed": False,
            "method": "minimum across registered success/alt_success paths of single-name read ablation rule-gate failures",
            "limitations": ["No claim about every unregistered path, redundant-source combinations or LLM truth judgments.",
                            "Two hidden tool names do not imply two search calls."], "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = measure(args.pack.resolve())
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False), flush=True)
