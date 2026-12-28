"""Targeted bounded-retry rerun; same limits as the preserved dev4 experiment."""

import argparse
from pathlib import Path

from build_pack_retry_rules import CODE, DEST
from revise_pack_v03 import read, write
from run_pack_fair_comparison import ProviderModel, prepare, run_trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output directory")
    model = "gpt-4.1-mini-2025-04-14"
    plan = prepare(DEST, model=model)
    plan["tasks"] = [t for t in plan["tasks"] if t["code"] == CODE]
    plan["scope"] = "DEV_ISSUE_NOTIFY-005 only, single and multi once; no merged dev4/dev5 performance score"
    args.output.mkdir(parents=True)
    write(args.output / "plan.json", plan)
    if not args.execute:
        return
    task = next(t for t in read(DEST / "pack.json")["tasks"] if t["code"] == CODE)
    summary = []
    for mode in ("single", "multi"):
        print("Starting retry / " + mode, flush=True)
        result = run_trial(DEST, task, mode, ProviderModel(), model=model)
        path = f"{CODE}.{mode}.1.json"
        write(args.output / path, result)
        summary.append({k: v for k, v in result.items() if k not in {"snapshot", "trace", "model_calls", "handoffs"}} | {"file": path})
        write(args.output / "results.json", summary)
        print(f"Saved {mode}: rule_success={result['rule_success']}, calls={result['provider_calls']}", flush=True)
    plan.update(real_candidates_run=True, actual_trials=2, execution_status="completed")
    write(args.output / "plan.json", plan)


if __name__ == "__main__":
    main()
