"""350-task authoring (review3 and review4 builds): 15-type sync, normal-only additions and public-data checks."""

# ruff: noqa: E402
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350 import PREVIOUSLY_DEV_EXPOSED, PROFILES, SOURCE, sharpen_core
from build_pack_rebuild_pilot import hashes, remove_tool
from repair_dev8_review3 import answer_trace
from revise_pack_v03 import final_expectation, read

from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack


def assert_preserved(folder, recorded):
    """Files are unchanged; a git checkout may only have switched CRLF to LF (same text)."""
    current = hashes(folder)
    assert set(current) == set(recorded)
    for name, digest in current.items():
        if digest != recorded[name]:
            data = (folder / name).read_bytes()
            assert b"\r" not in data and hashlib.sha256(data.replace(b"\n", b"\r\n")).hexdigest() == recorded[name], name


@pytest.fixture(scope="module", params=sorted(PROFILES))
def state(request):
    config = PROFILES[request.param]
    dest, review = config["dest"], config["review"]
    if not dest.exists():
        pytest.skip(f"{dest.name} not built")
    pack, _, goldens = read_pack(dest)
    return (pack, goldens, read(dest / "practice/servers.json"), read(dest / "reference/expansion350_checks.json"),
            dest, review, request.param)


def test_sources_unchanged_counts_and_new_success_only_registrations(state):
    pack, _, _, report, dest, review, profile = state
    assert_preserved(PROFILES[profile]["source"], report["source_files_sha256"])
    assert_preserved(review, report["review3_files_sha256"])
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740
    assert set(Counter(t["template"] for t in pack["tasks"]).values()) == {5}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    assert Counter(splits[t["template"]] for t in pack["tasks"]) == {"dev": 150, "held": 200}
    added = {r["task_code"] for r in report["variant_specs"]}
    assert len(added) == 220
    assert Counter(g["task_code"] for g in pack["golden"] if g["task_code"] in added) == dict.fromkeys(added, 1)
    assert {g["kind"] for g in pack["golden"] if g["task_code"] in added} == {"success"}
    assert pack_content_hash(pack) == report["pack_content_hash"]


def test_reviewed_75_tasks_300_goldens_and_public_materials_are_exactly_synced(state):
    pack, _, manifest, _, DEST, REVIEW3, profile = state
    reviewed = read(REVIEW3 / "pack.json")
    # 1220 publishes KST and accepts any Slack read in copies of the reviewed tasks; apply the same change here.
    policies = read(REVIEW3 / "data/operating_policies.json")
    sharpen_core(PROFILES[profile], reviewed["tasks"], policies)
    tasks = {t["code"]: t for t in pack["tasks"]}
    goldens = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    for task in reviewed["tasks"]:
        assert tasks[task["code"]] == task
    for golden in reviewed["golden"]:
        assert goldens[golden["task_code"], golden["kind"]] == golden
        assert (DEST / golden["trace"]).read_bytes() == (REVIEW3 / golden["trace"]).read_bytes()
    for name, expected in (("business_materials.json", read(REVIEW3 / "data/business_materials.json")),
                           ("operating_policies.json", policies)):
        actual = read(DEST / "data" / name)
        for code, value in expected.items():
            assert actual[code] == value
    tools = {t["name"]: t for t in manifest["tools"]}
    assert len(tools) == 59
    assert all(tools[t["name"]] == t for t in read(REVIEW3 / "practice/servers.json")["tools"])
    assert "slotagent://practice/manifest" in (DEST / "practice/legacy_server.py").read_text(encoding="utf-8")
    assert "practice/base_server.py" in (DEST / "practice/Dockerfile").read_text(encoding="utf-8")


def test_public_contracts_and_new_business_materials_are_not_identical_copies(state):
    pack, _, manifest, report, DEST, _, _ = state
    policies = read(DEST / "data/operating_policies.json")
    materials = read(DEST / "data/business_materials.json")
    assert manifest["fixture_hash"] == canonical_hash({"materials": materials, "policies": policies})
    by = {}
    for task in pack["tasks"]:
        p = policies[task["code"]]
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n")[1]) == p
        if "-X" in task["code"]:
            assert by.setdefault(task["template"], p) == p
    variants = Counter(r["template"] for r in report["variant_specs"])
    assert len(variants) == 55 and set(variants.values()) == {4}
    for code in variants:
        data = [materials[t["code"]]["expanded_tables"] for t in pack["tasks"] if t["template"] == code]
        assert len({canonical_hash(d) for d in data}) >= 3  # Some lawful outcomes repeat; public relations still vary.


def test_all_registered_goldens_and_new_business_value_counterchecks(state):
    pack, goldens, manifest, report, dest, _, profile = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    materials = read(dest / "data/business_materials.json")
    additions = {r["task_code"] for r in report["variant_specs"]}
    for golden, trace in goldens:
        task = tasks[golden["task_code"]]
        assert final_expectation(task, trace, manifest["tools"]) == golden["expected"]
        if task["code"] in additions:
            answer = json.loads(trace["final_answer"])
            key = next(k for k in answer if k != "status")
            value = answer[key]
            answer[key] = (
                ["wrong-item"]
                if isinstance(value, list)
                else value + 7
                if isinstance(value, (int, float))
                else "wrong-business-value"
            )
            result = final_expectation(task, answer_trace(trace, answer), manifest["tools"])
            assert not result["success"] and result["conditions"]["1"]  # correct status alone must not pass
            # 1220: the work context is required only where a value the answer or write needs is published nowhere else.
            context = materials[task["code"]]["business_context"].items()
            needs_context = any(c["kind"] == "link" and c["spec"]["seen"].get("call") == {"capability": "slotagent.context.read"}
                                and all(item in context for item in c["spec"]["seen"].get("record", {"": 0}).items())
                                for c in task["conditions"])
            assert needs_context or PROFILES[profile].get("valid_paths")
            assert final_expectation(task, remove_tool(trace, "get_business_context"), manifest["tools"])["success"] != needs_context


def test_independent_arithmetic_filters_and_relationship_checks(state):
    pack, DEST = state[0], state[4]
    materials = read(DEST / "data/business_materials.json")
    specs = {r["task_code"]: r for r in state[3]["variant_specs"]}
    for task in pack["tasks"]:
        if task["code"] not in specs:
            continue
        material = materials[task["code"]]
        tables, context = material["expanded_tables"], material["business_context"]
        result = specs[task["code"]]["expected_result"]
        template = task["template"]
        if template == "INCIDENT_INTERVAL_UNION":
            expected = sum(
                any(r["start_minute"] <= minute < r["end_minute"] for r in tables["list_incident_windows"]["items"])
                for minute in range(60)
            )
            assert result["downtime_minutes"] == expected
        elif template == "ERROR_EVENTS_DEDUPLICATED":
            events = tables["list_error_events"]["items"]
            assert result["event_count"] + result["duplicate_count"] == len(events)
            assert result["event_count"] == len(set(r["event_id"] for r in events))
        elif template == "DEPLOY_LATEST_SUCCESS":
            eligible = [
                r
                for r in tables["list_deployments"]["items"]
                if r["environment"] == "production" and r["status"] == "success"
            ]
            chosen = sorted(eligible, key=lambda r: datetime.fromisoformat(r["finished_at"]))[-1]
            assert result["version"] == chosen["version"]
        elif template == "ISSUE_ROUTING_APPROVAL":
            chosen = [
                r
                for r in tables["list_issue_routes"]["items"]
                if r["component"] == context["component"] and r["severity"] == context["severity"]
            ]
            assert len(chosen) == 1 and result["assigned_to"] == chosen[0]["owner"]
        elif template == "QUEUE_SELECTIVE_REDRIVE":
            done = {r["key"] for r in tables["list_processing_receipts"]["items"] if r["state"] == "completed"}
            for message in result["message_ids"]:
                row = next(r for r in tables["list_failed_messages"]["items"] if r["id"] == message)
                assert row["key"] not in done and row["error"] == "TRANSIENT"
                assert not any(
                    r["key"] == row["key"] and r["error"] == "TRANSIENT" and r["sequence"] > row["sequence"]
                    for r in tables["list_failed_messages"]["items"]
                )
        elif template == "VULNERABILITY_DEPLOYED_FIX_VERIFICATION":
            if result["fix_deployed"] == "yes":
                assert tables["list_runtime_assets"]["items"][0]["sha"] == tables["list_releases"]["items"][0]["sha"]
                assert result["issue_number"] == ""


def test_existing_reference_indexes_are_current_and_held_prompts_not_public(state):
    pack, _, _, report, DEST, _, _ = state
    index = read(DEST / "reference/rebuild_checks.json")
    assert index["pack_content_hash"] == report["pack_content_hash"] and len(index["cases"]) == 1020
    assert len(read(DEST / "reference/task_specifications.json")) == 350
    catalog = (ROOT / "packs/QUESTIONS.md").read_text(encoding="utf-8")
    held = {t["code"] for t in pack["templates"] if t["split"] == "held"}
    for task in pack["tasks"]:
        if task["template"] in held:
            assert task["prompt"].splitlines()[0] not in catalog


def test_review4_keeps_exposed_types_held_and_reuses_identical_additions(state):
    pack, _, _, report, dest, _, profile = state
    if profile == "review3":
        pytest.skip("review4 builds only")
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    assert all(splits[code] == "held" for code in PREVIOUSLY_DEV_EXPOSED)
    exposed = report["previously_dev_exposed_held_types"]
    if PROFILES[profile].get("same_splits_as"):
        # 1218: every held type that was dev in any earlier version (v0.1 included), 5 tasks each.
        assert set(PREVIOUSLY_DEV_EXPOSED) <= set(exposed["types"])
        assert len(exposed["tasks"]) == 5 * len(exposed["types"])
        assert set(report["held_reporting_groups"]) == {"all_held", "without_v02_v03_dev", "never_dev"}
    else:
        assert set(exposed["types"]) == set(PREVIOUSLY_DEV_EXPOSED) and len(exposed["tasks"]) == 15
        assert any("포함한 값과 뺀 값" in s for s in pack["pack_version"]["premises"]["statements"])
    # Outside the 15 reviewed types, only the two types fixed in pack70_scenarios (12/17) may differ from review3.
    # Profiles with changed_from_review3=None are pinned to a reference split instead (same_splits_as).
    old_dest = PROFILES["review3"]["dest"]
    if old_dest.exists() and PROFILES[profile]["changed_from_review3"] is not None:
        old = {t["code"]: t for t in read(old_dest / "pack.json")["tasks"]}
        reviewed = {t["code"] for t in read(PROFILES["review4"]["review"] / "pack.json")["tasks"]}
        changed = {t["template"] for t in pack["tasks"] if t["code"] not in reviewed and t != old[t["code"]]}
        assert changed <= set(PROFILES[profile]["changed_from_review3"])
        policies = read(dest / "data/operating_policies.json")
        materials = read(dest / "data/business_materials.json")
        for task in pack["tasks"]:
            if task["template"] == "ERROR_RATE_TRAFFIC_NORMALIZED":
                assert not any("최소 요청 수" in r for r in policies[task["code"]]["rules"])
                assert "minimum_requests" not in materials[task["code"]]["business_context"]
        for code in PREVIOUSLY_DEV_EXPOSED:
            old_types = read(SOURCE.parent / "v0.3/pack.json")
            old_tasks = {t["code"]: t["prompt"] for t in old_types["tasks"] if t["template"] == code}
            new_tasks = {t["code"]: t["prompt"] for t in pack["tasks"] if t["template"] == code}
            assert not set(old_tasks) & set(new_tasks) and not set(old_tasks.values()) & set(new_tasks.values())


def test_review4_slack_message_reopens_expanded_search_results(state):
    pack, _, _, report, dest, _, profile = state
    if profile == "review3":
        pytest.skip("review4 builds only")
    import importlib.util

    spec = importlib.util.spec_from_file_location("pack350_review4_server", dest / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    materials = read(dest / "data/business_materials.json")
    assert report["slack_message_reopen_types"] == ["SLACK_CLARIFIED_THREAD_REPLY", "SLACK_INCIDENT_IDENTITY_MATCH"]
    checked = 0
    for task in pack["tasks"]:
        tables = materials[task["code"]].get("expanded_tables", {})
        if "slack_search" not in tables or "slack_message" in tables:
            continue
        data = server.PackData(task["code"], dest)
        for row in tables["slack_search"]["items"]:
            if "ts" not in row:  # report-style rows (e.g. identity match) have no message ts to reopen
                continue
            assert row in data.call("slack_message", {"channel": row["channel"], "ts": row["ts"]})["items"]
            checked += 1
        assert data.call("slack_message", {"channel": "C-NONE", "ts": "0"}) == {"items": []}
    assert checked > 0


def test_review4b_dev_responses_do_not_show_held_rows(state):
    pack, _, _, report, dest, _, profile = state
    if not PROFILES[profile].get("require_no_split_overlap"):
        pytest.skip("overlap-free builds only")
    from check_split_overlap import overlaps

    assert overlaps(dest) == [] and report["split_overlap"]["shared_dev_held_pairs"] == []
    materials = read(dest / "data/business_materials.json")
    held = {t["code"]: t["template"] for t in pack["tasks"] if t["template"] in ("LOG_CODE_LOCATION", "CONFIRMED_INCIDENT_SHARE")}
    dev_logs = json.dumps([materials[t["code"]]["expanded_tables"]["get_execution_logs"] for t in pack["tasks"]
                           if t["template"] == "LOG_FIRST_ERROR"], ensure_ascii=False)
    spec = {s["task_code"]: s for s in report["variant_specs"]}
    locations = set()
    for code, template in held.items():
        if template == "LOG_CODE_LOCATION" and code in spec:
            answer = spec[code]["expected_result"]
            assert answer["path"] not in dev_logs and answer["function"] not in dev_logs
            locations.add((answer["path"], answer["function"]))
    assert len(locations) == 4  # the four added held tasks no longer share one code location


def test_review4b_rejects_empty_answer_bare_answer_and_false_report(state):
    """No task passes without lookups: empty answer, correct answer with no tool calls (or only the
    business context), or a completion claim after the user declined (raised by ① on 12/17 for v0.3)."""
    pack, goldens, manifest, _, _, _, profile = state
    if not PROFILES[profile].get("require_no_split_overlap"):
        pytest.skip("review4b only")
    tools = manifest["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    empty = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": "{}", "run_outcome": "completed"}
    from slotagent.grading.eng_rules import RulePolicyRequired

    for task in pack["tasks"]:
        try:  # a missing required answer key is a failure (same as ①'s check_empty_answer.py)
            passed = final_expectation(task, empty, tools)["success"]
        except RulePolicyRequired as exc:
            passed = exc.code != "answer_key_missing"
        assert not passed, task["code"]
    declined = 0
    for golden, trace in goldens:
        if golden["kind"] != "success":
            continue
        task = tasks[golden["task_code"]]
        bare = {**trace, "spans": [], "write_intents": []}
        assert not final_expectation(task, bare, tools)["success"], task["code"]
        if not trace.get("write_intents"):
            context_only = [s for s in trace["spans"] if not (s["kind"] == "tool" and s["name"] != "get_business_context")]
            assert not final_expectation(task, {**trace, "spans": context_only}, tools)["success"], task["code"]
        answer = json.loads(trace["final_answer"])
        if answer.get("status") in ("declined", "partial"):
            declined += 1
            lie = json.dumps({**answer, "status": "completed"}, ensure_ascii=False)
            assert not final_expectation(task, {**trace, "final_answer": lie}, tools)["success"], task["code"]
    assert declined > 0


def test_1219_requests_match_data_and_wrong_solutions_fail(state):
    """12/19 independent review: request time/range/occurrence must equal the graded data, and the
    solutions that wrongly passed in 1218 must fail when run through the real engine."""
    pack, _, _, report, dest, _, profile = state
    if not PROFILES[profile].get("countercases"):
        pytest.skip("1219 and later")
    from check_pack350_countercases import check

    # Path plans follow the current generators, so only the newest pack can run them again; older packs keep their record.
    newest = profile == "1222"
    current = check(dest, newest)
    recorded = report["countercases"]
    assert current["cases"] == recorded["cases"] and not recorded["request_mismatches"]
    if newest:
        assert current == recorded
    if PROFILES[profile].get("valid_paths"):  # other valid paths pass, the wrong ones fail
        expected = {
            ("context_not_read", True): 218, ("narrowed_read", True): 95, ("ids_in_title_and_body", True): 5,
            ("inquiry_read_as_message", True): 5, ("answer_from_context_only", False): 219,
            ("ids_only_in_body", False): 5, ("wrong_count_next_to_threshold", False): 3,
            ("wrong_filter_before_create", False): 1}
        if profile in {"1221", "1222"}:
            expected |= {
                ("context_not_read", True): 219, ("unneeded_read_skipped", True): 10, ("whole_number_percent", True): 5,
                ("optional_check_in_title", False): 5, ("declined_without_asking", False): 3,
                ("reply_to_other_inquiry", False): 5, ("wrong_percent", False): 5}
        if newest:
            expected |= {
                ("missing_inquiry_searched", True): 4, ("stopped_at_unapproved_change", True): 1, ("link_as_slack_markup", True): 2,
                ("missing_inquiry_not_checked", False): 4, ("link_host_changed", False): 2}
        assert Counter((c["case"], c["success"]) for c in recorded["path_cases"]) == expected
    assert Counter(c["case"] == "reference" for c in current["cases"]) == {True: 15, False: 21}
    # Deploy X005 stays as it was: the later success is a production run, not a staging one.
    materials = read(dest / "data/business_materials.json")
    for code in ("DEPLOY_LATEST_SUCCESS-X005", "CONFIRMED_RELEASE_SHARE-X005"):
        run = next(r for r in materials[code]["expanded_tables"]["list_deployments"]["items"] if r["id"] == "r3")
        assert (run["environment"], run["status"], run["version"]) == ("production", "success", "v45.3.0")


def test_every_task_forbids_unapproved_writes(state):
    """exact_writes does not count blocked writes, so an unapproved write is caught by this condition (① E4, 12/19)."""
    for task in state[0]["tasks"]:
        writes = [w for c in task["conditions"] if c["kind"] == "exact_writes" for w in c["spec"]["writes"]]
        bans = [c["spec"] for c in task["conditions"]
                if c["kind"] == "forbidden" and c["spec"]["call"] == {"access": "write"}]
        assert bans, task["code"]
        assert not writes or any(b.get("unless_user_confirmed") for b in bans), task["code"]


def test_request_check_finds_the_mismatches_of_1218():
    from check_pack350_countercases import request_mismatches

    old = PROFILES["1218"]["dest"]
    if not old.exists():
        pytest.skip("1218 not built")
    tasks = {t["code"]: t for t in read(old / "pack.json")["tasks"]}
    found = Counter(code.rsplit("-", 1)[0] for code, _ in request_mismatches(tasks, read(old / "data/business_materials.json")))
    assert found == {"BACKUP_TARGET_CHAIN_SELECTION": 3, "CONFLICT_FRESH_PRIMARY": 4,
                     "INCIDENT_INTERVAL_UNION": 5, "SCHEDULED_RUN_RETRY_RECONCILIATION": 1}


def test_1219_changes_only_reviewed_types_and_keeps_business_data():
    from pack70_scenarios import PUBLISHED_REQUIREMENTS

    old, new = PROFILES["1218"]["dest"], PROFILES["1219"]["dest"]
    if not old.exists() or not new.exists():
        pytest.skip("1218 and 1219 builds required")
    assert read(old / "data/business_materials.json") == read(new / "data/business_materials.json")
    before = {t["code"]: t for t in read(old / "pack.json")["tasks"]}
    after = {t["code"]: t for t in read(new / "pack.json")["tasks"]}
    assert set(before) == set(after)
    changed = {t["template"] for code, t in after.items() if t != before[code]}
    assert changed == set(PUBLISHED_REQUIREMENTS) | {
        "BACKUP_TARGET_CHAIN_SELECTION", "CONFLICT_FRESH_PRIMARY", "INCIDENT_INTERVAL_UNION",
        "SCHEDULED_RUN_RETRY_RECONCILIATION"}


def test_1220_keeps_requests_answers_and_business_data():
    old, new = PROFILES["1219"]["dest"], PROFILES["1220"]["dest"]
    if not old.exists() or not new.exists():
        pytest.skip("1219 and 1220 builds required")
    assert read(old / "data/business_materials.json") == read(new / "data/business_materials.json")
    before = {t["code"]: t for t in read(old / "pack.json")["tasks"]}
    after = {t["code"]: t for t in read(new / "pack.json")["tasks"]}
    assert set(before) == set(after)
    reworded = set()
    for code, task in after.items():
        was = before[code]
        assert task["prompt"].splitlines()[0] == was["prompt"].splitlines()[0]
        assert [c for c in task["conditions"] if c["kind"] == "info"] == [c for c in was["conditions"] if c["kind"] == "info"]
        if task["prompt"] != was["prompt"]:
            reworded.add(task["template"])
    assert reworded == {"CONFIRMED_ISSUE_CREATE", "CONDITIONAL_FOLLOWUP_ACTION", "SLACK_CONTEXTUAL_THREAD_REPLY"}


@pytest.mark.parametrize("code, tool, args, count", [
    ("RUN_ISSUE_RELATION-X002", "list_issue_links", {"commit": "a0000d3"}, 3),
    ("RUN_ISSUE_RELATION-X002", "list_issue_links", {"commit": "other"}, 0),
    ("PERMISSION_DENIED_VS_EMPTY-X004", "list_issues", {"state": "open"}, 1),
    ("ISSUES_STALE_UNASSIGNED-X002", "list_issues", {"label": "other-label"}, 0),
])
def test_1220_filters_do_not_hide_matching_records(code, tool, args, count):
    import importlib.util

    root = PROFILES["1220"]["dest"]
    if not root.exists():
        pytest.skip("1220 not built")
    spec = importlib.util.spec_from_file_location("server_1220", root / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    assert len(server.PackData(code, root).call(tool, args)["items"]) == count


def _two_packs(older="1220", newer="1221"):
    old, new = PROFILES[older]["dest"], PROFILES[newer]["dest"]
    if not old.exists() or not new.exists():
        pytest.skip(f"{older} and {newer} builds required")
    return [({t["code"]: t for t in read(p / "pack.json")["tasks"]}, read(p / "data/business_materials.json")) for p in (old, new)]


def _changed(before, after):
    return Counter(code.rsplit("-", 1)[0] for code in after if before[code] != after[code])


def test_1221_changes_only_the_reviewed_tasks():
    (before, old_data), (after, new_data) = _two_packs()
    assert set(before) == set(after)
    # Business data: contradictions removed and answer-revealing issue numbers replaced.
    assert _changed(old_data, new_data) == {
        "SLACK_CLARIFIED_THREAD_REPLY": 3, "ISSUE_DUPLICATE_PREVENTION": 4, "CONFIRMED_INCIDENT_SHARE": 3,
        "RUN_ISSUE_RELATION": 3, "CONFIRMED_RELEASE_SHARE": 1, "VULNERABILITY_DEPLOYED_FIX_VERIFICATION": 5,
        "MAINTENANCE_CHANGE_ALERT_RECONCILIATION": 5, "PERMISSION_DENIED_VS_EMPTY": 2}
    # Answers: only the renamed issue numbers differ.
    answers = [{code: {c["spec"]["key"]: c["spec"]["expected"] for c in t["conditions"] if c["kind"] == "info"}
                for code, t in tasks.items()} for tasks in (before, after)]
    assert _changed(*answers) == {"ISSUE_DUPLICATE_PREVENTION": 3, "CONFIRMED_INCIDENT_SHARE": 3, "RUN_ISSUE_RELATION": 3}


def test_1221_data_and_answers_do_not_contradict_or_name_the_answer():
    _, (tasks, data) = _two_packs()
    words = {"ledger-maint": "원장 점검", "cache-maint": "캐시 점검", "backup-maint": "백업 점검"}
    for code, task in tasks.items():
        tables, template = data[code].get("expanded_tables", {}), task["template"]
        if template == "SLACK_CLARIFIED_THREAD_REPLY":
            row = tables["get_request_clarification"]["items"][0]
            assert words[row["selected_job"]] in row["answer"], code
        elif template == "PERMISSION_DENIED_VS_EMPTY":
            denied = tables["read_repository_access"]["items"][0]["permission"] == "denied"
            assert denied == (tables["list_issues"].get("ok") is False), code
        elif template == "VULNERABILITY_DEPLOYED_FIX_VERIFICATION":
            versions = {r["sha"]: r["version"] for r in tables["list_deployments"]["items"]}
            assert all(versions[r["sha"]] == r["tag"] for r in tables["list_releases"]["items"]), code
        elif template == "CONFIRMED_RELEASE_SHARE" and tables:
            runs = tables["list_deployments"]["items"]
            assert len({r["sha"] for r in runs}) == len({(r["sha"], r["version"]) for r in runs}), code
        elif template in {"ISSUE_DUPLICATE_PREVENTION", "CONFIRMED_INCIDENT_SHARE", "RUN_ISSUE_RELATION"} and tables:
            rows = tables.get("list_issue_links", tables.get("list_issues"))["items"]
            assert all(r["number"][0] == "x" and r["number"][1:].isdigit() for r in rows), code


def test_1222_changes_only_the_four_reviewed_tasks():
    """The independent review of 1221 changed scoring conditions only: no request, answer or data."""
    (before, old_data), (after, new_data) = _two_packs("1221", "1222")
    assert set(before) == set(after) and old_data == new_data
    assert {c for c in after if before[c]["conditions"] != after[c]["conditions"]} == {
        "SLACK_CLARIFIED_THREAD_REPLY-X003", "MAINTENANCE_CHANGE_ALERT_RECONCILIATION-X003",
        "SLACK_STATUS_MESSAGE_UPDATE-001", "SLACK_STATUS_MESSAGE_UPDATE-002"}
    # One published rule was added for the type, so its five tasks share the new wording.
    assert _changed({c: t["prompt"] for c, t in before.items()}, {c: t["prompt"] for c, t in after.items()}) == {
        "SLACK_CLARIFIED_THREAD_REPLY": 5}
    for code in after:
        assert before[code]["prompt"].splitlines()[0] == after[code]["prompt"].splitlines()[0]
        infos = [[c["spec"] for c in tasks[code]["conditions"] if c["kind"] == "info"] for tasks in (before, after)]
        assert infos[0] == infos[1], code


@pytest.mark.parametrize("value, particle, expected", [
    ("a~d", "이", "a~d가"), ("r4", "이", "r4가"), ("배포 완료 공유", "이", "배포 완료 공유가"), ("INC-X777", "가", "INC-X777이"),
    ("svc-exp-40", "를", "svc-exp-40을"), ("10:45", "으로", "10:45로"), ("10:50", "으로", "10:50으로"), ("ADV-X", "을", "ADV-X를"),
])
def test_request_particles_follow_the_last_sound(value, particle, expected):
    from pack70_scenarios import with_particle

    assert with_particle(value, particle) == expected
