"""① S′ 초안: 실험 2(dev, A·S·B 1,098시행) 읽기 전용 내보내기에서 A 대 S 갈림을 진단하고,
S 가 진 짝에서 S 에게 안 보였던 원인 도구(not_searched·not_found_by_search)를 always_loaded 로 올립니다.

- orchestrator.diagnose.diagnose·improve.promote 를 그대로 씁니다 (LLM 없음, 설명 안 바꿈). DB 를 안 씁니다.
- dev 문항만 읽습니다. held 문항이 하나라도 섞이면 멈춥니다 (held 열람이 되므로).
- 저장·등록하지 않습니다. 사람 확인 뒤 등록하고, held 계획을 만들기 전에 고정합니다.

  uv run python ../scripts/make_s_prime_1209.py <experiment_2_readonly.json> --out <폴더>
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]

import run_pilot_1205 as pilot  # noqa: E402

from slotagent.common import checks  # noqa: E402
from slotagent.orchestrator import diagnose, improve  # noqa: E402


def trials_from_export(export: dict) -> list[dict]:
    """내보내기 → diagnose 입력. diagnose.load_trials 와 같은 칸 (채점한 시도의 도구 span 만)."""
    label = {c["experiment_candidate_id"]: c for c in export["candidates"]}
    tasks = {t["task_id"]: t for t in export["tasks"]}
    if held := sorted({t["code"] for t in tasks.values() if t["split"] != "dev"}):
        raise SystemExit(f"dev 가 아닌 문항이 있습니다 (held 열람 방지): {held[:5]}")
    out = []
    for x in export["trials"]:
        trial, grade, trace = x["trial"], x["grade"], x["trace"]
        cand, task = label[trial["experiment_candidate_id"]], tasks[trial["task_id"]]
        if trace.get("attempt", trial["attempt"]) != trial["attempt"]:
            raise SystemExit(f"trial {trial['trial_id']}: trace 시도와 채점 시도가 다릅니다")
        calls = [{"seq": s["seq"], "name": s["name"], "error": s.get("error") is not None,
                  "error_code": diagnose.error_code(s.get("tool_result")) if s.get("error") is not None else None,
                  "found": (s.get("attributes") or {}).get("tool_search.found"),
                  "query": s["tool_args"].get("query") if s["name"] == diagnose.SEARCH else None}
                 for s in trace["spans"] if s["kind"] == "tool"]
        out.append({"trial_id": trial["trial_id"], "attempt": trial["attempt"], "label": cand["label"],
                    "task": task["code"], "template": task["template_code"], "rep": trial["rep"],
                    "success": grade["success"] if grade else None,
                    "fail_type": grade.get("first_fail_type") if grade else None,
                    "deferred": (cand["config_snapshot"].get("tool_search") or {}).get("deferred", []),
                    "snapshot": cand["config_snapshot"], "calls": calls})
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("export")
    parser.add_argument("--out", required=True, help="결과 폴더 (저장소 밖)")
    args = parser.parse_args(argv)
    raw = Path(args.export).read_bytes()
    export = json.loads(raw)

    spec = pilot.agent_spec()
    s = pilot.components(spec)["S"]
    recorded = next(c for c in export["candidates"] if c["label"] == "S")["config_snapshot"]["tool_search"]
    mine = pilot.snapshot(spec, s)["tool_search"]
    if (sorted(recorded["deferred"]), recorded["top_k"]) != (sorted(mine["deferred"]), mine["top_k"]):
        raise SystemExit("실험 2 의 S 구성과 지금 스크립트의 S 구성이 다릅니다")

    diag = diagnose.diagnose(trials_from_export(export), baseline="A", candidate="S")
    result = improve.promote(s, diag, "S")
    report = {"source": {"file": Path(args.export).name, "sha256": hashlib.sha256(raw).hexdigest(),
                         "experiment_id": export["experiment"]["experiment_id"]},
              "status": result["status"], "focus": result["focus"],
              "causes": {name: items for name, items in improve.causes(diag, "S").items() if name in result["focus"]},
              "diagnosis": {k: diag[k] for k in ("pairs", "diverging", "unexplained", "uncovered", "ungraded")}}
    if result["status"] == "draft":
        draft = result["draft"]
        snap = pilot.snapshot(spec, draft)
        scope = checks.template_scope(snap["tools"], pilot.dev_templates())
        report["draft"] = draft
        report["deferred_left"] = len(snap["tool_search"]["deferred"])
        report["dev_out_of_scope"] = sorted(c for c, v in scope.items() if v != "in_scope")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "s_prime_1209.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "diagnosis_a_vs_s_1209.json").write_text(json.dumps(diag, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in ("status", "focus", "deferred_left", "dev_out_of_scope", "diagnosis")},
                     ensure_ascii=False, indent=1))
    return 0 if result["status"] == "draft" else 1


if __name__ == "__main__":
    raise SystemExit(main())
