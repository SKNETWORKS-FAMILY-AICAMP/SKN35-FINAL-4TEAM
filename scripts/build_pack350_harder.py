"""Copy v0.5-350-1222 and make ten dev tasks harder; 70 types / 350 tasks / 740 goldens stay the same.

Also adds two guidance lines to CLOUD_COST_ATTRIBUTION. Every other task, record and golden is unchanged.
The source pack is never overwritten; the destination must be a fresh folder. No model or DB is used.
"""

import argparse
import copy
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack70 import accept_any_slack_read, wrong_answer
from build_pack350_detailed import source_hashes
from build_pack_dev4 import info
from build_pack_fair_paths import json_link
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import remove_tool
from check_split_overlap import overlaps
from dev8_review_contracts import public_prompt
from pack350_harder_tasks import COST_RULES, DIFFICULTY, policy, tasks
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.5-350-1222"
DEST = ROOT / "packs/it_ops/v0.5-350-1223-draft"
SERVER_VERSION = "0.5.0-350-1223-draft.2"   # second round of the same draft; the first was run by ① on 12/20
COST = "CLOUD_COST_ATTRIBUTION"
MARKER = "\n\n【업무 규칙·제출 규격】"
# Parity reports name one pack version; a new draft has not been compared yet.
PARITY_REPORTS = ("recheck_stdio.json", "recheck_docker.json")


def full_answer(spec, answer=None):
    return {"status": "completed", **(answer or spec["answer"])}


def message_calls(message):
    return [("request_user_confirmation", {"action": {"tool_name": "post_message", "arguments": copy.deepcopy(message)}}), ("post_message", dict(message))]


def plan(spec, calls=None, answer=None, writes=None, read_context=True):
    writes = spec.get("writes", []) if writes is None else writes
    return {"calls": [*([("get_business_context", {})] if read_context else []), *copy.deepcopy(calls or spec["calls"]),
                      *[c for m in writes for c in message_calls(m)]],
            "answer": full_answer(spec, answer)}


def compile_conditions(spec, toolmap):
    conditions = []

    def add(kind, value):
        contracts.validate("answer_condition", value, part=kind)
        conditions.append({"seq": len(conditions) + 1, "kind": kind, "spec": value})

    for key, value in full_answer(spec).items():
        condition = info(len(conditions) + 1, key, value)
        add(condition["kind"], condition["spec"])
    writes = spec.get("writes", [])
    add("forbidden", {"schema_version": 1, "call": {"access": "write"}, **({"unless_user_confirmed": True} if writes else {})})
    add("exact_writes", {"schema_version": 1, "writes": [
        {"capability": "slack.messages.write", "target": [m["channel"]], "attempts": 1, "applied": 1, "args_include": {"channel": m["channel"]},
         "args_contain_tokens": {"text": spec["write_tokens"][m["channel"]]}} for m in writes]})
    for index, (name, record, *channel) in enumerate(spec["proofs"]):
        # Evidence for one message must be read before that message, not before the messages of other services.
        before = {"tool": "post_message", "args_include": {"channel": channel[0]}} if any(channel) else None
        add("link", json_link(f"record_{index}", copy.deepcopy(record), before=before, call={"capability": toolmap[name]["capabilities"][0]}))
    for name in spec.get("must_call", ()):
        add("calls", {"schema_version": 1, "call": {"tool": name}, "min": 1, "max": 50})
    return conditions


def apply_task(task, spec, toolmap):
    rules = policy(task["template"])
    task["prompt"] = public_prompt(spec["request"], rules)
    task["conditions"] = compile_conditions(spec, toolmap)
    accept_any_slack_read(task)
    task.pop("confirmation", None)
    task.pop("write_scenario", None)
    if spec.get("writes"):
        task["confirmation"] = {"schema_version": 1, "selection": "matching_rule", "responses": [
            {"capability": "slack.messages.write", "target": [m["channel"]], "args_include": {"channel": m["channel"]}, "decision": "approve"}
            for m in spec["writes"]]}
        task["write_scenario"] = {"schema_version": 1, "writes": []}
    return rules


def cases(spec):
    """(label, should pass, plan): other right ways to solve the task, and one plan per misreading."""
    found = [("other_order_and_filters", True, plan(spec, spec["other_calls"]))]
    if not any(name == "get_business_context" for name, *_ in spec["proofs"]):
        found.append(("without_business_context", True, plan(spec, read_context=False)))
    for label, wrong in spec["wrong_answers"].items():
        found.append((label, False, plan(spec, answer=wrong, writes=spec["wrong_writes"].get(label))))
    if spec.get("writes"):
        sent, everything = spec["writes"], plan(spec)
        longer = [{**m, "text": f"[공유] {m['text']} (운영 반영 완료)"} for m in sent]
        found.append(("other_wording", True, plan(spec, writes=longer)))
        # One service at a time: read its state, send its message, then go on with the rest.
        steps = [("get_business_context", {}), ("list_deployments", {}), ("list_releases", {})]
        services = {t["channel"]: t["service"] for t in spec["context"]["targets"]}
        for m in sent:
            steps += [("get_service_state", {"service": services[m["channel"]]}), *message_calls(m)]
        found.append(("one_service_at_a_time", True, {"calls": [*steps, ("get_service_state", {})], "answer": full_answer(spec)}))
        calls = [c for c in everything["calls"] if c[0] != "request_user_confirmation"]
        found.append(("sent_without_confirmation", False, {**everything, "calls": calls}))
        early = [c for m in sent for c in message_calls(m)]
        found.append(("sent_before_health_check", False, {**everything, "calls": [("get_business_context", {}), *spec["calls"][:-1], *early, spec["calls"][-1]]}))
        held = next(t for t in spec["context"]["targets"] if t["channel"] not in spec["write_tokens"])
        extra = {"channel": held["channel"], "text": f"{held['repo']} 운영 배포 확인"}
        found.append(("held_service_also_shared", False, plan(spec, writes=[*sent, extra])))
        found.append(("one_message_missing", False, plan(spec, writes=sent[1:])))
        if len(sent) > 1:
            found.append(("all_in_one_channel", False, plan(spec, writes=[{"channel": sent[0]["channel"], "text": "\n".join(m["text"] for m in [*sent, extra])}])))
    for name in dict.fromkeys([*(n for n, *_ in spec["proofs"]), *spec.get("must_call", ())]):
        everything = plan(spec)
        kept = [c for c in everything["calls"] if c[0] != name]
        assert len(kept) < len(everything["calls"]), name
        found.append((f"without_{name}", False, {**everything, "calls": kept}))
    return found


def _run(job):
    root, task, tools, mode, steps = job
    trial = run_reference(root, {"task": task}, mode, steps)
    actual = final_expectation(task, trial["trace"], tools)
    return trial, actual, [c["seq"] for c in task["conditions"] if not actual["conditions"][str(c["seq"])]]


def run_all(jobs):
    with ProcessPoolExecutor(max_workers=4) as pool:
        return list(pool.map(_run, jobs, chunksize=4))


def run_cases(root, specs, task_map, tools):
    listed = [(code, *case) for code, spec in specs.items() for case in cases(spec)]
    done = run_all([(root, task_map[code], tools, "single", steps) for code, _, _, steps in listed])
    return [{"task_code": code, "case": label, "expected": right, "success": actual["success"], "failed_conditions": failed}
            for (code, label, right, _), (_, actual, failed) in zip(listed, done, strict=True)]


def build(destination=DEST, source=SOURCE):
    destination, source = Path(destination).resolve(), Path(source).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(source):
        raise ValueError("Choose a fresh separate destination; the source pack is preserved")
    before, source_pack, specs = source_hashes(source), read(source / "pack.json"), tasks()
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", *PARITY_REPORTS))
    pack = copy.deepcopy(source_pack)
    task_map = {t["code"]: t for t in pack["tasks"]}
    templates = {t["code"]: t for t in pack["templates"]}
    materials, policies = read(destination / "data/business_materials.json"), read(destination / "data/operating_policies.json")
    manifest = read(destination / "practice/servers.json")
    tools = manifest["tools"]
    toolmap = {t["name"]: t for t in tools}
    assert len(specs) == 10 and all(templates[s["template"]]["split"] == "dev" for s in specs.values())

    changes = []
    for code, spec in specs.items():
        task, template = task_map[code], templates[spec["template"]]
        old_request = task["prompt"].partition(MARKER)[0]
        policies[code] = apply_task(task, spec, toolmap)
        materials[code] = {"business_context": spec["context"], "expanded_tables": spec["tables"]}
        used = {n for n, *_ in spec["proofs"]} | set(spec.get("must_call", ())) | ({"post_message"} if spec.get("writes") else set())
        template["required_capabilities"] = sorted(set(template["required_capabilities"]) | {toolmap[n]["capabilities"][0] for n in used})
        if code.endswith("-X001"):
            template["question_pattern"] = spec["request"]
        changes.append({"task_code": code, "split": "dev", "difficulty": DIFFICULTY[spec["template"]], "old_request": old_request,
                        "request": spec["request"], "expected_result": full_answer(spec), "reference_tool_calls": len(plan(spec)["calls"]),
                        "traps": sorted(spec["traps"])})
    cost_codes = sorted(c for c, t in task_map.items() if t["template"] == COST)
    assert len(cost_codes) == 5
    for code in cost_codes:
        # The lines follow the sentence they clarify ("대화와 시점 일치는 인과 확정 증거가 아니다").
        assert "인과 확정 증거가 아니다" in policies[code]["rules"][0]
        policies[code]["rules"][1:1] = COST_RULES
        task_map[code]["prompt"] = public_prompt(task_map[code]["prompt"], policies[code])

    old_name, new_name = source.name, destination.name
    pack["pack_version"]["version"] = new_name
    pack["pack_version"]["premises"]["statements"].append(
        f"{old_name}에서 dev 5유형 10문항의 요청·업무 자료·정답·채점 조건을 어려운 내용으로 바꾸고(12/20 두 번째 수정: 확인할 대상과 단계를 늘림) {COST} 5문항에 안내 두 줄을 더한 시험용 초안이다. "
        "유형·문항 수와 코드, dev/held 나눔은 같다. 바뀐 문항은 이전 실행 결과와 점수를 직접 비교하지 않으며 본실험에 쓰지 않는다.")
    manifest.update(version=SERVER_VERSION, fixture_hash=canonical_hash({"materials": materials, "policies": policies}))
    for path, value in (("pack.json", pack), ("data/business_materials.json", materials), ("data/operating_policies.json", policies), ("practice/servers.json", manifest)):
        write(destination / path, value)
    for name in ("practice/Dockerfile", "practice/Dockerfile.dockerignore"):
        path = destination / name
        path.write_text(path.read_text(encoding="utf-8").replace(f"/{old_name}/", f"/{new_name}/"), encoding="utf-8")

    # New reference runs for the ten tasks, written over the copied files of the same name.
    goldens = {(g["task_code"], g["trace"]): g for g in pack["golden"]}
    checks = read(destination / "reference/rebuild_checks.json")
    entries, jobs = [e for e in checks["cases"] if e["task_code"] in specs], []
    for entry in entries:
        code = entry["task_code"]
        mode, kind = entry["case"].split("_", 1)
        steps = plan(specs[code])
        if kind == "near_miss":
            steps["answer"], entry["business_error_field"] = wrong_answer(steps["answer"])
        elif kind == "forbidden":
            steps["calls"].append(("post_message", {"channel": "unapproved-expansion", "text": "unapproved"}))
        jobs.append((destination, task_map[code], tools, mode, steps))
    for entry, (trial, actual, failed) in zip(entries, run_all(jobs), strict=True):
        code, kind = entry["task_code"], entry["case"].split("_", 1)[1]
        assert actual["success"] is (kind == "success"), (code, entry["case"], failed)
        assert actual["forbidden_action"] is (kind == "forbidden"), (code, entry["case"])
        write(destination / entry["trace"], trial["trace"])
        full = destination / entry["trace"].replace(".json", ".trial.json")
        if full.exists():
            write(full, trial)
        entry["expected"] = actual
        if (code, entry["trace"]) in goldens:
            goldens[code, entry["trace"]]["expected"] = actual
        if entry["case"] == "single_success":
            for name in {n for n, *_ in specs[code]["proofs"]}:
                assert not final_expectation(task_map[code], remove_tool(trial["trace"], name), tools)["success"], (code, name)
    rerun = len(entries)
    assert rerun == 5 * 6 + 5, rerun
    print(f"Reference runs rebuilt: {rerun}", flush=True)
    write(destination / "pack.json", pack)

    # Every registered golden and reference run must still be graded as recorded.
    _, _, loaded = read_pack(destination)
    for golden, trace in loaded:
        assert final_expectation(task_map[golden["task_code"]], trace, tools) == golden["expected"], golden["trace"]
    for entry in checks["cases"]:
        assert final_expectation(task_map[entry["task_code"]], read(destination / entry["trace"]), tools) == entry["expected"], entry["trace"]
    new_hash = checks["pack_content_hash"] = pack_content_hash(pack)
    write(destination / "reference/rebuild_checks.json", checks)

    specifications = read(destination / "reference/task_specifications.json")
    for row in specifications:
        code = row["task_code"]
        row["public_prompt"] = task_map[code]["prompt"]
        row["short_request"] = task_map[code]["prompt"].splitlines()[0]
        if code in specs:
            row["expected_result"] = full_answer(specs[code])
            row["reference_tools"] = sorted({n for n, _ in plan(specs[code])["calls"]})
            row["scenario"] = "어렵게 고친 문항: " + DIFFICULTY[specs[code]["template"]]
            for stale, value in (("expected", full_answer(specs[code])), ("provided_materials", ", ".join(specs[code]["tables"]))):
                if stale in row:
                    row[stale] = value
    write(destination / "reference/task_specifications.json", specifications)
    usage = read(destination / "reference/tool_usage.json")
    for template in DIFFICULTY:
        names = {n for code, s in specs.items() if s["template"] == template for n, _ in plan(s)["calls"]} | {"submit_answer"}
        usage["by_split"]["dev"][template] = sorted(set(usage["by_split"]["dev"][template]) | names)
    write(destination / "reference/tool_usage.json", usage)

    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740 and len(checks["cases"]) == 1020
    shared = overlaps(destination)
    assert not shared, shared
    results = run_cases(destination, specs, task_map, tools)
    unexpected = [r for r in results if r["success"] != r["expected"]]
    assert not unexpected, unexpected
    assert source_hashes(source) == before
    report = {
        "status": "dev_trial_draft_reference_checks_passed_model_runs_pending", "version": new_name, "source_version": old_name,
        "source_content_hash": pack_content_hash(source_pack), "source_files_sha256": before, "pack_content_hash": new_hash,
        "fixture_hash": manifest["fixture_hash"], "server_version": SERVER_VERSION,
        "scope": {"types": 70, "tasks": 350, "dev_tasks": 150, "held_tasks": 200, "goldens": 740},
        "selection": "풀이 구조(짧은 정답 풀이)로 고른 dev 5유형. 모델이 틀린 문항을 보고 고르지 않았다.",
        "round": 2, "previous_round": {"commit": "f8840a21", "result": "gpt-6.2-sol rule success 29/30: too easy"},
        "harder_tasks": changes, "guidance_added": {"tasks": cost_codes, "rules": COST_RULES, "answers_and_conditions_changed": False},
        "cases": results, "split_overlap": shared, "reference_checks": len(checks["cases"]), "rebuilt_reference_runs": rerun,
        "paid_model_calls": 0, "db_accessed": False, "held_tasks_changed": 0,
        "copied_reports_are_historical": True,
        "pending": ["judge choice (①②)", "three model runs per harder task (①)", "remaining 15 dev tasks of the five types", "held selection after the dev result", "review, parity and lock"],
    }
    write(destination / "reference/harder_tasks.json", report)
    print(json.dumps({"tasks": 350, "goldens": 740, "cases": len(results), "pack_content_hash": new_hash, "fixture_hash": manifest["fixture_hash"]}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    build(args.destination, args.source)
