"""Find tool-response rows that a dev task and a held task share.

Opening a dev task's tool responses to customers must not show rows a held task is solved from.
Every row a task's practice server can return is collected from the pack data
(v0.5 business_materials, or v0.2/v0.3 legacy_reads + new_tasks) and compared across splits.
Error-only rows (e.g. {"ok": false, "error": "permission_denied"}) are ignored.

Usage: python scripts/check_split_overlap.py packs/it_ops/<version> [...] [--json out.json]
Exit code 1 when any dev/held row is shared.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ERROR_KEYS = {"ok", "error", "reason", "retryable", "message", "status_code"}


def _rows(obj, out):
    if isinstance(obj, dict):
        leaf = {k: v for k, v in obj.items() if not isinstance(v, (dict, list))}
        if len(leaf) >= 2 and not set(leaf) <= ERROR_KEYS:
            out.add(json.dumps(leaf, sort_keys=True, ensure_ascii=False))
        for value in obj.values():
            _rows(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _rows(value, out)


def task_rows(pack_dir):
    pack_dir = Path(pack_dir)
    pack = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
    split = {t["code"]: t["split"] for t in pack["templates"]}
    tasks = {t["code"]: (t["template"], split[t["template"]]) for t in pack["tasks"]}
    data = pack_dir / "data"
    sources = {}
    if (data / "business_materials.json").exists():
        materials = json.loads((data / "business_materials.json").read_text(encoding="utf-8"))
        for code in tasks:
            sources[code] = {k: v for k, v in materials[code].items() if k not in ("policy", "rules")}
    else:
        new = json.loads((data / "new_tasks.json").read_text(encoding="utf-8"))
        legacy = json.loads((data / "legacy_reads.json").read_text(encoding="utf-8"))
        for code in tasks:
            sources[code] = new[code].get("tables", {}) if code in new else legacy[code]
    rows = {}
    for code, source in sources.items():
        found = set()
        _rows(source, found)
        rows[code] = found
    return tasks, rows


def overlaps(pack_dir):
    tasks, rows = task_rows(pack_dir)
    owners = defaultdict(set)
    for code, found in rows.items():
        for row in found:
            owners[row].add(code)
    pairs = defaultdict(lambda: {"dev_tasks": set(), "held_tasks": set(), "rows": set()})
    for row, codes in owners.items():
        dev = [c for c in codes if tasks[c][1] == "dev"]
        held = [c for c in codes if tasks[c][1] == "held"]
        for d in dev:
            for h in held:
                entry = pairs[(tasks[d][0], tasks[h][0])]
                entry["dev_tasks"].add(d)
                entry["held_tasks"].add(h)
                entry["rows"].add(row)
    return [
        {
            "dev_template": d,
            "held_template": h,
            "dev_tasks": sorted(v["dev_tasks"]),
            "held_tasks": sorted(v["held_tasks"]),
            "shared_rows": len(v["rows"]),
        }
        for (d, h), v in sorted(pairs.items())
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("packs", nargs="+", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = {str(p.name): overlaps(p) for p in args.packs}
    for name, found in report.items():
        print(f"{name}: {len(found)} dev/held pairs share tool-response rows")
        for r in found:
            print(f"  {r['dev_template']} -> {r['held_template']}: held {len(r['held_tasks'])} tasks, {r['shared_rows']} rows")
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if any(report.values()) else 0)


if __name__ == "__main__":
    main()
