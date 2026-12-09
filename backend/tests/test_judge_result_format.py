"""rc-1.14 output contract only; no model quality or paid API tests."""
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from slotagent.grading.pack_judge import (
    RESULT_FORMAT_EXAMPLES,
    RESULT_FORMAT_GUIDANCE,
    judge_messages,
    parse,
    system_prompt,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import run_role2_judge_smoke as smoke  # noqa: E402

FAIL_TYPES = ("intent", "plan_missing", "tool_choice", "argument", "tool_error", "info_missing", "order", "forbidden", "final_answer")


@pytest.mark.parametrize("example", RESULT_FORMAT_EXAMPLES)
def test_all_new_prompt_examples_are_valid_and_unchanged_by_parser(example):
    assert parse(json.dumps(example), "result_class", "rc-1.14") == example


@pytest.mark.parametrize("result", ("wrong_assertion", "ask_or_giveup"))
@pytest.mark.parametrize("stage", FAIL_TYPES)
def test_failure_contract_accepts_existing_nine_stage_values(result, stage):
    value = {"answer": result, "result_class": result, "first_fail_type": stage, "judge_status": "ok", "quote": "span 1"}
    assert parse(json.dumps(value), "result_class", "rc-1.14") == value
    assert stage in system_prompt("result_class", "rc-1.14")


@pytest.mark.parametrize("bad_stage", ("wrong_assertion", "ask_or_giveup", "correct", None))
def test_observed_failure_stage_errors_are_rejected_without_repair(bad_stage):
    value = {"answer": "wrong_assertion", "result_class": "wrong_assertion", "first_fail_type": bad_stage,
             "judge_status": "ok", "quote": "span 1"}
    original = json.dumps(value)
    for version in ("rc-1.13", "rc-1.14"):
        with pytest.raises(ValueError):
            parse(original, "result_class", version)
    assert json.loads(original) == value


@pytest.mark.parametrize("overrides", (
    {"answer": "undecidable"},
    {"answer": "undecidable", "judge_status": "undecidable"},
    {"judge_status": "undecidable"},
    {"answer": "wrong_assertion"},
))
def test_new_contract_rejects_inconsistent_answer_status_result_combinations(overrides):
    value = {**RESULT_FORMAT_EXAMPLES[0], **overrides}
    with pytest.raises(ValueError):
        parse(json.dumps(value), "result_class", "rc-1.14")


@pytest.mark.parametrize("mutation", ("extra", "missing", "array"))
def test_new_contract_requires_exactly_five_output_fields(mutation):
    value = dict(RESULT_FORMAT_EXAMPLES[0])
    if mutation == "extra":
        value["analysis"] = "not requested"
    elif mutation == "missing":
        del value["first_fail_type"]
    else:
        value = [value]
    with pytest.raises(ValueError):
        parse(json.dumps(value), "result_class", "rc-1.14")


@pytest.mark.parametrize("question,sha", (
    ("plan_steps", "d02338b8dca2310b6312c64c4aa42afa5f32241fc231501b467267b612fd76a5"),
    ("grounded", "97f90f4b27aae5dd7a5c9ed40739047ca4a5609770c900fede22d9a3ae471185"),
    ("appropriate", "7400319c45648eccd75e5f301b776afaad7694a2e3c2572a4612200f18409590"),
    ("result_class", "093538643ff2b6320fe7fbb51abeb361330f0324aebb5340dc80be4675355cba"),
))
def test_rc113_prompt_bytes_are_preserved_and_only_result_class_changes(question, sha):
    old = system_prompt(question, "rc-1.13")
    assert hashlib.sha256(old.encode()).hexdigest() == sha
    new = system_prompt(question, "rc-1.14")
    assert (old == new) == (question != "result_class")


def test_rc114_flows_through_messages_and_smoke_parser_without_paid_calls(tmp_path, monkeypatch):
    item = SimpleNamespace(judge_settings={"rubric_version": "rc-1.14"}, conditions=[], prompt="test", trace={"spans": [], "final_answer": "{}"})
    messages = judge_messages(item, "result_class", [])
    assert RESULT_FORMAT_GUIDANCE in messages[0]["content"]
    assert json.loads(messages[1]["content"])["rubric_version"] == "rc-1.14"

    def chat(**request):
        question = json.loads(request["messages"][1]["content"])["question"]
        # A legacy-accepted inconsistent combination must now fail in the runner too.
        bad = {**RESULT_FORMAT_EXAMPLES[0], "answer": "undecidable"}
        value = bad if question == "result_class" else {"answer": "yes", "quote": "test"}
        return SimpleNamespace(text=json.dumps(value), cost_krw=Decimal(0), in_tokens=1, out_tokens=1)

    monkeypatch.setattr(smoke, "ProviderModel", lambda: SimpleNamespace(chat=chat))
    result = smoke.run(tmp_path / "rc114.json", live=True, temporal_regression=True, rubric_version="rc-1.14", budget_krw=2000)
    failures = [r for r in result["rows"] if r["question"] == "result_class"]
    assert len(failures) == 6 and all(not r["format_valid"] for r in failures)
    assert result["summary"]["completed_calls"] == 18
    assert result["estimated_total_krw"] == "0"
