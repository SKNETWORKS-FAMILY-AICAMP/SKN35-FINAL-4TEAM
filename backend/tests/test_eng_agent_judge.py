"""① 외부 에이전트 결과에 ②의 판정기 붙이기. 모델은 가짜입니다."""

import json
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_eng_gateway import connect  # noqa: F401  (scripts 경로를 넣음)

import eng_agent_judge as judge  # isort: skip
from slotagent.engine.eng_gateway import ReadOnlyPack, _grade

SEEDS = Path(__file__).parents[1] / "db/seeds"


class Model:
    def __init__(self, grounded="yes"):
        self.calls, self.grounded = [], grounded

    def chat(self, **kw):
        question = json.loads(kw["messages"][1]["content"])["question"]
        self.calls.append((question, kw["model"], kw["seed"]))
        answer = {"answer": "correct", "result_class": "correct", "first_fail_type": None, "judge_status": "ok", "quote": "q"}
        if question != "result_class":
            answer = {"answer": self.grounded if question == "grounded" else "yes", "quote": "q"}
        return SimpleNamespace(text=json.dumps(answer), cost_krw=Decimal(1))


@pytest.fixture(scope="module")
def case():
    """규칙을 통과했고 판정기가 정하는 골든 하나로 만든 시행."""
    root = judge.PACKS / "v0.5-350-1218"
    pack = ReadOnlyPack(root, writes=True)
    for golden in json.loads((root / "pack.json").read_text(encoding="utf-8"))["golden"]:
        if golden["task_code"] not in pack.tasks or golden["kind"] != "success":
            continue
        trace = json.loads((root / golden["trace"]).read_text(encoding="utf-8"))
        graded = _grade(pack.task(golden["task_code"]), trace, pack.tools, True)
        if graded["failure_reason"] == "truth_judge_required":
            return pack, {"trial_id": "t", "task_code": golden["task_code"], "trace": trace, "run_outcome": "completed",
                          "conditions": {str(k): v for k, v in graded["conditions"].items()},
                          "undecided": {str(k): v for k, v in graded["undecided"].items()}}
    raise AssertionError("판정기가 정하는 골든이 없습니다.")


def run(case, model, cap=1000):
    saved = []
    judge.judge_rows([case[1]], case[0], saved.append, adapter=model, cap_krw=Decimal(cap))
    return saved[0]


def test_votes_follow_the_official_settings(case):
    model = Model()
    line = run(case, model)
    assert line["verdict"]["result_class"] == "correct" and line["cost_krw"] == 9
    assert model.calls == [(q, "gpt-4.1" if q == "grounded" else "gpt-4.1-mini", n)
                           for q in ("plan_steps", "grounded", "result_class") for n in (1, 2, 3)]


def test_unsupported_claims_overturn_a_rule_pass(case):
    assert run(case, Model(grounded="no"))["verdict"]["result_class"] == "wrong_assertion"


def test_cost_cap_stops_before_the_call(case):
    model = Model()
    with pytest.raises(RuntimeError, match="비용 상한"):
        run(case, model, cap=0)
    assert model.calls == []


def test_changed_grading_is_refused(case):
    pack, row = case
    seq = next(iter(row["conditions"]))
    with pytest.raises(ValueError, match="저장된 결과와 다릅니다"):
        run((pack, {**row, "conditions": {**row["conditions"], seq: False}, "undecided": {}}), Model())


def test_settings_match_the_database_seeds():
    text = (SEEDS / "0011_judge_rc115.sql").read_text(encoding="utf-8")
    assert json.loads(re.search(r"'(\{\"schema_version\".*\})'", text)[1]) == judge.SETTINGS
    assert f'\'"{judge.MODEL}"\'' in (SEEDS / "0002_pack_it_ops_judge.sql").read_text(encoding="utf-8")


def test_only_trials_the_judge_decides_are_sent_and_old_files_are_refused(tmp_path, monkeypatch):
    pack = ReadOnlyPack(judge.PACKS / "v0.5-350-1218", writes=True)
    rows = [{"trial_id": str(n), "failure_reason": reason, "rule_success": reason is None, "run_outcome": "completed",
             "pack_sha256": pack.sha256} for n, reason in enumerate((None, "truth_judge_required", "rule_failed"))]
    results, out, sent = tmp_path / "r.jsonl", tmp_path / "o.jsonl", []
    results.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    monkeypatch.setattr(judge, "excluded", lambda row, checked: None)
    monkeypatch.setattr(judge, "judge_rows", lambda todo, *a, **k: sent.extend(r["trial_id"] for r in todo))
    args = [str(results), "--pack-version", "v0.5-350-1218", "--out", str(out)]
    judge.main(args)
    assert sent == ["1"]   # 규칙으로 정한 성공과 실패는 부르지 않음
    old = {k: v for k, v in judge.identity().items() if k != "method"}
    out.write_text(json.dumps({"trial_id": "1", "judge": old, "cost_krw": 0}), encoding="utf-8")
    with pytest.raises(SystemExit):
        judge.main(args)
