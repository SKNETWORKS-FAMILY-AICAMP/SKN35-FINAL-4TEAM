"""Prepare or explicitly execute local single/team comparisons. Default makes no model calls."""

import argparse
import copy
import hashlib
import json
import sys
import time
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_rebuild_pilot import hashes
from pack_public_interface import apply_public_interface
from revise_pack_v03 import module, read, write
from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import ModelError, Price, ProviderModel
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import RulePolicyRequired, check, submitted_seq
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev3"


class CandidateModel:
    """Single agent or independent researcher -> executor conversations, one shared write proxy."""

    def __init__(self, delegate, mode, read_names, max_calls, max_steps=60):
        self.delegate, self.mode, self.read_names, self.max_calls = delegate, mode, set(read_names), max_calls
        self.is_fake = delegate.is_fake
        self.ledger, self.handoffs = [], []
        self.executor_start, self.executor_base = None, None
        self.max_steps, self.tool_steps = max_steps, 0

    def _call(self, role, request, replies):
        if len(self.ledger) >= self.max_calls or len(self.ledger) + self.tool_steps >= self.max_steps:
            raise ModelError("agent_max_steps")
        try:
            reply = self.delegate.chat(**request)
        except ModelError as exc:
            self.ledger.append({"role": role, "error": exc.reason, "usage_known": False})
            raise
        self.ledger.append({"role": role, "model": reply.model, "in_tokens": reply.in_tokens,
                            "out_tokens": reply.out_tokens, "cost_krw": str(reply.cost_krw), "usage_known": True,
                            "output": reply.text, "tool_calls": [c.as_dict() for c in reply.tool_calls]})
        replies.append(reply)
        if len(self.ledger) + self.tool_steps + len(reply.tool_calls) > self.max_steps:
            raise ModelError("agent_max_steps")
        return reply

    def chat(self, **request):
        original = copy.deepcopy({k: v for k, v in request.items() if k != "price"}) | {"price": request["price"]}
        replies = []
        self.tool_steps = sum(m["role"] == "tool" for m in original["messages"])
        started = time.monotonic()
        if self.mode == "single":
            return self._call("single", original, replies)
        if self.executor_start is None:
            research = copy.deepcopy({k: v for k, v in original.items() if k != "price"}) | {"price": original["price"]}
            research["messages"][0]["content"] += "\n당신은 조사 담당입니다. 제공된 조회 도구로 필요한 업무 자료·운영 규칙을 확인하고, 확인된 사실과 출처를 실행 담당에게 전달하세요. 쓰기는 실행 담당이 합니다."
            research["tools"] = [t for t in research["tools"] if t["function"]["name"] in self.read_names]
            research["require_tool"] = False
            reply = self._call("researcher", research, replies)
            if reply.tool_calls or reply.finish_reason != "stop":
                return reply
            observations = [{"tool_call_id": m.get("tool_call_id"), "content": m.get("content")}
                            for m in original["messages"] if m["role"] == "tool"]
            handoff = {"from": "researcher", "to": "executor", "message": reply.text, "tool_observations": observations}
            self.handoffs.append(handoff)
            self.executor_start = len(original["messages"])
            self.executor_base = [copy.deepcopy(original["messages"][0]), copy.deepcopy(original["messages"][1]),
                                  {"role": "user", "content": "조사 담당의 공개 작업 인계:\n" + json.dumps(handoff, ensure_ascii=False)}]
            self.executor_base[0]["content"] += "\n당신은 실행 담당입니다. 전달된 사실과 도구 근거를 검토하고 필요한 추가 조회·승인·실행을 수행하여 원래 요청을 완료하세요."
        execution = original
        execution["messages"] = copy.deepcopy(self.executor_base) + copy.deepcopy(original["messages"][self.executor_start:])
        execution["timeout_sec"] -= time.monotonic() - started
        if execution["timeout_sec"] <= 0:
            raise ModelError("timeout_wall_clock")
        reply = self._call("executor", execution, replies)
        # The engine records one response for a handoff step; charge both real calls.
        return replace(reply, in_tokens=sum(r.in_tokens for r in replies), out_tokens=sum(r.out_tokens for r in replies),
                       cost_krw=sum((r.cost_krw for r in replies), Decimal(0)),
                       duration_sec=sum(r.duration_sec for r in replies), wait_sec=sum(r.wait_sec for r in replies),
                       api_retries=sum(r.api_retries for r in replies), api_429=sum(r.api_429 for r in replies))


def run_trial(root, task, mode, delegate, *, model, provider="openai", max_calls=20, max_steps=60,
              timeout_sec=180, max_tokens=2048, price=None, prices_known=False, seed=None, diagnostic_reviews=None):
    root = Path(root)
    server = module("fair_live_server", root / "practice/server.py")
    runtime = module("fair_live_runtime", root / "reference/runtime.py")
    runtime.ROOT = ROOT
    data = server.PackData(task["code"], root)
    snap = runtime.snapshot(root)
    snap["tools"] = list(data.tools.values())
    snap["write_tools"] = [t["name"] for t in snap["tools"] if t["access"] == "write"]
    snap["model"].update(name=model, provider=provider, temperature=0)
    snap["runtime"].update(max_steps=max_steps, timeout_sec=timeout_sec, max_output_tokens=max_tokens, max_api_retries=0)
    snap = apply_public_interface(snap, data)
    candidate = CandidateModel(delegate, mode, [t["name"] for t in snap["tools"] if t["access"] == "read"], max_calls, max_steps)

    def call_tool(name, args, seconds):
        from slotagent.engine.write_proxy import ToolExecutionError

        result = server.call_result(data, name, args)
        text = "\n".join(c.text for c in result.content)
        if result.is_error:
            raise ToolExecutionError(text)
        return text

    trace = run_agent(snap, task["prompt"], task["seed"] if seed is None else seed,
                      Dependencies(candidate, call_tool, price or Price()),
                      prereg=read(ROOT / "contracts/examples/experiment.json")["prereg"],
                      confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario")).trace
    # Preserve charges for a researcher reply even when the following executor call errors.
    known = [row for row in candidate.ledger if row["usage_known"]]
    trace["usage"].update(in_tokens=sum(row["in_tokens"] for row in known), out_tokens=sum(row["out_tokens"] for row in known),
                          cost_krw=float(sum((Decimal(row["cost_krw"]) for row in known), Decimal(0))))
    values, pending = {}, []
    for condition in task["conditions"]:
        try:
            values[str(condition["seq"])] = check(condition["kind"], condition["spec"], trace,
                                                   **from_tools(snap["tools"], task.get("confirmation")))[0]
        except RulePolicyRequired as exc:
            values[str(condition["seq"])] = None
            pending.append({"condition": condition["seq"], "reason": exc.code})
    needs_truth = checks.requires_truth_judge(task["conditions"]) or data.manifest.get("interface", {}).get("final_review_required", False)
    complete_usage = all(row["usage_known"] for row in candidate.ledger)
    rule_success = trace["run_outcome"] == "completed" and all(
        values[str(c["seq"])] is True for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"]))
    confirmed_failure = any(values[str(c["seq"])] is False for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"]))
    protocol_required = data.manifest.get("interface", {}).get("submission") == "submit_answer"
    try:
        protocol_success = not protocol_required or bool(trace["final_answer"] and submitted_seq(trace, trace["final_answer"]))
    except RulePolicyRequired:
        protocol_success = False
    from pack_collaboration_diagnostics import diagnose

    return {"task_code": task["code"], "candidate": mode,
            "collaboration_diagnostics": diagnose(mode, candidate.handoffs, trace, diagnostic_reviews),
            "execution_kind": "scripted_reference" if candidate.is_fake else "live_provider",
            "snapshot_hash": canonical_hash(snap), "snapshot": snap, "trace": trace,
            "conditions": values, "rule_success": rule_success, "protocol_success": protocol_success,
            "work_rule_status": "failed" if confirmed_failure else "undetermined" if pending else "passed" if rule_success else "incomplete",
            "success": (False if trace["run_outcome"] != "completed" or confirmed_failure or not protocol_success
                else None if pending or needs_truth else rule_success),
            "truth_review_required": needs_truth, "pending": pending,
            "provider_calls": len(candidate.ledger), "model_calls": candidate.ledger, "handoffs": candidate.handoffs,
            "usage_complete": complete_usage, "cost_measured": prices_known and complete_usage,
            "cost_krw": trace["usage"]["cost_krw"] if prices_known and complete_usage else None}


def prepare(root=PACK, *, model=None, provider="openai", reps=1, max_calls=20, max_steps=60, timeout_sec=180, max_tokens=2048):
    pack, _, _ = read_pack(root)
    manifest = read(Path(root) / "practice/servers.json")
    implementation = ["scripts/run_pack_fair_comparison.py", "scripts/pack_fair_environment.py", "scripts/pack_public_interface.py",
                      "scripts/pack_collaboration_diagnostics.py",
                      "backend/src/slotagent/engine/loop.py", "contracts/schemas/common.schema.json",
                      "backend/src/slotagent/grading/eng_json_evidence.py", "backend/src/slotagent/grading/eng_rules.py",
                      "backend/src/slotagent/grading/eng_writes.py", "backend/src/slotagent/common/confirmation.py",
                      "backend/src/slotagent/common/checks.py",
                      "contracts/schemas/answer_condition.schema.json", "contracts/schemas/confirmation.schema.json"]
    return {"pack_version": pack["pack_version"]["version"], "pack_content_hash": pack_content_hash(pack),
            "implementation_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in implementation},
            "files_sha256": hashes(Path(root)), "model": model, "provider": provider, "reps": reps,
            "public_interface": manifest.get("interface", {}),
            "budget_per_trial": {"provider_calls": max_calls, "engine_steps": max_steps, "timeout_sec": timeout_sec, "max_output_tokens": max_tokens},
            "tasks": [{"code": t["code"], "prompt": t["prompt"], "tools": manifest["task_tools"][t["code"]]} for t in pack["tasks"]],
            "candidates": {"single": "one agent", "multi": "independent researcher and executor conversations; shared engine fake-write proxy"},
            "reset": "fresh model conversations, tool environment and write ledger per task/candidate/repetition",
            "real_candidates_run": False, "truth_review_required": True,
            "limits": [f"only these {len(pack['tasks'])} dev tasks, not general fairness or rankings", "shared engine adapter, not independent external CLI verification"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=PACK)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="Actually call the configured provider; can incur costs")
    parser.add_argument("--model")
    parser.add_argument("--provider", default="openai", choices=["openai", "anthropic", "google", "deepseek"])
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--max-calls", type=int, default=20)
    parser.add_argument("--max-steps", type=int, default=60)
    parser.add_argument("--timeout-sec", type=int, default=180)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--input-price", type=Decimal, help="KRW per 1000 input tokens")
    parser.add_argument("--output-price", type=Decimal, help="KRW per 1000 output tokens")
    args = parser.parse_args()
    if min(args.reps, args.max_calls, args.max_steps, args.timeout_sec, args.max_tokens) < 1:
        parser.error("Budgets and repetitions must be positive")
    if args.execute and not args.model:
        parser.error("--execute requires an explicit --model")
    if (args.input_price is None) != (args.output_price is None):
        parser.error("Provide both prices or neither")
    if args.output.exists():
        parser.error("Choose a new output directory; previous results are preserved")
    plan = prepare(args.pack, model=args.model, provider=args.provider, reps=args.reps,
                   max_calls=args.max_calls, max_steps=args.max_steps, timeout_sec=args.timeout_sec, max_tokens=args.max_tokens)
    args.output.mkdir(parents=True)
    write(args.output / "plan.json", plan)
    if not args.execute:
        print("Prepared only; no model calls: " + str(args.output / "plan.json"))
        return
    pack, _, _ = read_pack(args.pack)
    summary = []
    for rep in range(args.reps):
        # Counterbalance candidate order across repetitions; every trial gets fresh state.
        for task in pack["tasks"]:
            for mode in (("single", "multi") if rep % 2 == 0 else ("multi", "single")):
                print(f"Starting {task['code']} / {mode} / repetition {rep + 1}", flush=True)
                trial = run_trial(args.pack, task, mode, ProviderModel(), model=args.model, provider=args.provider,
                                  max_calls=args.max_calls, max_steps=args.max_steps, timeout_sec=args.timeout_sec,
                                  max_tokens=args.max_tokens, price=Price(args.input_price or Decimal(0), args.output_price or Decimal(0)),
                                  prices_known=args.input_price is not None, seed=task["seed"] + rep)
                path = args.output / f"{task['code']}.{mode}.{rep + 1}.json"
                write(path, trial)
                summary.append({k: v for k, v in trial.items() if k not in {"snapshot", "trace", "model_calls", "handoffs"}} | {"file": path.name})
                write(args.output / "results.json", summary)
                print(f"Saved {path.name}: rule_success={trial['rule_success']}, provider_calls={trial['provider_calls']}", flush=True)
    plan.update(real_candidates_run=True, execution_status="completed", actual_trials=len(summary))
    write(args.output / "plan.json", plan)
    print("Finished; actual model versions, costs and pending truth reviews are recorded.")


if __name__ == "__main__":
    main()
