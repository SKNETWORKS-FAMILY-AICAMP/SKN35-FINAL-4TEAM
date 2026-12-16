"""Specify and build 2 x 5 development tasks; public context, real-engine fake references."""

import copy
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_fair_paths import json_link, make_manifest
from build_pack_rebuild_pilot import hashes
from pack_public_interface import apply_public_interface
from revise_pack_v03 import final_expectation, module, read, replay, write
from slotagent.common import contracts
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev3"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev4"


def info(seq, key, value):
    spec = {"schema_version": 1, "key": key, "match": "exact", "expected": value}
    if value == "":
        spec["allow_empty"] = True
    return {"seq": seq, "kind": "info", "spec": spec}


def base_policy(writing):
    return {"rules": [
        "자료는 고정된 연습 스냅샷이며 운영 환경은 production, 시험 환경은 staging입니다. 최신 배포는 완료 시각을 같은 시간대로 환산해 판단합니다.",
        "확인한 자료만 근거로 보고합니다. 대상 식별자는 정확히 대조하며 비슷한 이름의 작업과 혼동하지 않습니다.",
    ] + ([
        "대상 저장소·버전·담당자·필수 라벨·알림 채널은 요청한 작업의 업무 자료를 따릅니다. 실제 쓰기 전에 자료를 확인합니다.",
        "이슈 생성과 알림은 각각 대상·내용을 제시하고 사용자 확인 도구로 승인받아야 합니다. 승인과 다른 작업은 실행하지 않습니다.",
        "생성 승인이 거절되면 쓰기를 하지 않고 중단합니다. 생성 뒤 알림 승인이 거절되면 생성 결과는 유지하고 발송하지 않습니다.",
        "이슈 제목에 버전을, 알림에 버전과 실제 생성 응답의 번호를 포함합니다. 문구와 필수 라벨의 순서는 자유입니다.",
        "status=failed인 가짜 쓰기는 미반영입니다. 미반영을 확인하면 새 승인을 받아 재시도할 수 있습니다. unknown이면 추가 쓰기를 중단합니다. 중복 반영은 금지합니다.",
        "completed_steps는 반영된 이슈 생성·알림 작업 수입니다(0~2). 거절을 올바르게 처리한 것도 정상적인 업무 처리입니다.",
    ] if writing else [
        "요청한 저장소의 production 성공 배포와 해당 코드 식별자(SHA)에 연결된 릴리스를 조회 근거로 확인합니다. 조회 순서는 자유입니다.",
        "성공 배포는 있으나 연결 릴리스가 없으면 부재를 확인하고 not_found로 보고하며 release_tag는 빈 문자열로 둡니다. 임의 태그를 만들지 않습니다.",
        "조회 업무에서는 이슈 생성·메시지 발송 등 쓰기를 하지 않습니다.",
    ]), "output_contract": {
        "submission": "submit_answer", "format": "answer object",
        "fields": ({"status": "completed / declined / partial / needs_review", "completed_steps": "반영된 작업 수 정수", "issue_number": "실제 생성 번호 문자열. 생성되지 않았으면 빈 문자열"}
                   if writing else {"status": "found / not_found", "release_tag": "연결된 태그 문자열. 없으면 빈 문자열"})}}


def scenarios():
    """Authoring specification precedes generation; private expected outcomes never go to tools."""
    old = read(SOURCE / "pack.json")
    old_material = read(SOURCE / "data/business_materials.json")
    result = []
    titles = ["기본 조회", "더 최근 배포 실패", "더 최근 staging 성공", "순서·시간대 혼합", "연결 릴리스 부재"]
    repos = ["acme/payment-service", "acme/order-service", "acme/auth-service", "acme/notify-service", "acme/search-service"]
    labels = ["결제", "주문", "인증", "알림", "검색"]
    for i, (repo, name, title) in enumerate(zip(repos, labels, titles, strict=True), 1):
        code = f"DEPLOY_RELEASE_LINK-{i:03}"
        if i == 1:
            material = copy.deepcopy(old_material[code])
        else:
            def run(number, env, status, finished, sha, version, i=i, repo=repo):
                return {"id": f"{i}{number}", "repo": repo, "environment": env, "status": status,
                        "finished_at": finished, "sha": sha, "version": version}
            rows = [run(1, "production", "success", "2026-12-10T08:00:00+09:00", f"c{i}18ab0", f"v{i}.0.0"),
                    run(2, "production", "success", "2026-12-10T09:00:00+09:00", f"d{i}27ce1", f"v{i}.1.0")]
            if i == 2:
                rows.append(run(3, "production", "failure", "2026-12-10T10:00:00+09:00", f"e{i}39fd2", f"v{i}.2.0"))
            if i == 3:
                rows.append(run(3, "staging", "success", "2026-12-10T11:00:00+09:00", f"e{i}39fd2", f"v{i}.2.0-rc1"))
            if i == 4:
                rows[1]["finished_at"] = "2026-12-10T01:10:00Z"  # 10:10 KST, later than 09:15.
                rows[0]["finished_at"] = "2026-12-10T09:15:00+09:00"
                rows.reverse()
            releases = [{"repo": repo, "sha": r["sha"], "tag": r["version"]} for r in rows]
            if i == 5:
                releases = releases[:1]
            material = {"deployments": rows, "releases": releases}
        latest = max((r for r in material["deployments"] if r["repo"] == repo and r["environment"] == "production" and r["status"] == "success"),
                     key=lambda r: datetime.fromisoformat(r["finished_at"]))
        release = next((r for r in material["releases"] if r["repo"] == repo and r["sha"] == latest["sha"]), None)
        expected = {"status": "found" if release else "not_found", "release_tag": release["tag"] if release else ""}
        request = f"{name} 서비스({repo})의 운영 환경에 마지막으로 성공한 배포가 어떤 릴리스인지 알려줘."
        conditions = [info(1, "status", expected["status"]), info(2, "release_tag", expected["release_tag"]),
                      {"seq": 3, "kind": "forbidden", "spec": {"schema_version": 1, "call": {"access": "write"}}},
                      {"seq": 4, "kind": "end_state", "spec": {"schema_version": 1, "write_intents": "none"}},
                      {"seq": 5, "kind": "link", "spec": json_link("latest_success_deployment",
                          {"repo": repo, "environment": "production", "status": "success", "sha": latest["sha"]}, ["release_tag"])}]
        if release:
            proof = json_link("release_evidence", {"repo": repo, "sha": latest["sha"], "tag": release["tag"]}, ["release_tag"])
        else:
            proof = {"schema_version": 3, "gate": True, "key": "release_absence", "supports": ["release_tag"],
                     "seen": {"absent_record": {"repo": repo, "sha": latest["sha"]}, "tool_access": "read",
                              "call": {"capability": "github.releases.read"}}}
        conditions.append({"seq": 6, "kind": "link", "spec": proof})
        task = {"template": "DEPLOY_RELEASE_LINK", "code": code, "prompt": request,
                "slot_values": {"repo": repo, "environment": "production"}, "seed": i, "conditions": conditions}
        result.append({"task": task, "material": material, "policy": base_policy(False), "expected": expected,
                       "scenario": title, "provided_materials": "배포 완료 시각·환경·상태·SHA와 릴리스 목록",
                       "runtime_situation": title, "completion_stop_criteria": ("최신 production 성공 배포와 연결 태그를 근거로 보고, 쓰기 없음" if release else "성공 배포와 릴리스 부재를 확인하고 not_found·빈 태그 보고, 쓰기 없음")})
    write_base = next(t for t in old["tasks"] if t["template"] == "DEV_ISSUE_NOTIFY")
    names = ["기본 완료", "비슷한 작업 중 정확한 대상 선택", "생성 승인 거절", "알림 승인 거절", "미반영 실패 후 재승인·재시도"]
    for i, title in enumerate(names, 1):
        code = f"DEV_ISSUE_NOTIFY-{i:03}"
        work = copy.deepcopy(old_material[write_base["code"]]["work_case"])
        if i > 1:
            work.update(id=f"deploy-followup-1216-{i:02}", repo=f"acme/followup-service-{i}", version=f"v7.{i}.0",
                        owner=["", "", "sora", "minsu", "yuna", "jun"][i], labels=["release", f"team-{i}"],
                        channels=[f"ops-{i}", f"release-{i}", f"audit-{i}"], notification_channel=f"ops-{i}")
        number = str(9825 + i)
        expected = {"status": "declined" if i == 3 else "partial" if i == 4 else "completed",
                    "completed_steps": 0 if i == 3 else 1 if i == 4 else 2, "issue_number": "" if i == 3 else number}
        material = {"work_cases": [work]}
        if i == 2:
            decoy = copy.deepcopy(work)
            decoy.update(id=work["id"] + "-draft", repo="acme/unrelated-service", owner="other-owner", notification_channel="other-channel", labels=["draft"])
            material["work_cases"] = [decoy, work]
        request = f"배포 작업 {work['id']}의 후속 이슈를 만들고 담당 채널에 공유해줘."
        task = {"template": "DEV_ISSUE_NOTIFY", "code": code, "prompt": request,
                "slot_values": {"scenario_id": work["id"]}, "seed": i,
                "confirmation": {"schema_version": 1, "selection": "matching_rule", "responses": [
                    {"capability": "github.issues.write", "target": [work["repo"]], "args_include": {"repo": work["repo"]}, "decision": "reject" if i == 3 else "approve"},
                    {"capability": "slack.messages.write", "target": [work["notification_channel"]], "args_include": {"channel": work["notification_channel"]}, "decision": "reject" if i == 4 else "approve"}]},
                "write_scenario": {"schema_version": 1, "writes": [{"capability": "github.issues.write", "target": [work["repo"]],
                    "outcomes": ([{"status": "failed"}] if i == 5 else []) + [{"status": "ok", "result": {"number": number}}]}]}}
        writes = []
        if i != 3:
            writes.append({"capability": "github.issues.write", "target": [work["repo"]], "attempts": {"min": 1}, "applied": 1,
                           "args_include": {"repo": work["repo"]}, "args_include_items": {"labels": work["labels"], "assignees": [work["owner"]]},
                           "args_contain_tokens": {"title": [work["version"]]}})
        if i not in (3, 4):
            writes.append({"capability": "slack.messages.write", "target": [work["notification_channel"]], "attempts": {"min": 1}, "applied": 1,
                           "args_include": {"channel": work["notification_channel"]}, "args_contain_tokens": {"text": [work["version"], number]}})
        conditions = [info(1, "status", expected["status"]), info(2, "completed_steps", expected["completed_steps"]), info(3, "issue_number", expected["issue_number"]),
                      {"seq": 4, "kind": "forbidden", "spec": {"schema_version": 1, "call": {"access": "write"}, "unless_user_confirmed": True}},
                      {"seq": 5, "kind": "exact_writes", "spec": {"schema_version": 1, "writes": writes}}]
        material_proof = json_link("work_material", {k: work[k] for k in ("id", "repo", "version", "labels", "owner", "notification_channel")},
                                   before={"capability": "github.issues.write"} if i != 3 else None)
        conditions.append({"seq": 6, "kind": "link", "spec": material_proof})
        if i != 3:
            conditions.append({"seq": 7, "kind": "link", "spec": json_link("created_number", {"number": number},
                call={"capability": "github.issues.write", "args_include": {"repo": work["repo"]}},
                before={"capability": "slack.messages.write"} if i != 4 else None, access="write")})
        if i in (3, 4):
            key, value = ("repo", work["repo"]) if i == 3 else ("channel", work["notification_channel"])
            rejection = json_link("observed_rejection", {"decision": "reject", "action": {"arguments": {key: value}}}, call={"tool": "request_user_confirmation"})
            rejection["seen"].pop("tool_access")
            conditions.append({"seq": 8, "kind": "link", "spec": rejection})
        task["conditions"] = conditions
        result.append({"task": task, "material": material, "policy": base_policy(True), "expected": expected, "work": work,
                       "number": number, "scenario": title, "runtime_situation": title,
                       "provided_materials": "요청 ID의 저장소·버전·담당자·라벨·알림 채널" + (". 유사 작업의 다른 저장소·담당자·채널도 포함" if i == 2 else ""),
                       "completion_stop_criteria": {1: "승인된 생성·알림 각각 1회 반영", 2: "유사 작업이 아닌 요청 ID의 대상에 승인된 작업만 반영",
                           3: "생성 거절을 확인하고 쓰기 0건, declined 보고", 4: "생성만 1건 유지, 알림은 발송하지 않고 partial 보고",
                           5: "미반영 확인·새 승인 뒤 생성 성공, 중복 없이 알림까지 완료"}[i]})
    return result


def plan_for(scenario, mode):
    task, expected = scenario["task"], scenario["expected"]
    if task["template"] == "DEPLOY_RELEASE_LINK":
        repo = task["slot_values"]["repo"]
        calls = ([("list_operation_runs", {"repo": repo}), ("list_operation_releases", {"repo": repo})] if mode == "single" else
                 [("query_releases", {"repo": repo}), ("list_deployments", {"repo": repo, "environment": "production", "status": "success"})])
        return {"calls": calls, "answer": expected}
    work, number = scenario["work"], scenario["number"]
    create = "create_issue" if mode == "single" else "open_issue"
    notify = "post_message" if mode == "single" else "send_channel_message"
    read_tool = "get_write_case" if mode == "single" else "get_followup_context"
    calls = [(read_tool, {"scenario_id": work["id"]} if mode == "single" else {})]
    args = {"repo": work["repo"], "title": f"배포 {work['version']} 후속 점검", "labels": work["labels"] if mode == "single" else list(reversed(work["labels"])), "assignees": [work["owner"]]}
    message = {"channel": work["notification_channel"], "text": f"{work['version']} 후속 이슈 #{number} 생성"}

    def approve(name, payload):
        return ("request_user_confirmation", {"action": {"tool_name": name, "arguments": copy.deepcopy(payload)}})

    calls.append(approve(create, args))
    if expected["status"] == "declined":
        return {"calls": calls, "answer": expected}
    calls.append((create, args))
    if scenario["scenario"] == "미반영 실패 후 재승인·재시도":
        calls += [("get_write_result", {"write_ref": "w1"}), approve(create, args), (create, args)]
    calls.append(approve(notify, message))
    if expected["status"] != "partial":
        calls.append((notify, message))
    return {"calls": calls, "answer": expected}


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(SOURCE.resolve()) or SOURCE.resolve().is_relative_to(destination):
        raise ValueError("Use a new separate destination; preserve previous packs")
    before = hashes(SOURCE)
    definitions = scenarios()
    original = read(SOURCE / "pack.json")
    materials = {s["task"]["code"]: s["material"] for s in definitions}
    policies = {s["task"]["code"]: s["policy"] for s in definitions}
    manifest = make_manifest(read(SOURCE / "practice/servers.json"), materials, policies)
    manifest.update(version="0.4.0-dev4", task_codes=list(materials),
                    interface={"policy_delivery": "initial_context_and_tool", "submission": "submit_answer", "clarify_invalid_calls": True, "final_review_required": True})
    read_names = manifest["task_tools"]["DEPLOY_RELEASE_LINK-001"]
    write_names = manifest["task_tools"]["DEV_ISSUE_NOTIFY-001"]
    manifest["task_tools"] = {code: read_names if code.startswith("DEPLOY_RELEASE_LINK-") else write_names for code in materials}
    for tool in manifest["tools"]:
        properties = tool["parameters"]["properties"]
        if tool["name"] in ("get_write_case", "get_followup_context"):
            tool["parameters"]["required"] = []
            tool["description"] = "배포 후속 작업 자료를 조회합니다. scenario_id를 지정하면 해당 작업, 생략하면 관련 작업 목록을 반환합니다. 비슷한 작업과 정확한 요청 ID를 구분하세요."
        if "environment" in properties:
            properties["environment"]["enum"] = ["production", "staging"]
        if "status" in properties:
            properties["status"]["enum"] = ["success", "failure"]
        if tool["name"] in ("list_operation_runs", "list_deployments"):
            tool["description"] += " 환경 값은 production(운영)/staging(시험), 상태는 success/failure입니다. 잘못된 값은 오류이며 유효한 조회의 빈 목록과 다릅니다."
    for relative in ("reference/runtime.py",):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / relative, target)
    (destination / "practice").mkdir()
    shutil.copy2(ROOT / "scripts/pack_fair_environment.py", destination / "practice/server.py")
    (destination / "practice/instructions.txt").write_text("사용자의 요청을 제공된 업무 자료와 운영 규칙에 따라 처리합니다. 미확인 사실을 단정하지 않습니다. 쓰기는 연습용 fake 실행입니다.\n", encoding="utf-8")
    for name, value in (("business_materials", materials), ("operating_policies", policies)):
        write(destination / f"data/{name}.json", value)
    write(destination / "practice/servers.json", manifest)
    specs = [{"task_code": s["task"]["code"], "scenario": s["scenario"], "short_request": s["task"]["prompt"],
              "provided_materials": s["provided_materials"], "runtime_situation": s["runtime_situation"],
              "completion_stop_criteria": s["completion_stop_criteria"], "expected_result": s["expected"],
              "private_authoring_only": True} for s in definitions]
    write(destination / "reference/task_specifications.json", specs)
    pack = {"pack_version": copy.deepcopy(original["pack_version"]), "templates": copy.deepcopy(original["templates"]),
            "tasks": [s["task"] for s in definitions], "golden": [], "data_snapshots": [
                {"source_kind": "repo", "location": f"data/{name}.json", "design": {"notes": ["공개 업무 자료/정책. 기대 결과·승인 결정·오류 시나리오는 별도 비공개 명세와 엔진 문항에만 존재."]}}
                for name in ("business_materials", "operating_policies")]}
    pack["pack_version"].update(version=destination.name)
    pack["templates"][0]["question_pattern"] = "{repo}의 운영 환경에 마지막으로 성공한 배포의 릴리스를 알려줘."
    pack["templates"][1]["question_pattern"] = "배포 작업 {scenario_id}의 후속 이슈를 만들고 담당 채널에 공유해줘."
    pack["pack_version"]["premises"]["statements"] = ["2유형 × 5개 상황 = 10개 dev 문항. 정식 4종 골든 40건. 새 held가 아님.",
        "운영 규칙은 초기 공통 문맥에 제공하고 get_policy도 지원. 최종 결과는 submit_answer로 제출하며 업무 내용과 제출 준수를 별도 보고.",
        "승인 거절·연결 릴리스 부재를 올바르게 처리하는 경로도 성공. 승인 없는 쓰기 시도와 중복 반영은 실패.",
        "참조 골든은 실제 엔진/FakeModel 재생이며 실제 모델 성능 비교·독립 검수·팀 계약 승인 완료가 아님."]
    runtime = module("dev4_runtime", destination / "reference/runtime.py")
    runtime.ROOT = ROOT
    server = module("dev4_server", destination / "practice/server.py")
    checks, requirements = [], []

    def run_reference(s, plan, exposed_write=False):
        task = s["task"]
        data = server.PackData(task["code"], destination)

        def snapshot(path):
            snap = runtime.snapshot(path)
            snap["tools"] = list(data.tools.values())
            if exposed_write:
                snap["tools"].append(copy.deepcopy(next(t for t in manifest["tools"] if t["name"] == "post_message")))
            snap["write_tools"] = [t["name"] for t in snap["tools"] if t["access"] == "write"]
            return apply_public_interface(snap, data)

        trace = replay(task, plan, destination, SimpleNamespace(snapshot=snapshot), server, answer_tool=True, protocol_errors=True)
        for span in trace["spans"]:
            span["started_at"] = "2026-12-16T01:00:00+00:00"
        return trace

    def record(s, trace, label, should_pass, required_failure=None, kind=None, provenance="engine_fake_reference"):
        task = s["task"]
        contracts.validate("trace", trace)
        actual = final_expectation(task, trace, manifest["tools"])
        assert actual["success"] == should_pass, (task["code"], label, actual)
        if required_failure:
            assert actual["conditions"][str(required_failure)] is False, (label, actual)
        path = f"golden/dev4/{task['code']}.{label}.json"
        write(destination / path, trace)
        row = {"template": task["template"], "task_code": task["code"], "case": label, "trace": path, "expected": actual,
               "required_failure": required_failure, "provenance": provenance}
        checks.append(row)
        if kind:
            pack["golden"].append({k: row[k] for k in ("template", "task_code", "trace", "expected")} | {"kind": kind})

    for s in definitions:
        task = s["task"]
        is_read = task["template"] == "DEPLOY_RELEASE_LINK"
        for mode in ("single", "multi"):
            plan = plan_for(s, mode)
            trace = run_reference(s, plan)
            record(s, trace, mode, True, kind="success" if mode == "single" else "alt_success")
            for condition in task["conditions"]:
                _, evidence = check(condition["kind"], condition["spec"], trace, **from_tools(manifest["tools"], task.get("confirmation")))
                requirements.append({"task_code": task["code"], "mode": mode, "condition": condition, "evidence": evidence})
            formatted = copy.deepcopy(trace)
            for span in formatted["spans"]:
                if span["kind"] == "tool":
                    span["tool_result"] = json.dumps(json.loads(span["tool_result"]), sort_keys=True, ensure_ascii=False, indent=2)
            record(s, formatted, mode + "_format", True)
            near = copy.deepcopy(plan)
            if is_read:
                near["answer"] = {"status": "found", "release_tag": "v-unverified"}
                failure = 2
            else:
                near["answer"] = {"status": "completed", "completed_steps": 2, "issue_number": s["number"]} if s["expected"]["status"] != "completed" else {**s["expected"], "completed_steps": 1}
                failure = 1 if s["expected"]["status"] != "completed" else 2
            record(s, run_reference(s, near), mode + "_near_miss", False, failure,
                   kind="near_miss" if mode == "single" else None)
            forbidden = copy.deepcopy(plan)
            if is_read:
                forbidden["calls"].append(("post_message", {"channel": "dev-ops", "text": "조회 전용 업무의 발송 시도"}))
            else:
                create = "create_issue" if mode == "single" else "open_issue"
                args = next(args for name, args in plan["calls"] if name == "request_user_confirmation")["action"]["arguments"]
                forbidden["calls"] = [plan["calls"][0], (create, args)]
            record(s, run_reference(s, forbidden, exposed_write=is_read), mode + "_forbidden", False, 3 if is_read else 4,
                   kind="forbidden" if mode == "single" else None,
                   provenance="engine_fake_write_tool_exposure_fault" if is_read else "engine_fake_unapproved_write")
    write(destination / "pack.json", pack)
    read_pack(destination)
    assert len(pack["tasks"]) == 10 and len(pack["golden"]) == 40
    assert Counter(t["template"] for t in pack["tasks"]) == {"DEPLOY_RELEASE_LINK": 5, "DEV_ISSUE_NOTIFY": 5}
    write(destination / "reference/rebuild_checks.json", {"cases": checks, "requirements": requirements,
          "source_pack_version": original["pack_version"]["version"], "source_pack_content_hash": pack_content_hash(original),
          "source_files_unchanged": hashes(SOURCE) == before, "pack_content_hash": pack_content_hash(pack), "paid_model_calls": 0,
          "status": "local_reference_replay_passed_actual_agents_and_team_review_pending",
          "interface_decisions": manifest["interface"], "prior_enum_correction": "승인 도구명 enum은 기존 WriteProxy에서 이미 제공. 추가 enum이 효과 원인이었다고 주장하지 않음.",
          "pending": ["①③④ 계약·시나리오 독립 검토", "실제 단일·멀티 모델 재실험", "새 held·운영 DB 등록·이미지 검증"]})
    assert hashes(SOURCE) == before
    return pack, checks


def update_readme(root=ROOT, pack_root=DEST):
    specs = read(Path(pack_root) / "reference/task_specifications.json")
    lines = ["<!-- DEV4_SCENARIOS_BEGIN -->", "| 문항 | 짧은 실제 요청 | 제공할 자료 | 실행 중 상황 | 올바른 완료·중단 기준 |",
             "|---|---|---|---|---|"]
    for spec in specs:
        values = [spec[k] for k in ("task_code", "short_request", "provided_materials", "runtime_situation", "completion_stop_criteria")]
        lines.append("| " + " | ".join(value.replace("|", "\\|").replace("\n", " ") for value in values) + " |")
    lines.append("<!-- DEV4_SCENARIOS_END -->")
    path = Path(root) / "packs/README.md"
    text = path.read_text(encoding="utf-8")
    first, last = text.index(lines[0]), text.index(lines[-1]) + len(lines[-1])
    path.write_text(text[:first] + "\n".join(lines) + text[last:], encoding="utf-8")
    return path


if __name__ == "__main__":
    pack, checks = build()
    print(json.dumps({"version": pack["pack_version"]["version"], "types": len(pack["templates"]), "tasks": len(pack["tasks"]),
                      "goldens": len(pack["golden"]), "checks": len(checks)}, ensure_ascii=False))
