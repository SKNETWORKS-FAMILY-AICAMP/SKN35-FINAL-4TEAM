"""② 검토 전용: 명시적 JSON 사실을 관측 필드에 연결한다. 제품 판정에는 미연결."""

import fnmatch
import json
import math
from dataclasses import dataclass, field

from slotagent.common import contracts
from slotagent.common.llm import storage_text
from slotagent.grading.eng_rules import RulePolicyRequired, read_answer_json


@dataclass(frozen=True)
class Binding:
    tool: str
    field: str
    records_path: str = ""
    args_include: dict = field(default_factory=dict)
    subjects: dict = field(default_factory=dict)
    record_equals: dict = field(default_factory=dict)
    record_contains: dict = field(default_factory=dict)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _json(raw):
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 65536:
        raise ValueError("unsupported_json_size")
    value = json.loads(raw, object_pairs_hook=_object)
    pending = [value]
    count = 0
    while pending:
        count += 1
        if count > 4096:
            raise ValueError("json_node_limit")
        node = pending.pop()
        if isinstance(node, float) and not math.isfinite(node):
            raise ValueError("nonfinite_json_number")
        if isinstance(node, dict):
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    storage_text(value)
    return value


def _equal(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _escape(key):
    return key.replace("~", "~0").replace("/", "~1")


def pointer(value, path):
    if not isinstance(path, str) or (path and not path.startswith("/")):
        raise ValueError("invalid_json_pointer")
    for token in path.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            if not token.isdecimal() or (len(token) > 1 and token.startswith("0")):
                raise ValueError("invalid_array_pointer")
            value = value[int(token)]
        else:
            value = value[token]
    return value


def extract_claims(final_answer):
    """값만 추출한다. 문항의 요구나 암묵적 작업 완료를 주장에 추가하지 않는다."""
    answer = _json(final_answer)
    try:
        # Keep diagnostic resource limits, then enforce the same numeric/depth boundary as submission and strict grading.
        answer = read_answer_json(final_answer)
    except RulePolicyRequired as exc:
        raise ValueError(exc.code) from None
    if not isinstance(answer, dict) or not answer:
        raise ValueError("structured_answer_required")
    claims = []
    for key, value in answer.items():
        path = "/" + _escape(key)
        if isinstance(value, list) and value:
            claims.extend({"path": path + "/" + str(index), "value": member} for index, member in enumerate(value))
        else:
            claims.append({"path": path, "value": value})
    if len(claims) > 256:
        raise ValueError("claim_limit")
    return answer, claims


def _check_claim(claim, answer, trace, binding, trusted_tools):
    sources = [tool for tool in trusted_tools if tool.get("name") == binding.tool]
    if len(sources) != 1 or sources[0].get("access") != "read":
        return "undecidable", [], "source_not_trusted_read"
    try:
        subjects = {key: pointer(answer, path) for key, path in binding.subjects.items()}
    except (KeyError, IndexError, TypeError, ValueError):
        return "undecidable", [], "subject_not_explicit_in_answer"
    if any(key in subjects and not _equal(subjects[key], value) for key, value in binding.record_equals.items()):
        return "undecidable", [], "conflicting_subject_binding"
    subjects = {**binding.record_equals, **subjects}
    unknown = False
    for span in trace["spans"]:
        if span["kind"] != "tool" or span["name"] != binding.tool:
            continue
        args = span.get("tool_args", {})
        if not all(key in args and _equal(args[key], value) for key, value in binding.args_include.items()):
            continue
        if span.get("error"):
            unknown = True
            continue
        try:
            records = pointer(_json(span.get("tool_result")), binding.records_path)
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            unknown = True
            continue
        if not isinstance(records, list):
            unknown = True
            continue
        if claim["value"] == [] and isinstance(claim["value"], list):
            if not records:
                return "supported", [{"span_seq": span["seq"], "result_pointer": binding.records_path, "value": []}], None
            if subjects or binding.record_contains:
                unknown = True
            continue
        for index, record in enumerate(records):
            if not isinstance(record, dict) or any(key not in record for key in subjects):
                unknown = True
                continue
            if not all(_equal(record[key], value) for key, value in subjects.items()):
                continue
            if any(key not in record or not isinstance(record[key], list) for key in binding.record_contains):
                unknown = True
                continue
            if not all(all(any(_equal(value, member) for member in record[key]) for value in required)
                       for key, required in binding.record_contains.items()):
                continue
            if binding.field not in record:
                unknown = True
                continue
            if _equal(record[binding.field], claim["value"]):
                return "supported", [{"span_seq": span["seq"],
                                      "result_pointer": f"{binding.records_path}/{index}/{_escape(binding.field)}",
                                      "value": record[binding.field]}], None
    return ("undecidable" if unknown else "unsupported"), [], "no_verified_observation"


def ground_claims(trace, bindings, trusted_tools, *, trace_complete=True):
    """bindings는 검토용 의미 대응이다. 정답 값을 넣지 않고 미지원 주장은 성공으로 만들지 않는다."""
    try:
        contracts.validate("trace", trace)
        seqs = [span["seq"] for span in trace["spans"]]
        if len(seqs) != len(set(seqs)):
            raise ValueError("duplicate_span_seq")
        answer, claims = extract_claims(trace.get("final_answer"))
    except (ValueError, TypeError, KeyError, RecursionError):
        return {"answer": "undecidable", "claims": [], "reason": "unsupported_or_invalid_answer_trace"}
    results = []
    for claim in claims:
        candidates = [binding for path, binding in bindings.items() if fnmatch.fnmatchcase(claim["path"], path)]
        if not trace_complete:
            state, evidence, reason = "undecidable", [], "trace_incomplete"
        elif len(candidates) != 1 or isinstance(claim["value"], dict) or (
            isinstance(claim["value"], list) and claim["value"]
        ):
            state, evidence, reason = "undecidable", [], "missing_or_ambiguous_claim_binding"
        else:
            state, evidence, reason = _check_claim(claim, answer, trace, candidates[0], trusted_tools)
        results.append({**claim, "state": state, "evidence": evidence, "reason": reason})
    states = {row["state"] for row in results}
    verdict = "no" if "unsupported" in states else ("undecidable" if "undecidable" in states else "yes")
    return {"answer": verdict, "claims": results, "reason": None}
