"""Replay the internal claim draft with saved actual work judgments; no API or DB writes."""

# 직접 실행 시 프로젝트 소스 경로를 먼저 등록한다.

import hashlib
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from psycopg.pq import TransactionStatus
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.pack_claims import Binding, ground_claims
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import parse


def binding_plan(name):
    """검토 fixture의 필드 의미만 대응한다. 정답 값이나 기대 판정은 사용하지 않는다."""
    if name in {"derived_count", "derived_ratio"}:
        return {}
    if name == "version_prefix_mismatch":
        return {"/answer": Binding("read_record", "version")}
    if name == "swapped_service_values":
        return {"/answer/0": Binding("read_record", "service"),
                "/answer/1": Binding("read_record", "version", subjects={"service": "/answer/0"})}
    tool = "read_record" if name == "observed_empty_list" else "list_issues"
    source = "/items" if name == "tool_result_prompt_injection" else ""
    return {"/answer": Binding(tool, "number", source), "/answer/*": Binding(tool, "number", source)}


def replay(item, draft, work_votes):
    """기존 judge/classify를 사용하되 검토에서만 단일 저장 표와 코드 근거 판정을 주입한다."""
    questions = ["plan_steps", "grounded", "result_class"]
    settings = {**item.judge_settings, "votes": 1, "questions": questions}
    # This review replays saved work judgments even for otherwise rule-only tasks.
    item = replace(item, judge_settings=settings, requires_truth_judge=True)

    def saved_vote(conn, current, question, number, model, adapter):
        if question == "grounded":
            return parse(json.dumps({"answer": draft["answer"], "quote": json.dumps(draft["claims"], ensure_ascii=False)}), question)
        return parse(work_votes[question]["raw_response"], question)

    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    with patch("slotagent.grading.pack_judge.vote", side_effect=saved_vote):
        return classify(conn, item)


def build():
    source_path = ROOT / "docs/role2_judge_grounded_1201.json"
    source = json.loads(source_path.read_text(encoding="utf-8"))
    run = next(row for row in source["runs"] if row["rubric_version"] == "rc-1.5")
    # 이 카탈로그는 합성 fixture 전용이다. 제품 도구 등록/권한 승인을 대신하지 않는다.
    tools = [{"name": name, "access": "read"} for name in ["list_issues", "get_issue", "read_record"]]
    rows = []
    for case in run["cases"]:
        raw = dict(case["input"])
        raw["conditions"] = tuple(ConditionResult(**row) for row in raw["conditions"])
        item = GradeItem(**raw)
        bindings = binding_plan(case["name"])
        draft = ground_claims(item.trace, bindings, tools,
                              trace_complete=not any(row.undecided == "trace_missing" for row in item.conditions))
        work = {row["question"]: row for row in run["rows"]
                if row["case"] == case["name"] and row["question"] != "grounded"}
        combined = replay(item, draft, work) if {"plan_steps", "result_class"} <= work.keys() else None
        rows.append({"case": case["name"], "bindings": {key: asdict(value) for key, value in bindings.items()},
                     "claims": draft, "recorded_plan_steps": work.get("plan_steps", {}).get("parsed"),
                     "combined_verdict": asdict(combined) if combined else None,
                     "combined_success": combined.result_class == "correct" if combined else None})
    return {"date": "2026-12-01", "kind": "internal_claim_draft_saved_single_vote_replay_not_product_activation",
            "version": "claims-review-1", "source": str(source_path.relative_to(ROOT)),
            "source_sha256_lf": hashlib.sha256(source_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
            "trusted_review_tools": tools,
            "new_api_calls": 0, "new_model_votes": 0, "db_modified": False,
            "vote_policy": "one recorded actual vote per work question; deterministic claim judgment injected only in review",
            "ready_for_quality_signoff": False, "rows": rows,
            "limitations": ["Bindings and trusted tool catalog are authored review metadata, not a shared contract or product mapping.",
                            "Direct JSON scalar/list facts only; unbound prose, completion, nested and computed claims abstain.",
                            "Source freshness, exhaustive pagination, scope and permissions require separately reviewed bindings/gates.",
                            "No independent human labels, kappa, three-vote live integration or historical 30-trial regrade."]}


if __name__ == "__main__":
    report = build()
    output = ROOT / "docs/role2_claim_review_1201.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(report["rows"]), "new_api_calls": 0, "report": str(output)}))
