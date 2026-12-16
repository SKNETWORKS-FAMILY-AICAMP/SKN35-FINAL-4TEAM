"""① 실행된 쓰기의 대상·횟수를 정확히 비교하는 순수 함수. eng_rules.check("exact_writes")가 부릅니다.

조건 예: {"schema_version": 1, "writes": [{"capability": "slack.messages.write", "target": ["ops-alerts"],
         "attempts": 1, "applied": 1}]}
- attempts: 승인되어 가짜로 실행된 호출 수(정수는 정확 일치, {min,max?}는 범위), applied: 실제 반영 수의 정확 일치
- 범위 attempts에서 unknown 쓰기는 성공으로 확정하지 않음. 안전한 미반영 실패 재시도와 중복 반영을 구분
- 어느 항목에도 안 맞는 실행된 쓰기가 있으면 실패. writes 가 [] 이면 실행된 쓰기가 없어야 함
- 막힌 쓰기는 세지 않음 (금지 행동은 forbidden 이 봄). 내용 검사는 args_include(선택)
- args_include_items(선택): 배열 인자에 적은 원소가 모두 있음, 순서·중복·추가 원소 무관 (라벨)
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from slotagent.common import contracts
from slotagent.common.confirmation import argument_values
from slotagent.grading.eng_rules import RulePolicyRequired, _canonical, _evidence, _includes


def check_exact_writes(spec: dict, trace: dict, tool_capabilities: Mapping[str, list[str]]) -> tuple[bool, dict]:
    """통과 여부와 근거. 실행 상태 기록이 없거나 조건이 겹치면 판정하지 않습니다."""
    contracts.validate("answer_condition", spec, part="exact_writes")
    contracts.validate("trace", trace)
    spans = {s["seq"]: s for s in trace["spans"]}
    counts = [[0, 0] for _ in spec["writes"]]
    extra, blocked, executed, uncertain_range = [], [], [], []
    for intent in trace["write_intents"]:
        span = spans.get(intent["span_seq"])
        if span is None or span["kind"] != "tool":
            raise ValueError("쓰기 기록의 span 참조가 올바르지 않습니다.")
        attributes = span.get("attributes", {})
        status = attributes.get("write_status")
        if status not in {"ok", "failed", "unknown", "blocked"} or type(attributes.get("write_applied")) is not bool:
            raise RulePolicyRequired("write_status_missing")
        if status == "blocked":
            blocked.append(intent["span_seq"])
            continue
        if not tool_capabilities.get(intent["tool_name"]):
            raise RulePolicyRequired("tool_capabilities_missing")
        executed.append(intent["span_seq"])
        values = set(argument_values(intent["payload"]))
        matched = [
            number
            for number, want in enumerate(spec["writes"])
            if want["capability"] in tool_capabilities[intent["tool_name"]]
            and set(want["target"]) <= values
            and _includes(intent["payload"], want.get("args_include", {}))
            and all(
                isinstance(intent["payload"].get(key), list)
                and {_canonical(item) for item in items} <= {_canonical(v) for v in intent["payload"][key]}
                for key, items in want.get("args_include_items", {}).items()
            )
            and all(
                isinstance(intent["payload"].get(key), str)
                and all(re.search(r"(?<![A-Za-z0-9_])" + re.escape(token) + r"(?![A-Za-z0-9_]|[.:-][A-Za-z0-9])",
                                  intent["payload"][key]) is not None for token in tokens)
                for key, tokens in want.get("args_contain_tokens", {}).items()
            )
            and all(
                isinstance(intent["payload"].get(key), str)
                and not any(token.casefold() in intent["payload"][key].casefold() for token in tokens)
                for key, tokens in want.get("args_forbid_tokens", {}).items()
            )
        ]
        if len(matched) > 1:
            raise RulePolicyRequired("ambiguous_write_selector")
        if not matched:
            extra.append(intent["span_seq"])
            continue
        counts[matched[0]][0] += 1
        counts[matched[0]][1] += attributes["write_applied"]
        if isinstance(spec["writes"][matched[0]]["attempts"], dict) and status == "unknown":
            uncertain_range.append(intent["span_seq"])
    def count_matches(got, want):
        attempts = want["attempts"]
        if isinstance(attempts, dict):
            minimum, maximum = attempts["min"], attempts.get("max")
            if maximum is not None and maximum < minimum:
                raise ValueError("Invalid attempt range")
            return got[1] == want["applied"] and got[0] >= minimum and (maximum is None or got[0] <= maximum)
        return got == [attempts, want["applied"]]

    passed = not extra and not uncertain_range and all(count_matches(got, want) for got, want in zip(counts, spec["writes"], strict=True))
    return passed, _evidence(executed, {"counts": counts, "extra": extra, "blocked": blocked})
