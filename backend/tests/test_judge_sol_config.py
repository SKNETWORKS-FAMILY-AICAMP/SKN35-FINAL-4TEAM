"""New judge request forwarding, historic defaults and seed provenance, without APIs/DB."""
import json
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from slotagent.common import contracts
from slotagent.grading import pack_judge
from slotagent.grading.eng_pipeline import GradeItem
from slotagent.grading.judge_config import MODEL, SETTINGS


@pytest.mark.parametrize("current", [False, True])
def test_database_vote_forwards_new_runtime_and_preserves_historic_defaults(monkeypatch, current):
    old = {"schema_version": 1, "temperature": 0, "votes": 3,
           "questions": ["plan_steps", "grounded", "result_class"], "rubric_version": "rc-1.15"}
    item = GradeItem(1, 1, "request", {"spans": []}, "completed", (), False, False, MODEL, SETTINGS if current else old)
    requests, saved = [], []
    data = {"answer": "yes", "quote": "observed"}

    class Conn:
        def execute(self, sql, params=None):
            result = None
            if "SELECT quote" in sql:
                result = (json.dumps(data),) if saved else None
            elif "SELECT setting_id" in sql:
                result = (1, {"in_per_1k_krw": 2.6878, "out_per_1k_krw": 13.439})
            elif "SELECT experiment_id" in sql:
                result = (1,)
            elif "SELECT experiment_budget_krw" in sql:
                result = (None, 0)
            elif "INSERT INTO sa_llm_votes" in sql:
                saved.append(params)
            return SimpleNamespace(fetchone=lambda: result, fetchall=lambda: [])

    def chat(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(text=json.dumps(data), in_tokens=10, out_tokens=5, cost_krw=Decimal("0.1"))

    monkeypatch.setattr(pack_judge.queue, "transaction", lambda conn: nullcontext())
    assert pack_judge.vote(Conn(), item, "grounded", 1, MODEL, SimpleNamespace(chat=chat))["answer"] == "yes"
    request = requests[0]
    assert request["max_tokens"] == (8000 if current else 1200)
    assert request["timeout_sec"] == (300 if current else 60)
    assert request.get("reasoning_effort") == ("medium" if current else None)
    assert request["temperature"] == (1 if current else 0)
    assert request["model"] == MODEL and request["max_api_retries"] == 0


def test_agreed_contract_and_historical_seed_preservation():
    contracts.validate("grading", SETTINGS, part="judge_settings")
    assert MODEL == SETTINGS["grounded_model"] == SETTINGS["tiebreak_model"] == "gpt-6.2-sol"
    assert SETTINGS["rubric_version"] == "rc-1.15" and SETTINGS["votes"] == 3
    root = Path(__file__).resolve().parents[2]
    assert '"grounded_model":"gpt-4.1"' in (root / "backend/db/seeds/0011_judge_rc115.sql").read_text(encoding="utf-8")
    for key, invalid in (("max_output_tokens", 0), ("timeout_sec", 0), ("reasoning_effort", "invalid")):
        with pytest.raises(ValueError):
            contracts.validate("grading", {**SETTINGS, key: invalid}, part="judge_settings")
