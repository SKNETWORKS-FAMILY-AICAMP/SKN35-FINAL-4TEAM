"""Local customer MCP result assembly; not the persisted statistical report contract."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def build_customer_summary(rows):
    """Summarize gateway JSONL without exporting answers, conditions or raw traces."""
    groups = defaultdict(Counter)
    seen = set()
    environments = {
        "customer_stdio": "고객 stdio 서버 기준 — 서버는 재시작하지만 외부 자료 고정은 보증하지 않습니다.",
        "customer_http": "고객 HTTP 서버 기준 — 고정 자료 아님; 시행 사이 자료·상태가 달라질 수 있습니다.",
    }
    for row in rows:
        environment = row["practice_environment"]
        if environment not in environments or row.get("grading_mode") != "dev_rules_only":
            raise ValueError("고객 MCP의 로컬 규칙 채점 결과만 요약할 수 있습니다.")
        group = (row["pack_sha256"], environment, row["candidate"])
        key = (*group, row["task_code"], row["rep"])
        if key in seen:
            raise ValueError("동일 후보·문항·반복이 중복됩니다. 평가 실행별로 파일을 분리하세요.")
        seen.add(key)
        counts = groups[group]
        counts["total"] += 1
        reason = row.get("failure_reason")
        if row["run_outcome"] == "env_error":
            counts["environment_error"] += 1
        elif reason == "outside_tool_used":
            # The gateway records this separately from incorrect answers.
            counts["outside_tool_used"] += 1
        elif reason == "data_not_frozen":
            counts["unresolved"] += 1
            counts["data_not_frozen"] += 1  # subset of unresolved, not another trial
        elif row["run_outcome"] != "completed" or reason in {"truth_judge_required", "rule_undecidable", "out_of_scope"}:
            counts["unresolved"] += 1
        elif row.get("rule_success") is True:
            counts["passed"] += 1
        elif row.get("rule_success") is False:
            counts["failed"] += 1
        else:
            raise ValueError("규칙 채점 결과를 확인할 수 없습니다.")
    if not groups:
        raise ValueError("고객 평가 결과가 없습니다.")
    return {
        "kind": "local_customer_summary",
        "premises": [
            "로컬 규칙 채점 참고 결과입니다. 정식 통계 판정·채점기 검증·P-03 환경 검증을 대신하지 않습니다.",
            "게이트웨이 밖 도구 사용은 전체 관찰을 보증하지 않습니다. 감지된 외부 도구 사용은 오답과 별도 집계하며, 가상 쓰기는 실제 서비스 쓰기 결과가 아닙니다.",
            "자료 미고정(data_not_frozen)은 미판정에 포함하며 정답·오답으로 집계하지 않습니다.",
            "평가 한계(G0): 사용한 문항·도구·환경에 한정됩니다. 모델별 설정 적용 및 자료의 동일성을 보증하지 않습니다.",
        ],
        "groups": [
            {"pack_sha256": pack, "environment": environment, "environment_note": environments[environment],
             "candidate": candidate, **{key: counts[key] for key in
              ("total", "passed", "failed", "environment_error", "unresolved", "data_not_frozen", "outside_tool_used")}}
            for (pack, environment, candidate), counts in sorted(groups.items())
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="고객 평가 JSONL 파일")
    args = parser.parse_args()
    with args.results.open(encoding="utf-8") as source:
        summary = build_customer_summary(json.loads(line) for line in source if line.strip())
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
