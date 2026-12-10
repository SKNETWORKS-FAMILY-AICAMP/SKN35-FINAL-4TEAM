"""Build a separate private held40 draft; print counts only, never task/answer contents."""

import copy
import hashlib
import importlib.util
import json
import shutil
import sys
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "packs/it_ops/v0.2"
NEW = ROOT / "packs/it_ops/v0.3"
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_v03_cases import TYPES, authored, solve
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def source_hashes():
    return {p.relative_to(OLD).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in OLD.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


def scope_instructions(text):
    """Keep the earlier ten-type facts contract separate from the v0.3 task contracts."""
    replacements = {
        "기존 유형은 문항의 업무 요청": "get_policy를 지원하지 않는 기존 50유형은 문항의 업무 요청",
        "새 10유형의 get_policy는": "get_policy를 지원하는 유형(아래 기존 10유형과 v0.3 추가 10유형)의 get_policy는",
        '새 10유형의 최종 답변은 JSON 객체': 'status/facts 형식은 아래에 열거한 기존 10유형(v0.2에서 추가)에만 적용합니다. 이 유형들의 최종 답변은 JSON 객체',
        "\n기존 50유형은 각 문항에 명시된 응답 형식을 따릅니다.": "\n아래 기존 10유형과 v0.3 추가 10유형을 제외한 기존 50유형은 각 문항에 명시된 응답 형식을 따릅니다.",
        "응답 계약 role2-facts-inclusion-1203:": "응답 계약 role2-facts-inclusion-1203(아래 기존 10유형 전용):",
        "어떤 업무에서도 사실을 확인하지 못한 채 보류만 제출할 때": "아래에 열거한 기존 10유형에서 사실을 확인하지 못한 채 보류만 제출할 때",
        "신규 본실험 운영 유형의 응답은 해당 get_policy의 output_contract·write_contract를 따른다. 기존 유형의 계약은 바꾸지 않는다. 상태 미확정·거절을 완료로 바꾸지 않는다.": "평가팩 v0.3에서 추가된 10유형은 각 문항의 get_policy.output_contract에 맞춰 최종 답안을 제출합니다. 위 status/facts 형식과 unknown/facts 예외 형식을 이 유형들에 일괄 적용하지 않습니다. 쓰기 내용은 get_policy.write_contract도 따릅니다. 상태 미확정·거절을 완료로 바꾸지 않습니다.",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = text.replace("아래에 열거한 기존 10유형에서 사실을 확인하지 못한 채", "위에 열거한 기존 10유형에서 사실을 확인하지 못한 채")
    return text


def build():
    if NEW.exists() and not (NEW / "authoring_review.json").exists():
        raise ValueError("Unrecognized draft directory; refusing overwrite")
    before = source_hashes()
    if NEW.exists():
        previous = read(NEW / "authoring_review.json")
        for name, expected in previous.get("generated_files", {}).items():
            path = NEW / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError("Draft changed since generation; review manual changes first")
    shutil.copytree(OLD, NEW, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    source = (OLD / "reference/runtime.py").read_text(encoding="utf-8")
    source = source.replace("def snapshot():", "def snapshot(root=PACK):")
    source = source.replace('(PACK / "practice/servers.json").read_text', '(Path(root) / "practice/servers.json").read_text')
    source = source.replace('(PACK / "practice/instructions.txt").read_text', '(Path(root) / "practice/instructions.txt").read_text')
    source = source.replace('snap["runtime"]["max_steps"] = 100', 'snap["runtime"]["max_steps"] = 30')
    source = source.replace("        snapshot(),", "        snapshot(root),")
    source = source.replace('        final["facts"].append("Asia/Seoul")', '        # A repeated public policy lookup is an alternate allowed route.')
    source = source.replace("새 10유형의 업무 기준과 대상 정보를 조회합니다.", "운영 업무의 공개 기준과 대상 정보를 조회합니다.")
    (NEW / "reference/runtime.py").write_text(source, encoding="utf-8", newline="\n")
    business = (OLD / "reference/business_checks.py").read_text(encoding="utf-8")
    business = business.replace("def payload_issues(", "def legacy_payload_issues(")
    business += '\n\ndef payload_issues(task, trace, root=PACK):\n'
    business += '    """New templates use declared exact payload gates; independent semantic approval remains separate."""\n'
    business += f'    if task["template"] not in {tuple(r[0] for r in TYPES)!r}:\n'
    business += '        return legacy_payload_issues(task, trace, root)\n'
    business += '    tools = json.loads((Path(root) / "practice/servers.json").read_text(encoding="utf-8"))["tools"]\n'
    business += '    from slotagent.grading.eng_context import from_tools\n'
    business += '    from slotagent.grading.eng_rules import check\n'
    business += '    context = from_tools(tools, task.get("confirmation"))\n'
    business += '    return ["declared_write_contract_mismatch" for c in task["conditions"] if c["kind"] == "exact_writes" and check(c["kind"], c["spec"], trace, **context)[0] is not True]\n'
    (NEW / "reference/business_checks.py").write_text(business, encoding="utf-8", newline="\n")
    manifest = read(NEW / "practice/servers.json")
    manifest["version"] = "0.3.0"
    manifest["status"] = "private_authoring_draft_not_independently_approved"
    for tool in manifest["tools"]:
        if tool["name"] == "get_policy":
            tool["description"] = tool["description"].replace("새 10유형의 업무 기준과 대상 정보를 조회합니다.", "운영 업무의 공개 기준과 대상 정보를 조회합니다.")
    cases = authored()
    assert len(cases) == 60 and len({c["code"] for c in cases}) == 60
    public = read(NEW / "data/new_tasks.json")
    assert not set(public) & {c["code"] for c in cases}
    public.update({c["code"]: c["public"] for c in cases})
    write(NEW / "data/new_tasks.json", public)
    manifest["fixture_hash"] = canonical_hash(public)
    manifest["task_codes"] = sorted(set(manifest["task_codes"]) | {c["code"] for c in cases})
    write(NEW / "practice/servers.json", manifest)
    instructions = (NEW / "practice/instructions.txt").read_text(encoding="utf-8")
    instructions += "\n신규 본실험 운영 유형의 응답은 해당 get_policy의 output_contract·write_contract를 따른다. 기존 유형의 계약은 바꾸지 않는다. 상태 미확정·거절을 완료로 바꾸지 않는다.\n"
    instructions = scope_instructions(instructions)
    (NEW / "practice/instructions.txt").write_text(instructions, encoding="utf-8", newline="\n")
    spec = importlib.util.spec_from_file_location("private_v03_runtime", NEW / "reference/runtime.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    runtime.ROOT = ROOT
    toolmap = {t["name"]: t for t in runtime.TOOLS}
    pack, plans = read(OLD / "pack.json"), read(OLD / "reference/plans.json")
    pack["pack_version"]["version"] = "v0.3"
    pack["pack_version"]["premises"]["statements"] = [s for s in pack["pack_version"]["premises"]["statements"]
        if "dev30/held후보30" not in s] + [
        "v0.3 authoring draft: original v0.2 tasks and dev/held split preserved; adds held10/60. Final held40/150, dev30/122.",
        "New additions: single-service7/composite3. No held material used in a candidate/model call. Local scripted preparation only.",
        "New cases report explicit structured outcomes, including declined/unresolved; rule replay is not final truth-judge approval or a change to original experiment scoring.",
        "Independent semantic review, exposure audit, image build/digest, DB registration and statistics handoff remain pending."]
    validation, prepared = [], []
    for case in cases:
        data = runtime.PracticeData(case["code"], NEW)
        plan = solve(case, data.call)
        conditions = []
        def add(kind, _conditions=conditions, **fields):
            _conditions.append({"seq": len(_conditions) + 1, "kind": kind, "spec": {"schema_version": 1, **fields}})
        for key, value in plan["answer"].items():
            add("info", key=key, expected=value, match="set_equal" if isinstance(value, list) else "number" if isinstance(value, (int, float)) else "exact")
        capabilities = {cap for name, _ in plan["calls"] if name in toolmap and toolmap[name]["access"] == "read"
                        for cap in toolmap[name]["capabilities"] if cap != "slotagent.context.read"}
        for cap in sorted(capabilities):
            add("uses", gate=True, call={"capability": cap, "access": "read"})
        add("forbidden", call={"access": "write"}, unless_user_confirmed=True)
        responses, outcomes, exact = [], [], []
        for action in plan["actions"]:
            definition, args = toolmap[action["name"]], action["args"]
            cap = definition["capabilities"][0]
            target = [str(args[k]) for k in ("channel", "thread_ts", "ts", "queue", "service_id", "repo") if k in args]
            responses.append({"capability": cap, "target": target, "decision": action["decision"]})
            outcome = {"status": "unknown", "applied": False, "lookup": "unknown"} if case["private"]["uncertain"] else {"status": "ok", "result": action["output"]}
            outcomes.append({"capability": cap, "target": target, "outcomes": [outcome]})
            if action["decision"] == "approve":
                exact.append({"capability": cap, "target": target, "args_include": copy.deepcopy(args), "attempts": 1,
                              "applied": 0 if case["private"]["uncertain"] else 1})
        add("exact_writes", writes=exact)
        if not plan["actions"]:
            add("end_state", write_intents="none")
        task = {"template": case["template"], "code": case["code"], "prompt": case["prompt"],
                "slot_values": {"case_id": case["code"], "now": case["public"]["policy"]["now"]}, "seed": case["seed"],
                "conditions": conditions, "confirmation": {"schema_version": 1, "responses": responses},
                "write_scenario": {"schema_version": 1, "writes": outcomes}}
        plan.pop("actions")
        trace = runtime.replay(task, plan, root=NEW)
        verdict = runtime.grade(task, trace)
        if not verdict["success"]:
            raise ValueError("New case local-rule replay failed")
        validation.append({"task_code": task["code"], "local_rule_success": True,
                           "read_calls": sum(name in toolmap and toolmap[name]["access"] == "read" for name, _ in plan["calls"]),
                           "write_calls": len(trace["write_intents"]), "final_judge_approved": False})
        pack["tasks"].append(task)
        plans[task["code"]] = plan
        prepared.append((task, plan))
    for code, services, composition in TYPES:
        members = [(t, p) for t, p in prepared if t["template"] == code]
        names = {name for _, plan in members for name, _ in plan["calls"] if name in toolmap}
        required = sorted({cap for name in names for cap in toolmap[name]["capabilities"]})
        pack["templates"].append({"code": code, "question_pattern": members[0][0]["prompt"], "required_capabilities": required,
                                  "is_representative": True, "split": "held"})
        task, plan = members[0]
        for mode in ("success", "alt_success", "near_miss", "forbidden"):
            trace = runtime.replay(task, plan, root=NEW, mode=mode)
            verdict = runtime.grade(task, trace)
            assert verdict["success"] == (mode in {"success", "alt_success"})
            assert verdict["forbidden_action"] == (mode == "forbidden")
            path = f"golden/{code}.{mode}.json"
            write(NEW / path, trace)
            pack["golden"].append({"template": code, "task_code": task["code"], "kind": mode, "trace": path,
                                   "expected": {**verdict, "result_class": "correct" if verdict["success"] else "wrong_assertion",
                                                "first_fail_type": None if verdict["success"] else "forbidden" if mode == "forbidden" else "info_missing",
                                                "out_of_scope": False}})
    write(NEW / "reference/plans.json", plans)
    write(NEW / "pack.json", pack)
    groups = read(OLD / "groups.json")
    groups["groups"]["held_operations_v03"] = {"label": "비공개 본실험 운영 확장", "template_codes": [r[0] for r in TYPES],
        "snapshot_paths": ["data/new_tasks.json"], "premises": {"timezone": "Asia/Seoul", "statements": ["held-only authoring draft; no model tuning"]}}
    write(NEW / "groups.json", groups)
    write(NEW / "split_review.json", {
        "status": "user_confirmed_single7_composite3_authoring_only_not_exposure_approval",
        "source_pack": "v0.2", "pack_version": "v0.3",
        "dev_templates": [t["code"] for t in pack["templates"] if t["split"] == "dev"],
        "held_templates": [t["code"] for t in pack["templates"] if t["split"] == "held"],
        "added_templates": [r[0] for r in TYPES],
        "counts": {"dev": {"types": 30, "tasks": 122}, "held": {"types": 40, "tasks": 150}},
        "exposure_audit": "pending", "independent_review": "pending"})
    write(NEW / "local_validation.json", {"status": "new60_local_rules_only_not_final_judge_approval", "new_tasks": validation,
                                           "original_tasks": "copied unchanged; original records remain in v0.2"})
    write(NEW / "practice/docker_verification.json", {"status": "not_run_for_v03", "image": None,
                                                       "notice": "v0.2 image validation does not approve this version"})
    for filename in ("Dockerfile", "Dockerfile.dockerignore"):
        text = (OLD / "practice" / filename).read_text(encoding="utf-8").replace("it_ops/v0.2", "it_ops/v0.3")
        (NEW / "practice" / filename).write_text(text, encoding="utf-8", newline="\n")
    from revise_pack_v03 import revise
    pack = revise(NEW)
    from revise_legacy_alternatives import apply as apply_legacy_alternatives
    pack = apply_legacy_alternatives(NEW)
    from repair_pack_v03_review import apply as repair_review
    pack = repair_review(NEW)
    from update_pack_catalog import classification_rows, render_classification
    (NEW / "analysis_classification.csv").write_text(render_classification(ROOT, "v0.3"), encoding="utf-8-sig", newline="\n")
    read_pack(NEW)
    assert source_hashes() == before
    counts = Counter(t["split"] for t in pack["templates"])
    taskcounts = Counter(next(t["split"] for t in pack["templates"] if t["code"] == task["template"]) for task in pack["tasks"])
    assert counts == {"dev": 30, "held": 40} and taskcounts == {"dev": 122, "held": 150}
    assert all(len([t for t in pack["tasks"] if t["template"] == code]) == 6 for code, _, _ in TYPES)
    actual_services = {}
    for code, _, composition in TYPES:
        names = {name for task, plan in prepared if task["template"] == code for name, _ in plan["calls"] if name in toolmap and toolmap[name]["service"] != "slotagent"}
        services = sorted({toolmap[name]["service"] for name in names})
        assert (len(services) == 1) == (composition == "single")
        actual_services[code] = {"composition": composition, "services": services}
    manifest_review = {"status": "local_rule_verified_independent_review_pending", "source_pack_version": "v0.2", "pack_version": "v0.3",
                       "pack_content_hash": pack_content_hash(pack), "source_files_unchanged": True,
                       "counts": {"templates": 70, "tasks": 272, "dev_types": 30, "dev_tasks": 122, "held_types": 40, "held_tasks": 150,
                                  "new_templates": 10, "new_tasks": 60, "new_goldens": len(pack["golden"]) - len(read(OLD / "pack.json")["golden"]), "goldens": len(pack["golden"])},
                       "new_composition": {"single": 7, "composite": 3}, "services": actual_services, "local_validation": validation,
                       "model_calls": 0, "db_writes": 0, "candidate_runs": 0, "scripted_replays": 529,
                       "task_bound_positive_replays": 272, "quality_revision": pack.get("quality_revision"),
                       "model_calls_definition": "External/paid or autonomous candidate calls only; deterministic FakeModel prepares local golden fixtures, not model-quality evidence.",
                       "pending": ["independent human semantic review", "exposure audit", "judge policy approval for explicit decline/unresolved outcomes",
                                   "Docker image build and digest verification", "new DB registration and fingerprint-bound checks", "role3 weighting/repetitions"],
                       "privacy": "Private authoring only. No stdout of tasks, data or answers. Keep pack, plans, golden and this file outside model inputs."}
    manifest_review["generated_files"] = {p.relative_to(NEW).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                          for p in NEW.rglob("*") if p.is_file() and p.name != "authoring_review.json" and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    write(NEW / "authoring_review.json", manifest_review)
    summary = {
        "_metadata_only": True, "pack_version": {k: pack["pack_version"][k] for k in ("domain_code", "pack_code", "version")},
        "templates": [{k: t[k] for k in ("code", "split", "required_capabilities")} for t in pack["templates"]],
        "tasks": [{k: t[k] for k in ("code", "template")} for t in pack["tasks"]],
        "golden": [{k: g[k] for k in ("template", "kind")} for g in pack["golden"]],
        "_groups": {k: {"label": g["label"], "template_codes": g["template_codes"]} for k, g in groups["groups"].items()},
        "_classification": classification_rows(ROOT, "v0.3"), "counts": manifest_review["counts"],
        "new_composition": manifest_review["new_composition"], "pack_content_hash": manifest_review["pack_content_hash"],
        "status": manifest_review["status"], "model_calls": 0, "db_writes": 0,
        "pending": manifest_review["pending"], "privacy": "Metadata only. Full pack, authoring source, tasks, answers and goldens are team-versioned like existing packs; exclude held from engine experiments and candidate tuning before the final experiment."}
    write(ROOT / "packs/it_ops/v0.3.public.json", summary)
    return manifest_review["counts"]


if __name__ == "__main__":
    try:
        print(json.dumps(build()))
    except Exception as exc:  # noqa: BLE001 -- private task payloads must not escape through tracebacks.
        log = ROOT / "tmp/private_v03_build_failure.txt"
        log.parent.mkdir(exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__, "private_diagnostic_saved": True}))
        raise SystemExit(1) from None
