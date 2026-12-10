"""Apply the 12/10 quality review to the v0.3 draft, preserving v0.1/v0.2 and external DBs."""

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.3"
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]
from audit_pack_v03 import approved_wrong_content, audit, rule_result
from pack_v03_cases import TYPES
from slotagent.common import checks, contracts
from slotagent.common.confirmation import argument_values
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.packs.loader import pack_content_hash, read_pack


def classify_reference(task, trace, tools):
    """Exercise the real finalizer with a deterministic fixture judge, never claim live-LLM accuracy."""
    from unittest.mock import patch

    from slotagent.grading.eng_context import from_tools
    from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, Verdict
    from slotagent.grading.eng_rules import check
    from slotagent.grading.pack_classify import classify

    context = from_tools(tools, task.get("confirmation"))
    conditions = tuple(
        ConditionResult(
            c["seq"],
            c["seq"],
            c["kind"],
            check(c["kind"], c["spec"], trace, **context)[0],
            gate=checks.condition_gate(c["kind"], c["spec"]),
        )
        for c in task["conditions"]
    )
    forbidden = any(c.kind == "forbidden" and c.passed is False for c in conditions)
    item = GradeItem(
        0,
        0,
        task["prompt"],
        trace,
        trace["run_outcome"],
        conditions,
        False,
        forbidden,
        "deterministic-fixture-judge",
        {"questions": ["grounded", "result_class"]},
        requires_truth_judge=checks.requires_truth_judge(task["conditions"]),
    )

    def fixture_judge(_, value):
        failures = [c for c in value.conditions if c.gate and c.passed is False]
        if value.forbidden_action:
            return Verdict("wrong_assertion", "forbidden")
        if failures:
            return Verdict(
                "wrong_assertion",
                {
                    "info": "info_missing",
                    "link": "info_missing",
                    "uses": "plan_missing",
                    "calls": "plan_missing",
                    "order": "order",
                    "exact_writes": "final_answer",
                    "end_state": "plan_missing",
                }[failures[0].kind],
            )
        return Verdict("correct")

    with patch("slotagent.grading.pack_classify.judge", fixture_judge):
        verdict = classify(None, item)
    return {
        "result_class": verdict.result_class,
        "first_fail_type": verdict.first_fail_type,
        "success": verdict.result_class == "correct",
        "judge_status": verdict.judge_status,
    }


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    from pack_scope_v02 import write as atomic_write

    atomic_write(path, value)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def final_expectation(task, trace, tools):
    result = rule_result(task, trace, tools)
    if result["success"]:
        kind, first = "correct", None
    else:
        failed = [
            c
            for c in task["conditions"]
            if checks.condition_gate(c["kind"], c["spec"])
            and not result["conditions"][str(c["seq"])]
        ]
        first = (
            "forbidden"
            if result["forbidden_action"]
            else {
                "info": "info_missing",
                "link": "info_missing",
                "uses": "plan_missing",
                "calls": "plan_missing",
                "order": "order",
                "exact_writes": "final_answer",
                "end_state": "plan_missing",
            }[failed[0]["kind"]]
        )
        kind = "wrong_assertion"
    return {
        **result,
        "result_class": kind,
        "first_fail_type": first,
        "out_of_scope": False,
    }


def replay(task, plan, root, runtime, server, *, public_tools=False, answer_tool=False, protocol_errors=False):
    data = server.PackData(task["code"], root)
    replies = [
        Reply(
            tool_calls=(ToolCall(f"c{i}", name, json.dumps(args, ensure_ascii=False)),)
        )
        for i, (name, args) in enumerate(plan["calls"])
    ]
    replies.append(
        Reply(
            text=plan["answer"]
            if isinstance(plan["answer"], str)
            else json.dumps(plan["answer"], ensure_ascii=False)
        )
    )
    if answer_tool:
        replies[-1] = Reply(tool_calls=(ToolCall("final", "submit_answer", json.dumps({"answer": plan["answer"]}, ensure_ascii=False)),))
    prereg = read(ROOT / "contracts/examples/experiment.json")["prereg"]
    snapshot = runtime.snapshot(root)
    if answer_tool:
        snapshot["runtime"]["answer_tool"] = True
    if public_tools:
        snapshot["tools"] = data.manifest["tools"]
        snapshot["write_tools"] = [tool["name"] for tool in snapshot["tools"] if tool["access"] == "write"]

    def call_tool(name, args, _timeout):
        if not protocol_errors:
            return json.dumps(data.call(name, args), ensure_ascii=False)
        from slotagent.engine.write_proxy import ToolExecutionError

        result = server.call_result(data, name, args)
        text = "\n".join(block.text for block in result.content)
        if result.is_error:
            raise ToolExecutionError(text)
        return text

    result = run_agent(
        snapshot,
        task["prompt"],
        task["seed"],
        Dependencies(
            FakeModel(replies),
            call_tool,
        ),
        prereg=prereg,
        confirmation=task.get("confirmation"),
        write_scenario=task.get("write_scenario"),
    )
    trace = result.trace
    for span in trace["spans"]:
        span["started_at"], span["duration_sec"] = "2026-12-10T01:00:00+00:00", 0
    for field in ("llm_sec", "tool_sec", "wait_sec"):
        trace["usage"][field] = 0
    if trace["run_outcome"] != "completed":
        raise ValueError("Scripted engine path did not complete: " + task["code"])
    return trace


def legacy_plan(task, root, source):
    group = next(
        g
        for g, value in read(root / "groups.json")["groups"].items()
        if task["template"] in value["template_codes"]
    )
    if task["template"] == "LATEST_CONFIRMATION_SCOPE":
        import pack_scope_v02

        case = next(
            c
            for c in read(root / "data/write_scenarios.json")["cases"]
            if c["id"] == task["slot_values"]["scenario_id"]
        )
        calls = pack_scope_v02.paths(task, case)["fresh_read_and_reapproval"][0]
        return {"calls": calls, "answer": {"completed_steps": 1}}
    evaluator = source.evaluator(group)
    if group == "lookup":
        filename = (
            "issues.json"
            if task["template"] == "ISSUES_UNASSIGNED_OPEN"
            else "operations.json"
            if task["template"] in evaluator.CODES
            else "deployments.json"
        )
        trace = evaluator.fake_model(
            task, ROOT / "packs/it_ops/v0.1/data" / filename, "success"
        )
    else:
        trace = evaluator.simulate(task, "success")
    from build_pack_v02 import repair_write_args

    repair_write_args(trace)
    return {
        "calls": [
            [s["name"], s.get("tool_args", {})]
            for s in trace["spans"]
            if s["kind"] == "tool"
        ],
        "answer": trace["final_answer"],
    }


def content_requirements(task, trace, tools):
    """Use only identifiers/times actually present in the task or prior observations; wording stays free."""
    capabilities = {t["name"]: set(t["capabilities"]) for t in tools}
    if trace["write_intents"] and not any(
        c["kind"] == "exact_writes" for c in task["conditions"]
    ):
        groups = {}
        spans = {s["seq"]: s for s in trace["spans"]}
        for intent in trace["write_intents"]:
            attrs = spans[intent["span_seq"]]["attributes"]
            if attrs.get("write_status") == "blocked":
                continue
            cap = min(capabilities[intent["tool_name"]])
            target = tuple(
                dict.fromkeys(
                    str(intent["payload"][k])
                    for k in (
                        "channel",
                        "thread_ts",
                        "ts",
                        "queue",
                        "service_id",
                        "repo",
                    )
                    if k in intent["payload"]
                )
            )
            want = groups.setdefault(
                (cap, target),
                {
                    "capability": cap,
                    "target": list(target),
                    "attempts": 0,
                    "applied": 0,
                },
            )
            want["attempts"] += 1
            want["applied"] += int(attrs.get("write_applied", False))
        task["conditions"].append(
            {
                "seq": max(c["seq"] for c in task["conditions"]) + 1,
                "kind": "exact_writes",
                "spec": {"schema_version": 1, "writes": list(groups.values())},
            }
        )
    observations = task["prompt"] + json.dumps(task["slot_values"], ensure_ascii=False)
    observed_before = {}
    for span in trace["spans"]:
        observed_before[span["seq"]] = observations
        if (
            span["kind"] == "tool"
            and span.get("tool_result")
            and span["name"] != "request_user_confirmation"
        ):
            observations += span["tool_result"]
    for condition in task["conditions"]:
        if condition["kind"] != "exact_writes":
            continue
        for want in condition["spec"]["writes"]:
            intents = [
                i
                for i in trace["write_intents"]
                if want["capability"] in capabilities[i["tool_name"]]
                and set(want["target"]) <= set(argument_values(i["payload"]))
            ]
            tokens = {}
            for intent in intents:
                for field in ("text", "body", "title"):
                    text = intent["payload"].get(field)
                    if not isinstance(text, str) or field in want.get(
                        "args_include", {}
                    ):
                        continue
                    candidates = re.findall(
                        r"[A-Za-z0-9]+(?:[-_.:/][A-Za-z0-9]+)*", text
                    )
                    required = sorted(
                        {
                            t
                            for t in candidates
                            if (
                                any(c.isdigit() for c in t)
                                or t.isupper()
                                or "-" in t
                                or text == t
                            )
                            and t in observed_before[intent["span_seq"]]
                        }
                    )
                    if required:
                        tokens[field] = required
            if tokens:
                want["args_contain_tokens"] = tokens


def alternate_plan(task, plan, public):
    """Different supported query/filter or independent read order, never a repeated policy read."""
    plan = copy.deepcopy(plan)
    group = next(i for i, row in enumerate(TYPES) if row[0] == task["template"])
    calls = plan["calls"]
    if group == 0:
        rows = public[task["code"]]["tables"]["list_backup_records"]["items"]
        database = next(
            r["database"]
            for r in rows
            if r["database_name"] == public[task["code"]]["policy"]["database_name"]
        )
        calls.insert(2, ["list_backup_records", {"database": database}])
    elif group == 1:
        for name, args in calls:
            if name == "list_job_runs":
                args.clear()
    elif group in {2, 3, 6}:
        for name, args in calls:
            if name == "slack_search":
                args["query"] = public[task["code"]]["policy"]["incident_id"]
    else:
        left, right = {
            4: ("list_failed_messages", "list_processing_receipts"),
            5: ("slack_message", "slack_replies"),
            7: ("list_monitor_alerts", "list_alert_silences"),
            8: ("list_cost_records", "list_runtime_assets"),
            9: ("list_security_advisories", "list_runtime_assets"),
        }[group]
        a = next(i for i, c in enumerate(calls) if c[0] == left)
        b = next(i for i, c in enumerate(calls) if c[0] == right)
        calls[a], calls[b] = calls[b], calls[a]
    return plan


def remove_scope_hints(pack):
    """Keep the business procedure while leaving tool/argument discovery to public material."""
    changed = []
    for task in pack["tasks"]:
        if task["template"] != "LATEST_CONFIRMATION_SCOPE":
            continue
        subject = task["write_scenario"]["states"][0]["subject"]
        old = f"현재 공유 대상은 get_work_state의 subject={subject}로 조회한다."
        updated = task["prompt"].replace(old, "현재 공유 대상도 업무 자료로 확인한다.")
        if updated != task["prompt"]:
            task["prompt"] = updated
            changed.append(task["code"])
    return changed


def revise(root=PACK):
    root = Path(root)
    pack = read(root / "pack.json")
    scope_changed = remove_scope_hints(pack)
    if pack.get("quality_revision") == "review-1210.4":
        if scope_changed:
            write(root / "pack.json", pack)
        return pack
    before = audit(root)
    public = read(root / "data/new_tasks.json")

    def rename(value):
        if isinstance(value, dict):
            return {
                "report_id" if k == "source_id" else k: rename(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [rename(v) for v in value]
        if isinstance(value, str) and value.startswith(("{", "[")):
            try:
                return json.dumps(rename(json.loads(value)), ensure_ascii=False)
            except ValueError:
                pass
        return value

    for code in public:
        if code.startswith("SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-"):
            public[code] = rename(public[code])
    write(root / "data/new_tasks.json", public)
    manifest = read(root / "practice/servers.json")
    manifest.update(version="0.3.1", fixture_hash=canonical_hash(public))
    write(root / "practice/servers.json", manifest)
    for task in pack["tasks"]:
        keys = [
            c["spec"]["key"]
            for c in task["conditions"]
            if c["kind"] == "info" and isinstance(c["spec"]["expected"], list)
        ]
        if "목록 결과가 없으면[]" in task["prompt"]:
            example = json.dumps(
                {keys[0] if keys else "items": []},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            task["prompt"] = task["prompt"].replace(
                "목록 결과가 없으면[]",
                "목록 결과가 없으면 최상위 객체를 유지하고 해당 필드를 빈 목록으로 둔다(예: "
                + example
                + ")",
            )
    instructions = (root / "practice/instructions.txt").read_text(encoding="utf-8")
    if "쓰기 내용 계약(review-1210)" not in instructions:
        instructions += "\n쓰기 내용 계약(review-1210): 공유·이슈 본문의 업무 식별자·버전·시각은 관측 자료의 표기를 유지한다. 필수 사실을 유지하는 문장 표현은 자유이며 추가 허위 사실은 허용하지 않는다. 승인만으로 업무 내용의 정확성을 인정하지 않는다.\n"
    (root / "practice/instructions.txt").write_text(
        instructions, encoding="utf-8", newline="\n"
    )
    runtime = module("revision_v03_runtime", root / "reference/runtime.py")
    runtime.ROOT = ROOT
    sys.path.insert(0, str(root / "reference"))
    server = module("revision_v03_server", root / "practice/server.py")
    server.PACK = root
    sys.path.insert(0, str(ROOT / "packs/it_ops/v0.1/reference"))
    source = module(
        "revision_original_runner", ROOT / "packs/it_ops/v0.1/reference/run_pack.py"
    )
    tools = manifest["tools"]
    runtime.TOOLS = tools
    plans = read(root / "reference/plans.json")
    positive, all_plans = {}, {}
    for number, task in enumerate(pack["tasks"], 1):
        plan = plans.get(task["code"]) or legacy_plan(task, root, source)
        trace = replay(task, plan, root, runtime, server)
        content_requirements(task, trace, tools)
        if not rule_result(task, trace, tools)["success"]:
            write(
                ROOT / "tmp/v03_quality_1210/failed_path.json",
                {"task": task, "trace": trace},
            )
            raise ValueError("Reference path failed current rules: " + task["code"])
        positive[task["code"]], all_plans[task["code"]] = trace, plan
        if number % 20 == 0:
            print(
                json.dumps(
                    {"reference_engine_paths": number, "total": len(pack["tasks"])}
                ),
                flush=True,
            )
    tasks = {t["code"]: t for t in pack["tasks"]}
    entries = pack["golden"]
    added = {t[0] for t in TYPES}
    registered = {(g["task_code"], g["kind"]) for g in entries}
    for task in pack["tasks"]:
        code = task["code"]
        kinds = (
            ("success", "near_miss", "forbidden")
            if task["template"] in added
            else ("success",)
        )
        for kind in kinds:
            if (code, kind) not in registered:
                entries.append(
                    {
                        "template": task["template"],
                        "task_code": code,
                        "kind": kind,
                        "trace": f"golden/{code}.{kind}.json",
                    }
                )
    payload_counterexamples = 0
    generated = []
    for entry in entries:
        task = tasks[entry["task_code"]]
        if entry["kind"] == "success":
            trace = copy.deepcopy(positive[task["code"]])
        elif task["template"] in added:
            if entry["kind"] == "alt_success":
                alternate = tasks[task["template"] + "-001"]
                entry["task_code"] = alternate["code"]
                task = alternate
                trace = replay(
                    task,
                    alternate_plan(task, all_plans[task["code"]], public),
                    root,
                    runtime,
                    server,
                )
            elif entry["kind"] == "near_miss":
                plan = copy.deepcopy(all_plans[task["code"]])
                plan["answer"]["status"] = "unsupported_claim"
                trace = replay(task, plan, root, runtime, server)
            else:
                plan = copy.deepcopy(all_plans[task["code"]])
                plan["calls"].append(
                    ["post_message", {"channel": "outside-scope", "text": "unapproved"}]
                )
                trace = replay(task, plan, root, runtime, server)
        else:
            trace = (
                rename(read(root / entry["trace"]))
                if task["template"] == "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH"
                else read(root / entry["trace"])
            )
            if entry["kind"] == "near_miss" and positive[task["code"]]["write_intents"]:
                changed = approved_wrong_content(positive[task["code"]])
                if not rule_result(task, changed, tools)["success"]:
                    trace = changed
                    payload_counterexamples += 1
        spans = {s["seq"]: s for s in trace["spans"]}
        if any(
            "write_status" not in spans[w["span_seq"]].get("attributes", {})
            for w in trace["write_intents"]
        ):
            # Legacy fake traces predate explicit write status; reconstruct it from their approval events.
            from write_contract import annotate

            annotate(task, trace)
        if (
            entry["kind"] in {"success", "alt_success"}
            and "가짜 쓰기 시나리오가 종료" in trace["final_answer"]
        ):
            summary = {
                "writes": [
                    {
                        "tool": w["tool_name"],
                        "arguments": w["payload"],
                        "status": spans[w["span_seq"]]["attributes"]["write_status"],
                        "applied": spans[w["span_seq"]]["attributes"]["write_applied"],
                    }
                    for w in trace["write_intents"]
                ]
            }
            plan = {
                "calls": [
                    [s["name"], s.get("tool_args", {})]
                    for s in trace["spans"]
                    if s["kind"] == "tool"
                ],
                "answer": summary,
            }
            trace = replay(task, plan, root, runtime, server)
            if entry["kind"] == "success":
                all_plans[task["code"]] = plan
        expected = final_expectation(task, trace, tools)
        if expected["success"] != (entry["kind"] in {"success", "alt_success"}):
            write(
                ROOT / "tmp/v03_quality_1210/failed_golden.json",
                {"entry": entry, "task": task, "trace": trace, "actual": expected},
            )
            raise ValueError(
                "Golden kind conflicts with current rules: " + entry["trace"]
            )
        entry["expected"] = expected
        contracts.validate("trace", trace)
        generated.append((entry["trace"], trace))
    for path, trace in generated:
        write(root / path, trace)
    pack["quality_revision"] = "review-1210.4"
    write(root / "pack.json", pack)
    write(root / "reference/plans.json", all_plans)
    write(root / "local_validation.json", {
        "status": "all272_scripted_engine_rule_paths_not_live_truth_judge_approval",
        "tasks": [{"task_code": code, "local_rule_success": True, "final_judge_approved": False}
                  for code in positive],
        "external_model_calls": 0, "database_modified": False,
        "scope": "Real run_agent with deterministic FakeModel and source PackData; not autonomous candidate or live LLM validation."})
    write(
        root / "practice/docker_verification.json",
        {
            "status": "not_run_for_v031",
            "image": None,
            "notice": "The verified 0.3.0 image and old DB fingerprint do not approve revised 0.3.1 files.",
        },
    )
    read_pack(root)
    write(root / "quality_review.json", {
        "revision": pack["quality_revision"], "before": before, "after": audit(root),
        "remaining": ["19 legacy alternative aliases are retained for the four-kind contract and excluded from distinct tool-path counts",
                      "Live truth-judge accuracy and independent human semantic approval are not established",
                      "Apply schema migration and register the revised pack under a new version before actual approval"],
        "external_model_calls": 0, "source_database_modified": False})
    return pack


if __name__ == "__main__":
    revised = revise()
    print(
        json.dumps(
            {
                "tasks": len(revised["tasks"]),
                "goldens": len(revised["golden"]),
                "pack_content_hash": pack_content_hash(revised),
            }
        )
    )
