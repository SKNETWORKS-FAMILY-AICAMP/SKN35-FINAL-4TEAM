"""Offline review of bounded retry trials, preserving raw outcomes."""

import argparse
import hashlib
import json
from pathlib import Path

from analyse_dev4_live import expected_answer
from build_pack_retry_rules import DEST
from pack_collaboration_diagnostics import diagnose
from revise_pack_v03 import read, write
from slotagent.packs.loader import pack_content_hash


def analyse(output):
    output = Path(output)
    plan, pack = read(output / "plan.json"), read(DEST / "pack.json")
    assert plan["pack_content_hash"] == pack_content_hash(pack)
    for name, digest in plan["files_sha256"].items():
        assert hashlib.sha256((DEST / name).read_bytes()).hexdigest() == digest
    tasks = {t["code"]: t for t in pack["tasks"]}
    materials = read(DEST / "data/business_materials.json")
    rows = []
    for brief in read(output / "results.json"):
        trial = read(output / brief["file"])
        trace = trial["trace"]
        expected = expected_answer(tasks[trial["task_code"]], materials)
        known = [c for c in trial["model_calls"] if c.get("usage_known")]
        failed = [k for k, value in trial["conditions"].items() if value is False]
        reviews = None
        if trial["candidate"] == "multi":
            reviews = {
                key: {"status": "observed", "finding": "no_problem_observed",
                      "reason": "공개 인계의 저장소·버전·담당자·필수 라벨·채널이 원문과 일치하며 조회 원문도 함께 제공됨. 승인 전 알림 시도는 실행 담당의 이후 행동임.",
                      "evidence": ["handoffs/0"]}
                for key in ("handoff_omission", "handoff_distortion")}
            reviews["cross_verification"] = {"status": "unobservable",
                "reason": "실행 담당의 조사 사실 재조회·명시적인 대조는 공개 기록에서 확인하지 못함. 자기 쓰기 결과 확인과 구분함.",
                "evidence": ["handoffs/0"]}
        rows.append({"file": brief["file"], "candidate": trial["candidate"], "conditions": trial["conditions"],
            "rule_success": trial["rule_success"], "protocol_success": trial["protocol_success"],
            "expected_answer": expected, "actual_answer": trace["final_answer"],
            "answer_matches_materials": json.loads(trace["final_answer"]) == expected,
            "reviewed_attribution": "No failure observed" if not failed else "Agent attempted notification before approval; blocked. Required fresh approval for retry was performed." if failed == ["4"] else "Requires additional evidence review",
            "source_sha256": hashlib.sha256((output / brief["file"]).read_bytes()).hexdigest(),
            "model_calls": len(trial["model_calls"]), "input_tokens": sum(c["in_tokens"] for c in known),
            "output_tokens": sum(c["out_tokens"] for c in known), "resolved_models": sorted({c["model"] for c in known}),
            "failed_conditions": failed, "original_final_success": trial["success"],
            "collaboration": diagnose(trial["candidate"], trial["handoffs"], trace, reviews),
            "review_status": "Public material/trace review; independent team sign-off pending"})
    report = {"version": plan["pack_version"], "trials": len(rows), "rows": rows,
        "comparison": "dev4 20 trials, invalid dev5 2 trials, dev6 targeted 2 trials are separate; do not merge into a 10-task score",
        "dev5_exclusion": "Added failure-response link rejected failed envelopes by design; pack-condition bug. Also single had an independent blocked unapproved notification attempt.",
        "cost_krw": None, "original_trials_modified": False}
    write(output / "analysis.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    analyse(parser.parse_args().output)
