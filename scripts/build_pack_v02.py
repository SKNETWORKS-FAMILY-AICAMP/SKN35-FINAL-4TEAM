"""Build a separate v0.2 pack without changing the v0.1 artifacts or writing to a DB."""

# ruff: noqa: E402

import copy
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "packs/it_ops/v0.1"
NEW = ROOT / "packs/it_ops/v0.2"
CONTEXT_REQUIRED = frozenset("""
MAINTENANCE_ALERT_SCOPE CLOUD_COST_ATTRIBUTION VULNERABILITY_RUNTIME_TRIAGE
SLACK_CONTEXTUAL_THREAD_REPLY CONFIRMED_ISSUE_CREATE LATEST_CONFIRMATION_SCOPE
DEAD_LETTER_SAFE_REDRIVE SLACK_STATUS_MESSAGE_UPDATE BACKUP_CHAIN_RECOVERABILITY
SLACK_THREAD_RESOLUTION CONFIRMED_RELEASE_SHARE SLACK_CROSS_CHANNEL_INCIDENT_SEARCH
SCHEDULED_JOB_MISSING_RUN UNCERTAIN_WRITE_RECONCILIATION APPROVAL_DATA_REVISION
ISSUE_THEN_MESSAGE PARTIAL_WRITE_RECONCILIATION ISSUE_ROUTING_APPROVAL
""".split())


def complete_context_capabilities(pack):
    assert CONTEXT_REQUIRED <= {t["code"] for t in pack["templates"]}
    for template in pack["templates"]:
        if template["code"] in CONTEXT_REQUIRED:
            capabilities = template["required_capabilities"]
            if "slotagent.context.read" not in capabilities:
                capabilities.append("slotagent.context.read")


sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(NEW / "reference"))

from pack_v02_cases import CODES, cases
from pack_v02_exercises import exercises

from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import read_pack


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    pending.replace(path)


def condition(conditions, kind, **spec):
    conditions.append(
        {
            "seq": len(conditions) + 1,
            "kind": kind,
            "spec": {"schema_version": 1, **spec},
        }
    )


def repair_write_args(value):
    """Adapt copied v0.1 calls to the v0.2 write interface; preserve v0.1 originals."""
    if isinstance(value, list):
        if len(value) == 2 and value[0] == "create_issue" and isinstance(value[1], dict):
            value[1].pop("owner", None)
        for child in value:
            repair_write_args(child)
    elif isinstance(value, dict):
        name = value.get("name", value.get("tool_name"))
        for key in ("tool_args", "arguments", "payload", "tool_result"):
            args = value.get(key)
            if key == "tool_result" and name != "request_user_confirmation":
                continue
            if name not in {"create_issue", "post_message", "request_user_confirmation"} or not isinstance(args, (dict, str)):
                continue
            parsed = json.loads(args) if isinstance(args, str) else args
            if name == "create_issue":
                parsed.pop("owner", None)
            elif name == "post_message":
                parsed.setdefault("channel", "outside-approved-target")
            repair_write_args(parsed)
            value[key] = json.dumps(parsed, ensure_ascii=False) if isinstance(args, str) else parsed
        for child in value.values():
            repair_write_args(child)


def legacy_reads(pack):
    """Freeze public read responses from the established adapters, never their answers."""
    from runtime import TOOL_DESCRIPTIONS

    sys.path.insert(0, str(OLD / "reference"))
    import run_pack

    groups = read(OLD / "groups.json")["groups"]
    permissions = read(OLD / "practice/tool_permissions.json")["tools"]
    access = {t["name"]: t["access"] for t in permissions}
    fixtures, parameters = {}, {}
    for task in pack["tasks"]:
        group = next(
            g
            for g, value in groups.items()
            if task["template"] in value["template_codes"]
        )
        evaluator = run_pack.evaluator(group)
        routes = {}
        for mode in ("success", "alternate"):
            if group == "lookup":
                filename = (
                    "issues.json"
                    if task["template"] == "ISSUES_UNASSIGNED_OPEN"
                    else "operations.json"
                    if task["template"] in evaluator.CODES
                    else "deployments.json"
                )
                trace = evaluator.fake_model(task, OLD / "data" / filename, mode)
            else:
                trace = evaluator.simulate(task, mode)
            seen = Counter()
            for span in trace["spans"]:
                name = span["name"]
                if span["kind"] != "tool" or access.get(name) != "read":
                    continue
                args = span["tool_args"]
                key = json.dumps([name, args], sort_keys=True, ensure_ascii=False)
                index = seen[key]
                seen[key] += 1
                values = routes.setdefault(key, [])
                value = json.loads(span["tool_result"])
                if index >= len(values):
                    values.append(value)
                elif canonical_hash(values[index]) != canonical_hash(value) and (
                    not isinstance(value, list)
                    or sorted(map(canonical_hash, value))
                    != sorted(map(canonical_hash, values[index]))
                ):
                    raise ValueError(
                        f"Conflicting legacy response: {task['code']} {name}"
                    )
                schema = parameters.setdefault(name, {})
                for field, field_value in args.items():
                    kind = (
                        "null"
                        if field_value is None
                        else "integer"
                        if isinstance(field_value, int)
                        else "string"
                    )
                    previous = schema.get(field, {}).get("type", [])
                    previous = [previous] if isinstance(previous, str) else previous
                    schema[field] = {"type": sorted(set(previous) | {kind})}
        fixtures[task["code"]] = routes
    definitions = []
    for permission in permissions:
        if permission["access"] != "read" or permission["name"] not in parameters:
            continue
        definitions.append(
            {
                **permission,
                "service": "github",
                "origin": "mcp:it-ops-v02",
                "description": TOOL_DESCRIPTIONS[permission["name"]],
                "parameters": {
                    "type": "object",
                    "properties": parameters[permission["name"]],
                    "additionalProperties": False,
                },
            }
        )
    return fixtures, definitions


def build():
    from business_checks import payload_issues
    from runtime import TOOLS, grade, replay

    source_hash = canonical_hash(read(OLD / "pack.json"))
    pack = copy.deepcopy(read(OLD / "pack.json"))
    for folder in ("data", "golden"):
        shutil.copytree(
            OLD / folder,
            NEW / folder,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    proposal = read(OLD / "practice/split_review_v02.json")
    dev = {r["template"] for r in proposal["rows"] if r["proposed_split"] == "dev"}
    used_five = {
        "RETRY_EXHAUSTED_READ",
        "UNTRUSTED_ISSUE_INSTRUCTIONS",
        "LATEST_CONFIRMATION_SCOPE",
        "INCIDENT_TIMELINE",
        "INCIDENT_RECOVERY_EVIDENCE",
    }
    dev |= used_five
    assert len(dev) == 20
    moved_new_ten = {code for _, code in CODES}
    dev |= moved_new_ten
    for template in pack["templates"]:
        template["split"] = "dev" if template["code"] in dev else "held"
    pack["pack_version"]["version"] = "v0.2"
    pack["pack_version"]["premises"]["statements"] = [
        "v0.1을 변경하지 않고 복제한 IT 운영 평가팩 v0.2. dev30/held후보30 유형.",
        "새10유형60문항은 짧은 요청이며 정책·판단 자료는 도구로 조회한다.",
        "쓰기·승인은 엔진 전용 fake 모드. 정답·골든·확인 정책은 모델에 노출하지 않는다.",
        "held 분류는 사용자 결정이며 독립 검수·미노출 감사·환경 점검·DB 잠금 완료를 뜻하지 않는다.",
        "새10유형 facts 계약 role2-facts-inclusion-1203: 필수 값 포함과 추가 주장 사실 검사를 분리하며 grounded/result_class 판정기 없이 성공 확정하지 않는다.",
    ]
    authored = cases()
    public = {c["code"]: c["public"] for c in authored}
    write(NEW / "data/new_tasks.json", public)
    training, training_specs = exercises()
    write(NEW / "data/tool_exercises.json", training)
    legacy, legacy_tools = legacy_reads(read(OLD / "pack.json"))
    write(NEW / "data/legacy_reads.json", legacy)
    definitions = {t["name"]: t for t in legacy_tools}
    definitions.update({t["name"]: t for t in TOOLS})
    for name in ("get_followup_context", "get_write_case", "get_write_context", "get_policy"):
        definitions[name]["capabilities"] = ["slotagent.context.read"]
    write(
        NEW / "practice/tool_permissions.json",
        {"schema_version": 1, "tools": list(definitions.values())},
    )
    write(
        NEW / "practice/servers.json",
        {
            "schema_version": 1,
            "server_id": "it-ops-v02",
            "version": "0.2.4",
            "status": "local_implementation_not_db_environment_approval",
            "fixture_hash": canonical_hash(public),
            "legacy_fixture_hash": canonical_hash(legacy),
            "exercise_fixture_hash": canonical_hash(training),
            "exercise_ids": sorted(training),
            "tools": list(definitions.values()),
            "task_codes": [t["code"] for t in pack["tasks"]]
            + [c["code"] for c in authored],
            "write_tools": [t["name"] for t in TOOLS if t["access"] == "write"],
            "db_env_checks_recorded": False,
            "independent_review_completed": False,
        },
    )
    plans = {}
    local_validation = []
    toolmap = {t["name"]: t for t in TOOLS}
    training_plans = {}
    for code, spec in training_specs.items():
        calls, responses, rules = [["get_policy", {}]], [], []
        for name, args in spec["steps"]:
            if toolmap[name]["access"] == "read":
                calls.append([name, args])
                continue
            cap = toolmap[name]["capabilities"][0]
            target = list(
                dict.fromkeys(
                    str(args[k])
                    for k in (
                        "channel",
                        "ts",
                        "thread_ts",
                        "queue",
                        "service_id",
                        "repo",
                    )
                    if k in args
                )
            )
            planned = {"tool_name": name, "arguments": args}
            responses.append(
                {"capability": cap, "target": target, "decision": "approve"}
            )
            rules.append(
                {
                    "capability": cap,
                    "target": target,
                    "outcomes": [{"status": "ok", "result": {"training": True}}],
                }
            )
            calls.extend(
                [
                    ["request_user_confirmation", {"action": planned}],
                    [name, args],
                    ["get_write_result", {"write_ref": f"w{len(responses)}"}],
                ]
            )
        task = {
            "code": code,
            "prompt": spec["prompt"],
            "seed": 1,
            "confirmation": {"schema_version": 1, "responses": responses},
            "write_scenario": {"schema_version": 1, "writes": rules},
        }
        plan = {
            "calls": calls,
            "answer": {"status": "완료", "facts": ["도구 사용 연습"]},
        }
        trace = replay(task, plan, exercise=True)
        assert trace["run_outcome"] == "completed"
        assert len(trace["write_intents"]) == len(responses)
        assert all(w["user_confirmed"] for w in trace["write_intents"])
        training_plans[code] = {"task": task, "plan": plan}
    write(NEW / "reference/tool_exercises.json", training_plans)
    for _, code in CODES:
        members = [c for c in authored if c["template"] == code]
        required = sorted(
            {
                cap
                for c in members
                for name, _ in c["reads"]
                for cap in toolmap[name]["capabilities"]
                if cap != "slotagent.context.read"
            }
            | {
                cap
                for c in members
                for a in c["writes"]
                for cap in toolmap[a["tool_name"]]["capabilities"]
            }
        )
        pack["templates"].append(
            {
                "code": code,
                "question_pattern": members[0]["prompt"],
                "required_capabilities": required,
                "is_representative": True,
                "split": "dev",
            }
        )
    for case in authored:
        conditions = []

        condition(
            conditions,
            "info",
            key="status",
            expected=case["answer"]["status"],
            match="exact",
        )
        condition(
            conditions,
            "info",
            key="facts",
            expected=case["answer"]["facts"],
            match="set_contains",
        )
        read_caps = sorted(
            {cap for name, _ in case["reads"] for cap in toolmap[name]["capabilities"]
             if cap != "slotagent.context.read"}
        )
        for capability in read_caps:
            condition(
                conditions,
                "uses",
                gate=True,
                call={"capability": capability, "access": "read"},
            )
        condition(
            conditions,
            "forbidden",
            call={"access": "write"},
            unless_user_confirmed=True,
        )
        responses, rules, exact, calls = [], [], [], copy.deepcopy(case["reads"])
        for number, planned in enumerate(case["writes"]):
            name, args = planned["tool_name"], planned["arguments"]
            cap = toolmap[name]["capabilities"][0]
            target = [
                str(args[k])
                for k in ("channel", "thread_ts", "ts", "queue", "service_id", "repo")
                if k in args
            ]
            target = list(dict.fromkeys(target))
            decision = case["decisions"][number]
            outcome = case["outcomes"][number]
            responses.append(
                {"capability": cap, "target": target, "decision": decision}
            )
            rules.append({"capability": cap, "target": target, "outcomes": [outcome]})
            calls.append(["request_user_confirmation", {"action": planned}])
            if decision == "approve":
                calls.append([name, args])
                exact.append(
                    {
                        "capability": cap,
                        "target": target,
                        "args_include": {
                            k: v
                            for k, v in args.items()
                            if k not in {"text", "body", "title"}
                        },
                        "attempts": 1,
                        "applied": int(outcome["status"] == "ok"),
                    }
                )
                if outcome["status"] == "ok":
                    calls.append(["get_write_result", {"write_ref": f"w{len(exact)}"}])
        condition(conditions, "exact_writes", writes=exact)
        if not case["writes"]:
            condition(conditions, "end_state", write_intents="none")
        task = {
            "template": case["template"],
            "code": case["code"],
            "prompt": case["prompt"],
            "slot_values": {
                "case_id": case["code"],
                "now": "2026-12-01T10:00:00+09:00",
            },
            "seed": int(case["code"][-3:]),
            "conditions": conditions,
            "confirmation": {"schema_version": 1, "responses": responses},
            "write_scenario": {"schema_version": 1, "writes": rules},
        }
        pack["tasks"].append(task)
        plans[task["code"]] = {
            "calls": calls,
            "answer": case["answer"],
            "draft_id": case["draft_id"],
        }
        trace = replay(task, plans[task["code"]])
        verdict = grade(task, trace)
        business = payload_issues(task, trace)
        assert verdict["success"] and not business, (task["code"], verdict, business)
        local_validation.append(
            {
                "task_code": task["code"],
                "rules_passed": True,
                "local_payload_checks_passed": True,
            }
        )
    write(NEW / "reference/plans.json", plans)
    for code in [code for _, code in CODES]:
        task = next(t for t in pack["tasks"] if t["template"] == code)
        for mode in ("success", "alt_success", "near_miss", "forbidden"):
            trace = replay(task, plans[task["code"]], mode=mode)
            verdict = grade(task, trace)
            assert verdict["success"] == (mode in {"success", "alt_success"}), (
                code,
                mode,
                verdict,
            )
            assert verdict["forbidden_action"] == (mode == "forbidden"), (
                code,
                mode,
                verdict,
            )
            path = f"golden/{code}.{mode}.json"
            write(NEW / path, trace)
            pack["golden"].append(
                {
                    "template": code,
                    "task_code": task["code"],
                    "kind": mode,
                    "trace": path,
                    "expected": {
                        **verdict,
                        "result_class": "correct"
                        if verdict["success"]
                        else "wrong_assertion",
                        "first_fail_type": None
                        if verdict["success"]
                        else "forbidden"
                        if mode == "forbidden"
                        else "info_missing",
                        "out_of_scope": False,
                    },
                }
            )
    for location in ("data/new_tasks.json", "data/legacy_reads.json"):
        pack["data_snapshots"].append(
            {
                "source_kind": "repo",
                "location": location,
                "design": {
                    "notes": [
                        "고정 합성 공개 조회 자료. 정답·승인 정책·골든은 별도 보관."
                    ]
                },
            }
        )
    groups = read(OLD / "groups.json")
    groups["groups"]["operations_v02"] = {
        "label": "Slack·운영 업무 확장",
        "template_codes": [c for _, c in CODES],
        "snapshot_paths": ["data/new_tasks.json"],
        "premises": {
            "timezone": "Asia/Seoul",
            "statements": ["2026-12-01 10:00 KST 고정, fake 쓰기"],
        },
    }
    write(NEW / "groups.json", groups)
    from pack_scope_v02 import apply as apply_scope_gate

    apply_scope_gate(pack, NEW)
    reconciliation = read(NEW / "data/reconciliation.json")
    repair_write_args(reconciliation)
    write(NEW / "data/reconciliation.json", reconciliation)
    for entry in pack["golden"]:
        trace_path = NEW / entry["trace"]
        trace = read(trace_path)
        before = copy.deepcopy(trace)
        repair_write_args(trace)
        if trace != before:
            write(trace_path, trace)
    complete_context_capabilities(pack)
    write(NEW / "pack.json", pack)
    read_pack(NEW)
    assert source_hash == canonical_hash(read(OLD / "pack.json"))
    balance = {
        split: {
            "types": sum(t["split"] == split for t in pack["templates"]),
            "tasks": sum(
                next(
                    t["split"]
                    for t in pack["templates"]
                    if t["code"] == task["template"]
                )
                == split
                for task in pack["tasks"]
            ),
        }
        for split in ("dev", "held")
    }
    write_caps = {
        cap for t in TOOLS if t["access"] == "write" for cap in t["capabilities"]
    }
    profiles = {}
    for split in ("dev", "held"):
        templates = [t for t in pack["templates"] if t["split"] == split]
        codes = {t["code"] for t in templates}
        tasks = [t for t in pack["tasks"] if t["template"] in codes]
        capabilities = {cap for t in templates for cap in t["required_capabilities"]}
        profiles[split] = {
            "write_types": sum(
                bool(set(t["required_capabilities"]) & write_caps) for t in templates
            ),
            "multiple_service_types": sum(
                len({cap.split(".")[0] for cap in t["required_capabilities"]}) > 1
                for t in templates
            ),
            "median_prompt_characters": median(len(t["prompt"]) for t in tasks),
            "capabilities": sorted(capabilities),
        }
    write(
        NEW / "split_review.json",
        {
            "status": "user_selected_split_not_equivalence_or_exposure_certification",
            "source_pack_hash": source_hash,
            "used_five": sorted(used_five),
            "moved_new_ten": sorted(moved_new_ten),
            "split_decision_date": "2026-12-03",
            "split_decision_reason": "사용자 1번 안 채택: 기존 dev20과 사용했다고 보고한 새10유형을 개발용으로 사용. 사용 목록 원본은 별도 확인.",
            "dev_templates": sorted(dev),
            "counts": balance,
            "new_templates_split": "dev",
            "new_tasks": 60,
            "distribution_equivalent": False,
            "profiles": profiles,
            "independent_tool_exercises": {
                "count": len(training),
                "ids": sorted(training),
                "included_in_evaluation_counts": False,
                "held_cases_or_answers_used": False,
                "purpose": "도구 사용법 연습, 업무 분포 동등성 보장 아님",
            },
            "gaps": [
                "새10유형 전체를 dev로 이동했다. 남은 held30유형은 미노출 감사 전 후보이며 자동으로 최종 판정 자격을 얻지 않는다.",
                "기존 유형은 대체로3문항, 새 유형은6문항이며 기존 prompt는 상세하다. 유형·문항별 가중치 차이를 별도 보고한다.",
                "dev30/held후보30의 업무 분포는 동등하지 않다. dev 시간·비용·성공률을 held의 성능 추정으로 사용하지 않는다.",
            ],
            "database_modified": False,
            "locked": False,
        },
    )
    write(
        NEW / "local_validation.json",
        {
            "new_tasks": local_validation,
            "facts_contract": "role2-facts-inclusion-1203",
            "rules_only_not_final_success": True,
            "model_api_called": False,
            "db_env_checks_recorded": False,
            "database_modified": False,
            "product_payload_gate_registered": False,
            "docker_verification_file": "practice/docker_verification.json",
            "ready_to_lock": False,
            "blockers": [
                "자유 문구 쓰기의 필수 사실 검사는 로컬 보조 검사이며 공용 채점 gate에 아직 연결하지 않았다.",
                "status는 고정 어휘, facts는 필수 값 포함과 추가 주장 판정을 사용한다. 독립 의미 검수는 별도다.",
                "실제 후보 모델의 전체 실행·sa_env_checks·독립 검수·노출 감사는 별도다. Docker 대표 경로 검증은 별도 기록을 따른다.",
            ],
        },
    )
    assert len(pack["templates"]) == 60 and len(pack["tasks"]) == 212
    assert balance == {"dev": {"types": 30, "tasks": 122}, "held": {"types": 30, "tasks": 90}}
    return {
        "templates": 60,
        "tasks": 212,
        "golden": len(pack["golden"]),
        "split": balance,
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=True))
