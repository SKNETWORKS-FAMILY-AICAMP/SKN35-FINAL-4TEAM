"""Opt-in real judge smoke test on synthetic traces and an isolated temporary DB."""

import hashlib
import json
import os
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

import pytest
from psycopg.types.json import Jsonb
from test_eng_pipeline import ISSUE_ARGS, NO_WRITE, answer, finished, info, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import FakeModel, ProviderModel, Reply, ToolCall
from slotagent.grading.eng_pipeline import grade
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import system_prompt, vote

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("use_real", [False, pytest.param(True, marks=pytest.mark.skipif(
    os.environ.get("PACK_JUDGE_LIVE") != "1", reason="Explicit opt-in required for paid API calls"))])
def test_small_real_judge_format_then_rule_integration(experiment, monkeypatch, use_real):
    conn, _ = experiment
    # Only this disposable fixture DB is changed; no project pack or production DB is used.
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("UPDATE sa_tasks SET prompt=%s", (
            'list_issues로 열린 이슈 번호를 확인하고 최종 답은 {"answer":[번호]} JSON 객체 하나로만 출력해 줘.',
        ))
    read = ToolCall("issues", "list_issues", json.dumps(ISSUE_ARGS))
    conn, data, run_id = prepare(experiment, NO_WRITE, info([145]), deps=[
        answer('{"answer":[145]}', read), answer('{"answer":[999]}', read),
    ])
    settings = {"schema_version": 1, "temperature": 0, "votes": 3,
                "questions": ["plan_steps", "grounded", "result_class"],
                "tiebreak_model": "gpt-4.1", "rubric_version": "rc-1.5"}
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("UPDATE sa_grading_runs SET judge_model='gpt-4.1-mini',judge_settings=%s WHERE grading_run_id=%s",
                     (Jsonb(settings), run_id))
    # Frozen team price assumptions, not a current provider invoice. GPT-4.1 uses 5x mini.
    for model, factor in [("gpt-4.1-mini", 1), ("gpt-4.1", 5)]:
        conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)", (
            "price." + model, Jsonb({"in_per_1k_krw": float(Decimal("0.53756") * factor),
                                    "out_per_1k_krw": float(Decimal("2.15024") * factor)}),
        ))
    report = {"kind": "synthetic_trace_real_judge_not_quality_calibration" if use_real else "fake_adapter_harness_check",
              "rubric_version": "rc-1.5",
              "format_preflight_passed": False, "rule_integration_passed": False,
              "judge_cost_cap_krw": 100, "calls": [], "verdicts": [],
              "judge_settings": settings,
              "prompt_sha256": {question: hashlib.sha256(system_prompt(question).encode("utf-8")).hexdigest()
                                for question in settings["questions"]},
              "price_policy": "frozen 2026-11-26 mini seed; gpt-4.1 estimated at 5x mini",
              "production_db_modified": False, "independent_human_review": False,
              "historical_pilot_regraded": False, "real_agent_model_run": False}
    replies = []
    real = ProviderModel() if use_real else FakeModel(replies)
    spent = Decimal(0)

    class LimitedModel:
        def chat(self, **request):
            nonlocal spent
            # UTF-8 byte count plus margin bounds these text-only requests conservatively.
            input_bound = len(json.dumps(request["messages"], ensure_ascii=False).encode("utf-8")) + 1024
            bound = request["price"].calculate(input_bound, request["max_tokens"])
            if len(report["calls"]) >= 24 or spent + bound > 100:
                raise ValueError("Small judge smoke test call/cost limit reached")
            if not use_real:
                payload = json.loads(request["messages"][1]["content"])
                if payload["question"] == "grounded":
                    observed = json.loads(payload["trace"]["spans"][0]["tool_result"])
                    failed = json.loads(payload["trace"]["final_answer"])["answer"] != [row["number"] for row in observed]
                else:
                    failed = any(row["gate"] and row["passed"] is False for row in payload["conditions"])
                result = "wrong_assertion" if failed else "correct"
                reply_data = {"answer": result if payload["question"] == "result_class" else ("no" if failed else "yes"),
                              "result_class": result, "first_fail_type": "final_answer" if failed else None,
                              "judge_status": "ok", "quote": "synthetic fixture span 1"}
                replies.append(Reply(text=json.dumps(reply_data), in_tokens=10, out_tokens=10))
            reply = real.chat(**request)
            spent += reply.cost_krw
            report["calls"].append({"question": json.loads(request["messages"][1]["content"])["question"],
                                    "model": request["model"], "response": reply.text,
                                    "in_tokens": reply.in_tokens, "out_tokens": reply.out_tokens,
                                    "cost_krw": str(reply.cost_krw)})
            return reply

    adapter = LimitedModel()
    monkeypatch.setattr("slotagent.grading.pack_judge.ProviderModel", lambda: adapter)

    def capture(c, item):
        if not report["format_preflight_passed"]:
            for question in settings["questions"]:
                parsed = vote(c, item, question, 1, item.judge_model, adapter)
                assert parsed["quote"] != "invalid_judge_response", (question, parsed)
            report["format_preflight_passed"] = True
        verdict = classify(c, item)
        report["verdicts"].append({"trial_id": item.trial_id, "conditions": [asdict(row) for row in item.conditions],
                                   **asdict(verdict)})
        return verdict

    try:
        grade(conn, run_id, classify=capture)
        assert finished(conn, run_id)
        rows = conn.execute("SELECT trial_id,success,judge_status FROM sa_trial_grades WHERE grading_run_id=%s ORDER BY trial_id",
                            (run_id,)).fetchall()
        assert [(row[1], row[2]) for row in rows] == [(True, "ok"), (False, "ok")], rows
        quotes = conn.execute("SELECT quote FROM sa_llm_votes WHERE grading_run_id=%s", (run_id,)).fetchall()
        assert all(json.loads(row[0])["quote"] != "invalid_judge_response" for row in quotes)
        ledger = conn.execute("SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE source='judge' AND experiment_id=%s",
                              (data["experiment"],)).fetchone()
        assert ledger == (len(report["calls"]), spent)
        report["rule_integration_passed"] = True
    finally:
        report["estimated_judge_cost_krw"] = str(spent)
        output = ROOT / ("tmp/pack_judge_live_1201.json" if use_real else "tmp/pack_judge_harness_1201.json")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
