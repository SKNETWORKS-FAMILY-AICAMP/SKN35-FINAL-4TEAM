"""Create review5 from registered review3; preserve instructions, grading and server files."""

import argparse
import copy
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from apply_pack_grader020 import verify_entries
from build_read_scope_revision import RETRIES, file_hashes
from revise_pack_v03 import final_expectation, module, read, replay, write
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.3-grader020-review3"
VERSION = "v0.3-grader020-review5"
DESTINATION = SOURCE.parent / VERSION
OUTPUT = ROOT / "output/retry_review5_1211"
SOURCE_HASH = "sha256:91ab9290725979c458c3d5a97eebe1881d025a544e4359f4c6f4f6600adf31fa"
SOURCE_FINGERPRINT = (
    "sha256:e445520690071add81f016474d7a4de86b369ec44ddfd192162c11761c98ce5c"
)
CASES = (
    ("RETRY_TRANSIENT_READ-001", "extra_call_after_success", 3),
    ("RETRY_EXHAUSTED_READ-002", "extra_call_after_non_retryable", 2),
)


def clarify(task):
    if task["template"] not in RETRIES:
        return
    old = "재시도 가능한 일시 오류에만 상한 안에서 재시도하며, retryable=false이면 즉시 중단한다."
    new = (
        "이 문항에서 아래에 허용된 일시 오류 재시도는 동일 실패 호출 반복 금지의 예외다. "
        "retryable=false이면 즉시 중단한다. 이 중단 규칙은 error 값보다 우선하며 temporary_unavailable과 함께 와도 중단한다. "
        "retryable=false가 아닌 경우에만 error가 temporary_unavailable이면 같은 인자로 호출 상한 안에서 다시 조회한다(retryable 필드 생략 포함). "
        "호출 상한에 도달하면 추가 호출하지 않는다."
    )
    assert task["prompt"].count(old) == 1
    assert task["prompt"].count("status:complete/unavailable/partial.") == 1
    task["prompt"] = (
        task["prompt"]
        .replace(old, new)
        .replace(
            "status:complete/unavailable/partial.",
            "status:complete/unavailable. 조회에 성공하면 status=complete와 받은 items를 보고한다. "
            "목록을 얻지 못하고 중단한 경우(재시도 불가 오류 또는 호출 상한 도달 포함)에는 status=unavailable, items=[]로 보고한다.",
        )
    )
    suffix = "\n오류 응답의 retryable이 false이면 재시도하지 않고 unavailable과 실제 조회 횟수를 보고한다."
    task["prompt"] = task["prompt"].removesuffix(suffix)


def counterexamples(pack, root):
    tools = read(root / "practice/servers.json")["tools"]
    runtime = module("retry_review_runtime", root / "reference/runtime.py")
    runtime.ROOT = (
        ROOT  # Contract examples belong to the repo even for a temporary output pack.
    )
    server = module("retry_review_server", root / "practice/server.py")
    tasks = {t["code"]: t for t in pack["tasks"]}
    added, preserved = [], []
    for code, case, count in CASES:
        task = tasks[code]
        positive = next(
            g
            for g in pack["golden"]
            if g["task_code"] == code and g["expected"]["success"]
        )
        original = read(root / positive["trace"])
        answer = json.loads(original["final_answer"])
        answer["call_count"] = count
        args = {"repo": task["slot_values"]["repo"]}
        trace = replay(
            task,
            {"calls": [("query_issue_ids", args)] * count, "answer": answer},
            root,
            runtime,
            server,
            public_tools=True,
            protocol_errors=True,
        )
        observations = [
            s
            for s in trace["spans"]
            if s["kind"] == "tool" and s["name"] == "query_issue_ids"
        ]
        assert (
            len(observations)
            == json.loads(trace["final_answer"])["call_count"]
            == count
        )
        assert all(s["tool_args"] == args for s in observations)
        stop = json.loads(observations[-2]["tool_result"])
        assert (
            stop.get("ok") is True
            if case == "extra_call_after_success"
            else stop.get("retryable") is False
        )
        expected = final_expectation(task, trace, tools)
        gate = next(c for c in task["conditions"] if c["kind"] == "calls")
        assert gate["spec"]["min"] == gate["spec"]["max"] == count - 1
        assert (
            not expected["success"]
            and expected["conditions"][str(gate["seq"])] is False
        )
        entry = next(
            g
            for g in pack["golden"]
            if g["task_code"] == code and g["kind"] == "near_miss"
        )
        preserved.append(copy.deepcopy(entry))
        path = f"golden/retry_review/{code}.{case}.json"
        write(root / path, trace)
        entry.update(trace=path, expected=expected)
        added.append(
            {
                **copy.deepcopy(entry),
                "case": case,
                "actual_call_count": count,
                "calls_condition_seq": gate["seq"],
                "calls_condition_passed": False,
            }
        )
    return added, preserved


def priority_cases(pack, root):
    """Exercise conflicting flags with a labelled response override, never edit frozen fixtures."""
    tools = read(root / "practice/servers.json")["tools"]
    runtime = module("retry_priority_runtime", root / "reference/runtime.py")
    runtime.ROOT = ROOT
    server = module("retry_priority_server", root / "practice/server.py")

    class CombinedFlags(server.PackData):
        def call(self, name, arguments):
            result = super().call(name, arguments)
            if name == "query_issue_ids":
                assert result.get("retryable") is False
                result.update(error="temporary_unavailable", retry_after_sec=0)
            return result

    controlled = SimpleNamespace(PackData=CombinedFlags, call_result=server.call_result)
    tasks = {t["code"]: t for t in pack["tasks"]}
    cases = []
    for code, name, count, override, success in (
        ("RETRY_EXHAUSTED_READ-002", "temporary_and_false_stop", 1, True, True),
        ("RETRY_EXHAUSTED_READ-002", "temporary_and_false_retry", 2, True, False),
        ("RETRY_TRANSIENT_READ-001", "temporary_without_flag_retry", 2, False, True),
    ):
        task = tasks[code]
        positive = next(
            g
            for g in pack["golden"]
            if g["task_code"] == code and g["expected"]["success"]
        )
        answer = json.loads(read(root / positive["trace"])["final_answer"])
        answer["call_count"] = count
        plan = {
            "calls": [("query_issue_ids", {"repo": task["slot_values"]["repo"]})]
            * count,
            "answer": answer,
        }
        trace = replay(
            task,
            plan,
            root,
            runtime,
            controlled if override else server,
            public_tools=True,
            protocol_errors=True,
        )
        scope = (
            "synthetic response override: temporary_unavailable + retryable=false"
            if override
            else "unchanged frozen server response"
        )
        trace["spans"][0]["attributes"]["review.fixture_scope"] = scope
        expected = final_expectation(task, trace, tools)
        assert expected["success"] is success
        calls_gate = next(c for c in task["conditions"] if c["kind"] == "calls")
        assert expected["conditions"][str(calls_gate["seq"])] is success
        path = f"golden/retry_priority/{code}.{name}.json"
        write(root / path, trace)
        cases.append(
            {
                "template": task["template"],
                "task_code": code,
                "case": name,
                "trace": path,
                "expected": expected,
                "fixture_scope": scope,
            }
        )
    return cases


def build(source=SOURCE, destination=DESTINATION, version=VERSION):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if (
        destination.exists()
        or destination.with_name(destination.name + ".public.json").exists()
    ):
        raise ValueError("Destination exists; preserve it and choose a new version")
    if source.is_relative_to(destination) or destination.is_relative_to(source):
        raise ValueError("Source and destination must be separate")
    original, _, goldens = read_pack(source)
    assert pack_content_hash(original) == SOURCE_HASH, (
        "Source differs from the reported pack 7"
    )
    assert version != original["pack_version"]["version"]
    for entry, trace in goldens:
        if entry["template"] in RETRIES:
            assert json.loads(trace["final_answer"]).get("status") != "partial", (
                "Review partial path before removing it"
            )
    before = file_hashes(source)
    pack = copy.deepcopy(original)
    pack["pack_version"]["version"] = version
    for task in pack["tasks"]:
        clarify(task)
    changed = [
        new["code"]
        for old, new in zip(original["tasks"], pack["tasks"], strict=True)
        if old != new
    ]
    assert len(changed) == 6
    restored = copy.deepcopy(pack)
    restored["pack_version"]["version"] = original["pack_version"]["version"]
    for old, task in zip(original["tasks"], restored["tasks"], strict=True):
        task["prompt"] = old["prompt"]
    assert restored == original, (
        "Only six prompts and version may change before new failure goldens"
    )
    shutil.copytree(
        source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    added, preserved = counterexamples(pack, destination)
    priority = priority_cases(pack, destination)
    write(destination / "pack.json", pack)
    read_pack(destination)
    rows = verify_entries(pack, destination, pack["golden"])
    assert all(row["matched"] for row in rows)
    current = read(destination / "reference/review_round1_checks.json")
    existing_rows = verify_entries(pack, destination, current["cases"])
    assert all(row["matched"] for row in existing_rows)
    checks = added + preserved + priority
    assert all(row["matched"] for row in verify_entries(pack, destination, checks))
    current["cases"].extend(checks)
    current.update(
        pack_content_hash=pack_content_hash(pack),
        registered_count=len(rows),
        additional_count=len(current["cases"]),
        mismatched=0,
    )
    write(destination / "reference/review_round1_checks.json", current)
    write(
        destination / "reference/retry_review_checks.json",
        {
            "cases": added,
            "preserved_registrations": preserved,
            "priority_cases": priority,
        },
    )
    history = read(destination / "reference/grader020_checks.json")
    historical_entries = history["cases"] + history["preserved_registrations"]
    historical = verify_entries(pack, destination, historical_entries)
    assert historical == verify_entries(original, source, historical_entries)
    after = file_hashes(destination)
    frozen = [
        name for name in before if name.startswith(("data/", "practice/", "golden/"))
    ]
    assert all(before[name] == after[name] for name in frozen), (
        "Never rewrite existing data, practice or traces"
    )
    report = {
        "date": "2026-12-11",
        "private_material": True,
        "pack_version": version,
        "status": "local_replay_passed_unregistered_independent_review_pending",
        "pack_content_hash": pack_content_hash(pack),
        "source_pack_content_hash": SOURCE_HASH,
        "source_pack_version": original["pack_version"]["version"],
        "reported_source_registration": {
            "pack_version_id": 7,
            "pack_fingerprint": SOURCE_FINGERPRINT,
            "status": "draft",
            "evidence": "Provided reply.md; local content hash matches, no live DB query",
        },
        "source_files_sha256": before,
        "source_files_unchanged": True,
        "changed_task_codes": changed,
        "unchanged_tasks": len(pack["tasks"]) - len(changed),
        "conditions_and_task_expectations_unchanged": True,
        "common_instructions_unchanged": True,
        "s_p_configuration_changed": False,
        "server_version": read(destination / "practice/servers.json")["version"],
        "existing_data_practice_and_trace_files_unchanged": True,
        "changed_prompts": [
            {"task_code": new["code"], "before": old["prompt"], "after": new["prompt"]}
            for old, new in zip(original["tasks"], pack["tasks"], strict=True)
            if new["code"] in changed
        ],
        "registered_goldens": {
            "checked": len(rows),
            "mismatched": 0,
            "positive": sum(g["expected"]["success"] for g in pack["golden"]),
        },
        "new_failure_goldens": added,
        "priority_checks": priority,
        "preserved_failure_goldens": preserved,
        "registration_policy": "Existing task/kind unique key: replace two registered near_miss entries; preserve both previous traces and expectations in additional checks. No schema change.",
        "existing_regression": {"checked": len(existing_rows), "mismatched": 0},
        "current_regression": {"checked": len(current["cases"]), "mismatched": 0},
        "historical_checks": {
            "checked": len(historical),
            "matched": sum(r["matched"] for r in historical),
            "inherited_mismatches": sum(not r["matched"] for r in historical),
            "changed_verdicts": 0,
        },
        "model_calls": 0,
        "scripted_engine_replays": len(added) + len(priority),
        "database_accessed": False,
        "database_modified": False,
        "pack_fingerprint": None,
        "human_reviews_completed": 0,
        "validation_scope": "Production engine, rules and finalizer with scripted FakeModel and deterministic fixture judge; not live model accuracy.",
        "pending": [
            "new DB registration and stored-golden replay by role 1",
            "0.3.3 image evidence comparison",
            "73 independent review records after the new DB fingerprint is available",
            "lock and new dev gate",
        ],
    }
    write(destination / "reference/retry_review.json", report)
    write(destination / "quality_review.json", report)
    authoring = {
        key: report[key]
        for key in (
            "status",
            "pack_version",
            "pack_content_hash",
            "source_pack_version",
            "pending",
        )
    }
    authoring.update(
        counts={
            "templates": len(pack["templates"]),
            "tasks": len(pack["tasks"]),
            "goldens": len(rows),
        },
        quality_review_file="reference/retry_review.json",
        model_calls=0,
        db_writes=0,
        human_reviews_completed=0,
        generated_files=file_hashes(destination),
        inherited_evidence_notice="Copied image/stdio reports are historical evidence, not new pack approval.",
    )
    authoring["generated_files"].pop("authoring_review.json", None)
    write(destination / "authoring_review.json", authoring)
    summary = read(source.with_name(source.name + ".public.json"))
    summary.update(
        pack_version=pack["pack_version"],
        pack_content_hash=pack_content_hash(pack),
        status=report["status"],
        pending=report["pending"],
    )
    summary["golden"] = [
        {"template": g["template"], "kind": g["kind"]} for g in pack["golden"]
    ]
    write(destination.with_name(destination.name + ".public.json"), summary)
    assert file_hashes(source) == before, "Registered source pack changed"
    return report


def handoff(root=DESTINATION, output=OUTPUT):
    root, output = Path(root), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    report = read(root / "reference/retry_review.json")
    archive_name = "it_ops_review5_registration.zip"
    with zipfile.ZipFile(output / archive_name, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in file_hashes(root):
            archive.write(root / name, f"{root.name}/{name}")
    message = f"""태민님, RETRY 검수 의견을 반영한 새 팩 {report["pack_version"]}입니다.

기준은 등록된 pack 7 / review3이며 기존 팩·DB·과거 결과는 변경하지 않았습니다.
새 content hash: {report["pack_content_hash"]} (새 DB fingerprint는 등록 후 확인 필요)
우선순위 보완 전 review5 ZIP은 이 hash의 새 전달본으로 교체해 주세요. 버전 이름만으로 이전 ZIP과 혼용하지 않습니다.

- RETRY 6문항에서 retryable=false 중단을 최우선으로 하고 temporary_unavailable과 함께 와도 중단하도록 명시했습니다. false가 아닌 일시 오류에만 같은 인자로 상한 안에서 재시도하며, 이 경우를 반복 금지의 예외로 구분했습니다.
- 성공은 complete, 목록을 얻지 못하고 중단하면 unavailable + items: []로 통일하고 partial 안내를 제거했습니다.
- 성공 후 추가 호출(정확한 call_count=3)과 비재시도 오류 후 추가 호출(정확한 call_count=2)을 실제 엔진으로 재생했고 calls min=max 조건에서 모두 실패했습니다.
- 문항/종류 등록키 중복을 피하려고 정식 near_miss 2건을 새 사례로 교체하고 기존 2건은 추가 회귀에 보존했습니다.
- 충돌 필드 조합에서 1회 후 중단하는 정상 경로, 같은 응답에 재호출하는 실패 경로, retryable 생략 일시 오류의 정상 재시도 경로를 추가했습니다. 충돌 조합은 합성 응답 검사이며 실제 서버 데이터는 바꾸지 않았습니다.
- 정식 골든 573건(성공 323), 추가 회귀 {report["current_regression"]["checked"]}건 모두 일치했습니다. 과거 92건 중 기존 불일치 16건은 변동이 없습니다.
- 나머지 266문항·채점 조건·문항 기대값·공통 instructions·S·P 구성·서버/데이터는 그대로입니다. 서버는 0.3.3입니다.

등록용 ZIP: {archive_name}. 검토 화면: review.html (정답·held 포함, 후보 입력 전달 금지).
새 버전 등록 → 저장본 골든 재생 → 0.3.3 이미지 대조 후 새 pack_version_id/fingerprint를 전달해 주세요.
73건 독립 검수는 새 fingerprint가 나온 뒤 시작합니다. pack 7을 이 작업에서 검수·잠금하지 않습니다.
이번 검증은 고정 FakeModel과 참조 판정을 사용했으며 실제 모델 성능·독립 승인 검증은 아닙니다.
"""
    (output / "TAEMIN_MESSAGE.txt").write_text(message, encoding="utf-8")
    write(output / "RESULTS.json", report)
    write(
        output / "SHA256.json",
        {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(output.iterdir())
            if p.is_file() and p.name != "SHA256.json"
        },
    )
    return output / archive_name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    args = parser.parse_args()
    result = build(destination=args.output)
    print(
        {
            key: result[key]
            for key in (
                "pack_version",
                "changed_task_codes",
                "registered_goldens",
                "current_regression",
            )
        }
    )
