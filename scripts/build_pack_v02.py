"""Build a separate v0.2 pack without changing the v0.1 artifacts or writing to a DB."""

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
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def condition(conditions, kind, **spec):
    conditions.append(
        {
            "seq": len(conditions) + 1,
            "kind": kind,
            "spec": {"schema_version": 1, **spec},
        }
    )


def legacy_reads(pack):
    """Freeze public read responses from the established adapters, never their answers."""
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
                "description": f"Legacy frozen practice read: {permission['name']}",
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
    for template in pack["templates"]:
        template["split"] = "dev" if template["code"] in dev else "held"
    pack["pack_version"]["version"] = "v0.2"
    pack["pack_version"]["premises"]["statements"] = [
        "v0.1을 변경하지 않고 복제한 IT 운영 평가팩 v0.2. dev20/held40 유형.",
        "새10유형60문항은 짧은 요청이며 정책·판단 자료는 도구로 조회한다.",
        "쓰기·승인은 엔진 전용 fake 모드. 정답·골든·확인 정책은 모델에 노출하지 않는다.",
        "held 분류는 사용자 결정이며 독립 검수·미노출 감사·환경 점검·DB 잠금 완료를 뜻하지 않는다.",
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
    write(
        NEW / "practice/tool_permissions.json",
        {"schema_version": 1, "tools": list(definitions.values())},
    )
    write(
        NEW / "practice/servers.json",
        {
            "schema_version": 1,
            "server_id": "it-ops-v02",
            "version": "0.2.0",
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
                "split": "held",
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
            match="set_equal",
        )
        read_caps = sorted(
            {cap for name, _ in case["reads"] for cap in toolmap[name]["capabilities"]}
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
            "dev_templates": sorted(dev),
            "counts": balance,
            "new_templates_split": "held",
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
                "dev에는 Slack 검색·답글·기존 메시지 수정과 백업·스케줄러·큐·비용·취약점 업무 대표가 없다.",
                "기존 유형은 대체로3문항, 새 유형은6문항이며 기존 prompt는 상세하다. 유형·문항별 가중치 차이를 별도 보고한다.",
                "20/40과 새10유형 전체held를 유지하면 도구/업무 분포를 완전히 맞출 수 없다. 결과를 동등 분포로 해석하지 않는다.",
            ],
            "database_modified": False,
            "locked": False,
        },
    )
    write(
        NEW / "local_validation.json",
        {
            "new_tasks": local_validation,
            "model_api_called": False,
            "db_env_checks_recorded": False,
            "database_modified": False,
            "product_payload_gate_registered": False,
            "docker_verification_file": "practice/docker_verification.json",
            "ready_to_lock": False,
            "blockers": [
                "자유 문구 쓰기의 필수 사실 검사는 로컬 보조 검사이며 공용 채점 gate에 아직 연결하지 않았다.",
                "응답 status/facts 값의 표현 허용 범위를 독립 검수해야 한다. 현재 고정 구조화 응답 조건이다.",
                "실제 후보 모델의 전체 실행·sa_env_checks·독립 검수·노출 감사는 별도다. Docker 대표 경로 검증은 별도 기록을 따른다.",
            ],
        },
    )
    assert len(pack["templates"]) == 60 and len(pack["tasks"]) == 212
    assert balance["dev"]["types"] == 20 and balance["held"]["types"] == 40
    return {
        "templates": 60,
        "tasks": 212,
        "golden": len(pack["golden"]),
        "split": balance,
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=True))
