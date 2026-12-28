"""BM25 오프라인 점검 (12/05, ①). 수정 가이드 태민 4절, 실험 탭 5장 6번.

후보 S 의 config_snapshot 으로 engine.tool_search.ToolSearch 를 만들고 dev 문항 문장을 질의로 넣어,
문항 유형의 필수 기능을 하는 github 조회 도구가 상위 top_k 안에 드는지 유형별로 셉니다.
정답 궤적·held 문항은 쓰지 않고, 결과를 보고 top_k 나 설명을 고치지 않습니다 (기록용).

실제 풀이에서 모델은 문항 문장이 아니라 자기가 만든 검색어를 씁니다. 이 값은 "문항 문장을 그대로 넣었을 때"의
기준선이고, S 결과의 한계 설명(도구 설명이 이름 수준)에만 씁니다.

실행 (backend 폴더에서):  uv run python ../scripts/check_bm25_offline.py [--out 결과.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_pilot_1205 as pilot  # noqa: E402

from slotagent.engine.tool_search import ToolSearch  # noqa: E402


def check() -> dict:
    spec = pilot.agent_spec()
    snap = pilot.snapshot(spec, pilot.components(spec)["S"])
    search = ToolSearch(snap)
    slot_caps = {t["name"]: set(t.get("capabilities") or []) for t in pilot.slot_tools(spec)}
    templates = {t["code"]: t for t in pilot.dev_templates()}
    tasks = [t for t in pilot.read(pilot.PACK / "pack.json")["tasks"] if t["template"] in templates]

    rows = defaultdict(lambda: {"tasks": 0, "needed": 0, "hit": 0, "all_hit": 0, "empty": 0})
    for task in tasks:
        need = {c for c in templates[task["template"]]["required_capabilities"] or []
                if any(c in caps for caps in slot_caps.values())}   # github 조회 자리 도구가 하는 기능만
        found = search.search(task["prompt"])
        got = {c for c in need if any(c in slot_caps[name] for name in found)}
        row = rows[task["template"]]
        row["tasks"] += 1
        row["needed"] += len(need)
        row["hit"] += len(got)
        row["all_hit"] += bool(need) and got == need
        row["empty"] += not found
    total = {k: sum(r[k] for r in rows.values()) for k in ("tasks", "needed", "hit", "all_hit", "empty")}
    return {"top_k": snap["tool_search"]["top_k"], "deferred": len(snap["tool_search"]["deferred"]),
            "templates": dict(sorted(rows.items())), "total": total,
            "capability_hit_rate": total["hit"] / total["needed"] if total["needed"] else None}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = check()
    print(f"검색 대상 {result['deferred']}개, top_k {result['top_k']}, dev 문항 {result['total']['tasks']}개")
    print(f"{'유형':45} 문항  필요기능  적중  전부적중  빈결과")
    for code, r in result["templates"].items():
        print(f"{code:45} {r['tasks']:4} {r['needed']:8} {r['hit']:5} {r['all_hit']:8} {r['empty']:6}")
    rate = result["capability_hit_rate"]
    print(f"필수 기능 적중률(기능 단위): {rate:.1%}" if rate is not None else "필수 기능 없음")
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("썼음:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
