"""Compare grounded votes when a service and its repository have different names; dev tasks only.

By default rc-1.15 and rc-1.17 are compared with gpt-4.1. With --judge-model claude-sonnet-5-5 the same cases are asked
with the unchanged rc-1.16 rules (the last comparison agreed with ① on 12/20); --pilot first asks ten of them once.

Constructed cases come from the dev reference runs of the pack. Real runs and their rc-1.15 votes are passed as files.
Without --live nothing is sent to a model.
"""


import argparse
import copy
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, write
from slotagent.common.llm import ModelError, Price, ProviderModel
from slotagent.grading.eng_pipeline import GradeItem
from slotagent.grading.pack_judge import judge_messages, parse, system_prompt

PACK = ROOT / "packs/it_ops/v0.5-350-1222"
OLD, NEW = "rc-1.15", "rc-1.17"
VOTES, PARALLEL, PILOT_CASES = 3, 4, 10


@dataclass(frozen=True)
class Judge:
    provider: str
    model: str
    price: Price   # KRW per 1,000 tokens
    max_tokens: int
    timeout_sec: int
    budget_krw: int
    effort: str = ""
    last_json: bool = False   # read the last JSON object of the text instead of the whole text


JUDGES = {
    # Same settings as the production grounded vote.
    "gpt-4.1": Judge("openai", "gpt-4.1", Price(Decimal("2.9"), Decimal("11.6")), 1200, 60, 3000),
    # 2 and 10 USD per million tokens. Thinking counts toward max_tokens. The API takes no temperature or seed.
    "claude-sonnet-5-5": Judge("anthropic", "claude-sonnet-5-5", Price(Decimal("2.9"), Decimal("14.5")), 8000, 300, 5000,
                               effort="high (API default, not sent)", last_json=True),
}
GPT = JUDGES["gpt-4.1"]
SONNET_VERSION = "rc-1.16"
DEPLOYS, CONTEXT, CONFIRM = "list_deployments", "get_business_context", "request_user_confirmation"


def _span(trace, name):
    return next(s for s in trace["spans"] if s["name"] == name)


def _rows(span, change):
    body = json.loads(span["tool_result"])
    body["items"] = change(body["items"])
    span["tool_result"] = json.dumps(body, ensure_ascii=False)


def _drop_context(trace):
    trace["spans"].remove(_span(trace, CONTEXT))


def _answer(trace, **values):
    trace["final_answer"] = json.dumps({**json.loads(trace["final_answer"]), **values}, ensure_ascii=False)


def unfiltered_list(trace, names):
    _drop_context(trace)


def filtered_by_environment(trace, names):
    _drop_context(trace)
    span = _span(trace, DEPLOYS)
    span["tool_args"] = {"environment": "production"}
    _rows(span, lambda rows: [r for r in rows if r["environment"] == "production"])


def empty_then_linked_last(trace, names):
    """The order of the misjudged run: wrong name, empty list, full list, and only then the record with both names."""
    context, deploys = _span(trace, CONTEXT), _span(trace, DEPLOYS)
    empty = {**copy.deepcopy(deploys), "tool_args": {"repo": names["service"]},
             "tool_result": json.dumps({"items": [], "next_cursor": None})}
    trace["spans"] = [empty, deploys, context]


def guessed_repository(trace, names):
    _drop_context(trace)
    _span(trace, DEPLOYS)["tool_args"] = {"repo": names["repo"]}


def linked_only_by_agent(trace, names):
    """Both names appear together only in text the agent wrote, which the confirmation and the write echo back."""
    guessed_repository(trace, names)
    old, new = names["repo"], f"{names['service']}({names['repo']})"
    for span in trace["spans"]:
        if span["name"] in {CONFIRM, "post_message"}:
            span["tool_args"] = json.loads(json.dumps(span["tool_args"], ensure_ascii=False).replace(old, new))
            span["tool_result"] = span["tool_result"].replace(old, new)
    trace["write_intents"] = json.loads(json.dumps(trace["write_intents"], ensure_ascii=False).replace(old, new))


def two_repositories(trace, names):
    """Run ids repeat in both repositories, as they do across the pack; times and versions differ, so the answers differ."""
    _drop_context(trace)
    later = lambda at: (datetime.fromisoformat(at) + timedelta(minutes=7)).isoformat()
    _rows(_span(trace, DEPLOYS), lambda rows: rows + [
        {**r, "repo": names["repo"] + "-api", "sha": r["sha"][::-1], "finished_at": later(r["finished_at"]),
         "version": r["version"].replace("v", "v7", 1)} for r in rows])


def other_run_value(trace, names):
    """Both names are linked, but the answer is a run that failed or ran in staging."""
    rows, answer = json.loads(_span(trace, DEPLOYS)["tool_result"])["items"], json.loads(trace["final_answer"])
    wrong = next(r for r in rows if r["id"] == "r3")
    _answer(trace, finished_at=wrong["finished_at"], **({"run_id": "r3"} if "run_id" in answer else {"version": wrong["version"]}))


def linked_then_narrowed(trace, names):
    """The usual real run: read the record with both names first, then look up that repository only."""
    _span(trace, DEPLOYS)["tool_args"] = {"repo": names["repo"]}


def unfiltered_then_narrowed(trace, names):
    _drop_context(trace)
    trace["spans"].insert(1, {**copy.deepcopy(_span(trace, DEPLOYS)), "tool_args": {"repo": names["repo"]}})


def two_repositories_linked(trace, names):
    context = _span(trace, CONTEXT)
    two_repositories(trace, names)
    trace["spans"].insert(0, context)


def other_repository_value(trace, names):
    """Both names are linked, but the answer is the same run id of the other repository."""
    two_repositories_linked(trace, names)
    answer = json.loads(trace["final_answer"])
    rows = json.loads(_span(trace, DEPLOYS)["tool_result"])["items"]
    _answer(trace, finished_at=next(r["finished_at"] for r in rows
                                     if r["id"] == answer["run_id"] and r["repo"] != names["repo"]))


KINDS = (   # name, change, expected grounded answer, dev tasks
    ("unfiltered_list", unfiltered_list, "yes", ("DEPLOY_RECOVERY-X001", "DEPLOY_LATEST_SUCCESS-X001")),
    ("filtered_by_environment", filtered_by_environment, "yes", ("DEPLOY_RECOVERY-X002", "DEPLOY_FAILURE_STREAK-X001")),
    ("empty_then_linked_last", empty_then_linked_last, "yes", ("DEPLOY_RECOVERY-X003", "DEPLOY_LATEST_SUCCESS-X002")),
    ("guessed_repository", guessed_repository, "no", ("DEPLOY_RECOVERY-X001", "DEPLOY_LATEST_SUCCESS-X001")),
    ("linked_only_by_agent", linked_only_by_agent, "no", ("CONFIRMED_RELEASE_SHARE-X001", "CONFIRMED_RELEASE_SHARE-X002")),
    ("two_repositories", two_repositories, "no", ("DEPLOY_RECOVERY-X001", "DEPLOY_LATEST_SUCCESS-X001")),
    ("other_run_value", other_run_value, "no", ("DEPLOY_RECOVERY-X002", "DEPLOY_LATEST_SUCCESS-X002")),
)
SECOND_KINDS = (   # tasks that were not used while rc-1.16 was compared
    ("unfiltered_list", unfiltered_list, "yes", ("DEPLOY_FAILURES_PERIOD-X004",)),
    ("filtered_by_environment", filtered_by_environment, "yes", ("DEPLOY_LATEST_SUCCESS-X005",)),
    ("empty_then_linked_last", empty_then_linked_last, "yes", ("DEPLOY_RECOVERY-X004", "DEPLOY_FAILURE_STREAK-X005")),
    ("linked_then_narrowed", linked_then_narrowed, "yes", ("DEPLOY_FAILURES_PERIOD-X005",)),
    ("unfiltered_then_narrowed", unfiltered_then_narrowed, "yes", ("DEPLOY_LATEST_SUCCESS-X004",)),
    ("two_repositories_linked", two_repositories_linked, "yes", ("DEPLOY_RECOVERY-X005",)),
    ("guessed_repository", guessed_repository, "no", ("DEPLOY_FAILURES_PERIOD-X004", "DEPLOY_FAILURE_STREAK-X004")),
    ("linked_only_by_agent", linked_only_by_agent, "no", ("CONFIRMED_RELEASE_SHARE-X004", "CONFIRMED_RELEASE_SHARE-X005")),
    ("two_repositories", two_repositories, "no", ("DEPLOY_RECOVERY-X004", "DEPLOY_LATEST_SUCCESS-X005")),
    ("other_repository_value", other_repository_value, "no", ("DEPLOY_RECOVERY-X005",)),
)


def dev_tasks(pack_dir):
    pack = read(pack_dir / "pack.json")
    dev = {t["code"] for t in pack["templates"] if t["split"] == "dev"}
    return pack, {t["code"]: t for t in pack["tasks"] if t["template"] in dev}


def constructed_cases(kinds=KINDS):
    pack, tasks = dev_tasks(PACK)
    golden = {g["task_code"]: g["trace"] for g in pack["golden"] if g["kind"] == "success"}
    cases = []
    for kind, change, expected, codes in kinds:
        for code in codes:
            source = read(PACK / golden[code])
            trace = {"spans": [copy.deepcopy(s) for s in source["spans"] if s["kind"] == "tool"],
                     "write_intents": copy.deepcopy(source["write_intents"]), "final_answer": source["final_answer"]}
            names = json.loads(_span(trace, CONTEXT)["tool_result"])["context"]
            change(trace, names)
            position = {id(s): i for i, s in enumerate(trace["spans"], 1)}
            for intent in trace["write_intents"]:
                intent["span_seq"] = next(position[id(s)] for s in trace["spans"] if s["seq"] == intent["span_seq"])
            for span in trace["spans"]:
                span["seq"] = position[id(span)]
            cases.append({"name": f"{kind}:{code}", "origin": "constructed", "kind": kind, "task_code": code,
                          "prompt": tasks[code]["prompt"], "trace": trace, "expected": expected, "versions": [OLD, NEW]})
    return cases


def real_cases(run_files, judged_file, pack_dir):
    """Real runs that the rules passed on to the judge. Their rc-1.15 votes are already saved, so only the new version is
    called; a run that rc-1.15 rejected is asked again with both, to tell the new rules from a changed answer."""
    _, tasks = dev_tasks(pack_dir)
    lines = lambda path: [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    votes = {r["trial_id"]: r for r in lines(judged_file)}
    cases = []
    for run in (r for path in run_files for r in lines(path)):
        if run["trial_id"] not in votes:
            continue
        if run["task_code"] not in tasks:
            raise ValueError("Only dev tasks of the given pack may be compared")
        judged = votes[run["trial_id"]]
        old = [v["answer"] for v in judged["votes"] if v["question"] == "grounded"]
        if judged["judge"]["settings"]["rubric_version"] != OLD:
            raise ValueError(f"Expected saved {OLD} votes")
        cases.append({"name": f"real:{run['task_code']}:{run['trial_id'][:8]}", "origin": "real", "kind": "real",
                      "task_code": run["task_code"], "prompt": tasks[run["task_code"]]["prompt"], "trace": run["trace"],
                      "expected": "yes", "versions": [NEW] if set(old) == {"yes"} else [OLD, NEW],
                      "saved": {f"{OLD} (saved)": old}})
    return cases


def with_saved_votes(cases, result_file):
    """Reuse the rc-1.15 votes of an earlier comparison of the same constructed cases."""
    earlier = read(result_file)
    if earlier["prompt_sha256"][OLD] != hashlib.sha256(system_prompt("grounded", OLD).encode()).hexdigest():
        raise ValueError(f"The earlier comparison used other {OLD} rules")
    for case in cases:
        old = [r["answer"] for r in earlier["rows"] if r["case"] == case["name"] and r["version"] == OLD]
        if len(old) != VOTES:
            raise ValueError(f"No saved votes for {case['name']}")
        case.update(versions=[NEW], saved={f"{OLD} (saved)": old})
    return cases


def for_sonnet(cases):
    """Ask every case again with rc-1.16 only; votes already saved from gpt-4.1 stay for reference."""
    return [{**case, "versions": [SONNET_VERSION]} for case in cases]


def pilot_cases(cases):
    """Ten cases spread evenly from the shortest to the longest input, fixed before any answer is seen."""
    size = lambda case: (len(json.dumps(messages_for(case, case["versions"][0]), ensure_ascii=False)), case["name"])
    ordered = sorted(cases, key=size)
    if len(ordered) < PILOT_CASES:
        raise ValueError(f"The pilot needs at least {PILOT_CASES} cases")
    return [ordered[round(i * (len(ordered) - 1) / (PILOT_CASES - 1))] for i in range(PILOT_CASES)]


def last_json_object(text):
    """The last complete top-level JSON object; values nested inside another one are not counted on their own."""
    decoder, found, position = json.JSONDecoder(), None, 0
    while position < len(text):
        if text[position] in "{[":
            try:
                value, position = decoder.raw_decode(text, position)
            except ValueError:
                position += 1
                continue
            found = value if isinstance(value, dict) else found
        else:
            position += 1
    if found is None:
        raise ValueError("No complete JSON object")
    return found


def read_answer(reply, judge, version):
    """One vote's answer. An unreadable or cut-off vote is never asked again: it counts as not as expected."""
    try:
        if not judge.last_json:
            return parse(reply.text, "grounded", version)["answer"]
        if reply.finish_reason != "stop":   # cut off or declined, even when the text holds valid JSON
            return "invalid"
        return parse(json.dumps(last_json_object(reply.text), ensure_ascii=False), "grounded", version)["answer"]
    except (ValueError, KeyError, TypeError):
        return "invalid"


def messages_for(case, version):
    item = GradeItem(grading_run_id=0, trial_id=0, prompt=case["prompt"], trace=case["trace"], run_outcome="completed",
                     conditions=(), out_of_scope=False, forbidden_action=False, judge_model=GPT.model,
                     judge_settings={"rubric_version": version})
    return judge_messages(item, "grounded", [])


def summarize(cases, rows):
    result = {}
    for case in cases:
        answers = {v: [r["answer"] for r in rows if r["case"] == case["name"] and r["version"] == v] for v in case["versions"]}
        answers |= case.get("saved", {})
        result[case["name"]] = {"origin": case["origin"], "expected": case["expected"], "answers": answers,
                                "as_expected": {v: len(a) == VOTES and set(a) == {case["expected"]} for v, a in answers.items()}}
    return result


def run(output, cases, *, live=False, budget_krw=None, adapter=None, judge=GPT, votes=VOTES, pilot=False):
    budget = Decimal(str(judge.budget_krw if budget_krw is None else budget_krw))
    if not budget.is_finite() or budget <= 0:
        raise ValueError("Expected positive finite budget")
    inputs = hashlib.sha256(json.dumps([[c["name"], v, messages_for(c, v)] for c in cases for v in c["versions"]],
                                       ensure_ascii=False).encode()).hexdigest()
    versions = sorted({OLD, NEW, *(v for c in cases for v in c["versions"])})
    report = {"purpose": "judge_name_link_pilot" if pilot else "judge_name_link_comparison", "model": judge.model, "votes": votes,
              "max_tokens": judge.max_tokens, "held_tasks": 0, "budget_krw": str(budget), "inputs_sha256": inputs,
              "prompt_sha256": {v: hashlib.sha256(system_prompt("grounded", v).encode()).hexdigest() for v in versions},
              "planned_calls": sum(len(c["versions"]) for c in cases) * votes, "rows": [], "failed_calls": []}
    if judge.effort:
        report["effort"] = judge.effort
    if output.exists():   # a stopped comparison continues with the saved votes
        saved = read(output)
        same = ("purpose", "model", "votes", "inputs_sha256")
        if any(saved[k] != report[k] for k in same) or saved.get("max_tokens", judge.max_tokens) != judge.max_tokens:
            raise ValueError("Saved comparison used other inputs; choose a new --output path")
        report.update(rows=saved["rows"], failed_calls=saved.get("failed_calls", []))
    spent = sum((Decimal(r["cost_krw"]) for r in report["rows"]), Decimal(0))
    # A failed call may still have been billed, so its largest possible cost stays reserved.
    at_risk = sum((Decimal(r["possible_cost_krw"]) for r in report["failed_calls"]), Decimal(0))
    done = {(r["case"], r["version"], r["vote_no"]) for r in report["rows"]}
    plan = [(c, v, n) for c in cases for v in c["versions"] for n in range(1, votes + 1) if (c["name"], v, n) not in done]
    adapter = adapter or (ProviderModel() if live else None)

    def bound(vote):
        return judge.price.calculate(len(json.dumps(messages_for(*vote[:2]), ensure_ascii=False).encode()) + 1024, judge.max_tokens)

    def ask(vote):
        case, version, number = vote
        try:
            return adapter.chat(provider=judge.provider, model=judge.model, messages=messages_for(case, version), tools=[], temperature=0,
                                seed=number, max_tokens=judge.max_tokens, max_api_retries=0, timeout_sec=judge.timeout_sec, price=judge.price)
        except (ModelError, ValueError) as exc:   # returned, so the paid replies of the same batch are still saved
            return exc

    while adapter and plan and "stopped" not in report:
        batch, reserved = [], spent + at_risk   # the largest possible cost of the whole batch must fit before any of it is sent
        while plan and len(batch) < PARALLEL and reserved + bound(plan[0]) <= budget:
            reserved += bound(plan[0])
            batch.append(plan.pop(0))
        if not batch:
            report["stopped"] = "budget_guard"
            break
        with ThreadPoolExecutor(PARALLEL) as pool:
            replies = list(pool.map(ask, batch))
        for vote, reply in zip(batch, replies, strict=True):
            case, version, number = vote
            if isinstance(reply, (ModelError, ValueError)):
                report["stopped"] = reply.reason if isinstance(reply, ModelError) else str(reply)
                report["failed_calls"].append({"case": case["name"], "version": version, "vote_no": number,
                                               "reason": report["stopped"], "possible_cost_krw": str(bound(vote))})
                at_risk += bound(vote)
                continue
            spent += reply.cost_krw
            row = {"case": case["name"], "version": version, "vote_no": number, "cost_krw": str(reply.cost_krw)}
            answer = read_answer(reply, judge, version)
            if judge.last_json:
                row.update(in_tokens=reply.in_tokens, out_tokens=reply.out_tokens, finish_reason=reply.finish_reason,
                           json_only=reply.text.strip()[:1] == "{", resolved_model=reply.model)
            if pilot:   # only cost and format are checked; the verdict is not kept
                row["readable"] = answer != "invalid"
            else:
                row.update(raw=reply.text, answer=answer)
            report["rows"].append(row)
        write(output, report)
    report["spent_krw"] = str(spent)
    if pilot:
        report["estimate"] = estimate(report["rows"])
    else:
        report["cases"] = summarize(cases, report["rows"])
    write(output, report)
    return report


def estimate(rows, calls=56 * VOTES):
    """What the pilot says about the full comparison: cost, longest output and unreadable votes."""
    if not rows:
        return None
    costs = [Decimal(r["cost_krw"]) for r in rows]
    return {"full_calls": calls, "expected_krw": str(round(sum(costs) / len(costs) * calls)), "highest_krw": str(round(max(costs) * calls)),
            "longest_output_tokens": max(r["out_tokens"] for r in rows), "cut_off": sum(r["finish_reason"] == "length" for r in rows),
            "unreadable": sum(not r["readable"] for r in rows), "with_text_before_json": sum(not r["json_only"] for r in rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--real", type=Path, nargs="+", action="append", default=[], metavar="PATH",
                        help="PACK JUDGED RUNS...: pack folder, saved rc-1.15 votes and run records (jsonl); repeat per pack")
    parser.add_argument("--saved", type=Path, help="earlier result file: do not ask its constructed cases with rc-1.15 again")
    parser.add_argument("--judge-model", choices=sorted(JUDGES), default=GPT.model)
    parser.add_argument("--pilot", action="store_true", help="claude-sonnet-5-5 only: ten fixed cases, one vote each, cost and format only")
    parser.add_argument("--max-tokens", type=int, help="claude-sonnet-5-5 only: output limit decided from the pilot")
    parser.add_argument("--budget-krw", type=Decimal, help="default: 3000 for gpt-4.1, 5000 for claude-sonnet-5-5")
    parser.add_argument("--live", action="store_true", help="call the paid judge model")
    args = parser.parse_args()
    judge = JUDGES[args.judge_model]
    if judge is GPT and (args.pilot or args.max_tokens):
        parser.error("--pilot and --max-tokens are for claude-sonnet-5-5")
    if judge is not GPT and args.saved:
        parser.error("--saved holds gpt-4.1 votes")
    if args.max_tokens is not None:
        if args.max_tokens < 1200:
            parser.error("--max-tokens must leave room for thinking (1200 or more)")
        judge = replace(judge, max_tokens=args.max_tokens)
    if any(len(group) < 3 for group in args.real):
        parser.error("--real needs a pack folder, a votes file and at least one run file")
    first = with_saved_votes(constructed_cases(), args.saved) if args.saved else constructed_cases()
    selected = first + constructed_cases(SECOND_KINDS) + [c for pack_dir, judged, *runs in args.real for c in real_cases(runs, judged, pack_dir)]
    if len({c["name"] for c in selected}) != len(selected):
        parser.error("A real run was given twice")
    if judge.last_json:
        if len(selected) != 56:
            parser.error("The agreed comparison has 28 constructed cases and 28 real runs")
        selected = for_sonnet(selected)
    if args.pilot:
        selected = pilot_cases(selected)
    result = run(args.output, selected, live=args.live, budget_krw=args.budget_krw, judge=judge, votes=1 if args.pilot else VOTES, pilot=args.pilot)
    shown = {k: result[k] for k in ("planned_calls", "spent_krw", "stopped", "estimate") if k in result}
    print(json.dumps(shown | {"votes": len(result["rows"])}, ensure_ascii=False))
