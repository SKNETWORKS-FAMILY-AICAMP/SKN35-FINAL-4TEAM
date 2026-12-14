"""Prepare private review evidence; DB access is SELECT-only and never creates approvals."""

import argparse
import copy
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.3"
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]
from apply_pack_grader020 import verify_entries
from check_practice_environment import scan_prompt
from revise_pack_v03 import classify_reference
from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.engine.advance import GRADER_VERSION
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, pack_readiness, read_pack


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review_readiness(database, condition_checks=None):
    checks_passed = (condition_checks or {}).get("verified", False)
    blockers = [] if checks_passed else ["required_labels_order_independent", "actual_read_call_limits", "pagination_cursor_chain"]
    if condition_checks and condition_checks.get("round1_verified") is False:
        blockers.append("round1_regression")
    if condition_checks and condition_checks.get("current_image_verified") is False:
        blockers.append("current_practice_image")
    if database["status"] != "matched" or not database.get("pack_fingerprint") or not database.get("pack_version_id"):
        blockers.append("final_database_binding")
    return {"independent_review_eligible": not blockers, "blocking_reasons": blockers,
            "status": "draft_blocked" if blockers else "ready_for_independent_review",
            "requirements_source": "grader 0.2.0 condition integration and deterministic regression"}


def database_evidence(pack, snapshots, goldens):
    from slotagent.common.db import connect

    with connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        rows = conn.execute(
            "SELECT pack_version_id,domain_code,pack_code,version,status FROM sa_pack_versions ORDER BY pack_version_id"
        ).fetchall()
        keys = ("pack_version_id", "domain_code", "pack_code", "version", "status")
        available = [dict(zip(keys, row)) for row in rows]
        version = pack["pack_version"]
        targets = [
            r
            for r in available
            if all(r[k] == version[k] for k in ("domain_code", "pack_code", "version"))
        ]
        result = {
            "status": "target_not_found",
            "database_name": conn.info.dbname,
            "available_packs": available,
            "pack_version_id": None,
            "pack_fingerprint": None,
            "database_modified": False,
        }
        if not targets:
            return result
        if len(targets) != 1:
            raise ValueError("Ambiguous target pack")
        target = targets[0]
        pid = target["pack_version_id"]
        readiness = pack_readiness(conn, pid)
        template_rows = conn.execute(
            "SELECT to_jsonb(t) FROM sa_templates t WHERE pack_version_id=%s", (pid,)
        ).fetchall()
        template_codes = {r[0]["template_id"]: r[0]["code"] for r in template_rows}
        task_rows = conn.execute(
            "SELECT to_jsonb(k) FROM sa_tasks k JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s",
            (pid,),
        ).fetchall()
        conditions = conn.execute(
            "SELECT to_jsonb(c) FROM sa_answer_conditions c JOIN sa_tasks k USING(task_id) JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s",
            (pid,),
        ).fetchall()
        template_keys = (
            "code",
            "question_pattern",
            "value_rule",
            "is_representative",
            "split",
            "required_capabilities",
        )
        template_defaults = {
            "value_rule": {},
            "is_representative": False,
            "split": "held",
            "required_capabilities": [],
        }

        def template_record(template):
            return {k: template.get(k, template_defaults.get(k)) for k in template_keys}

        task_keys = (
            "code",
            "prompt",
            "slot_values",
            "seed",
            "confirmation",
            "write_scenario",
        )

        def task_record(task, template, clauses):
            return {
                **{k: task.get(k) for k in task_keys},
                "template": template,
                "conditions": sorted(
                    [{k: c[k] for k in ("seq", "kind", "spec")} for c in clauses],
                    key=lambda c: c["seq"],
                ),
            }

        db_tasks = {
            r[0]["code"]: task_record(
                r[0],
                template_codes[r[0]["template_id"]],
                [c[0] for c in conditions if c[0]["task_id"] == r[0]["task_id"]],
            )
            for r in task_rows
        }
        local_tasks = {
            t["code"]: task_record(t, t["template"], t["conditions"])
            for t in pack["tasks"]
        }
        db_snapshots = conn.execute(
            "SELECT location,content_hash,design,source_kind FROM sa_data_snapshots WHERE pack_version_id=%s",
            (pid,),
        ).fetchall()
        db_goldens = conn.execute(
            "SELECT t.code,g.kind,g.trace,g.expected FROM sa_golden_trajectories g JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s",
            (pid,),
        ).fetchall()
        actual_goldens = {}
        for code, kind, trace, expected in db_goldens:
            trace = copy.deepcopy(trace)
            attrs = trace["spans"][0].get("attributes", {})
            task_code = attrs.pop("golden.task_code", None)
            actual_goldens[code + "/" + kind + "/" + str(task_code)] = {
                "task_code": task_code,
                "trace": trace,
                "expected": expected,
            }
        local_goldens = {
            g["template"] + "/" + g["kind"] + "/" + g["task_code"]: {
                "task_code": g["task_code"],
                "trace": trace,
                "expected": g["expected"],
            }
            for g, trace in goldens
        }
        comparisons = {
            "templates": (
                {r[0]["code"]: template_record(r[0]) for r in template_rows},
                {t["code"]: template_record(t) for t in pack["templates"]},
            ),
            "tasks_and_conditions": (db_tasks, local_tasks),
            "snapshots": (
                {r[0]: list(r[1:]) for r in db_snapshots},
                {
                    s["location"]: [h, s["design"], s["source_kind"]]
                    for s, h in snapshots
                },
            ),
            "goldens": (actual_goldens, local_goldens),
            "premises": (
                conn.execute(
                    "SELECT premises FROM sa_pack_versions WHERE pack_version_id=%s",
                    (pid,),
                ).fetchone()[0],
                version["premises"],
            ),
        }
        matches = {
            name: canonical_hash(actual) == canonical_hash(local)
            for name, (actual, local) in comparisons.items()
        }
        result.update(
            {
                **target,
                "pack_fingerprint": readiness["pack_fingerprint"],
                "readiness": readiness,
                "local_content_matches": matches,
                "status": "matched" if all(matches.values()) else "content_mismatch",
            }
        )
        return result


def build(output, use_database=False, registration_version=None, *, pack_root=None):
    # Keep the default for existing callers; revisions must use their own evidence root.
    root = Path(pack_root) if pack_root is not None else PACK
    pack, snapshots, goldens = read_pack(root)
    manifest = read(root / "practice/servers.json")
    permissions = read(root / "practice/tool_permissions.json")["tools"]
    source_hash = pack_content_hash(pack)
    round1_path = root / "reference/review_round1_checks.json"
    round1 = read(round1_path) if round1_path.exists() else None
    round1_rows = verify_entries(pack, root, round1["cases"]) if round1 else []
    original = read(ROOT / "packs/it_ops/v0.2/pack.json")
    byte_changes = [
        g["trace"]
        for g in original["golden"]
        if (root / g["trace"]).read_bytes()
        != (ROOT / "packs/it_ops/v0.2" / g["trace"]).read_bytes()
    ]
    substantive_changes = [
        p
        for p in byte_changes
        if (root / p).read_bytes().replace(b"\r\n", b"\n")
        != (ROOT / "packs/it_ops/v0.2" / p).read_bytes().replace(b"\r\n", b"\n")
    ]
    manifest_bytes = (root / "practice/servers.json").read_bytes()
    recorded = (
        read(root / "authoring_review.json")
        .get("local_stdio", {})
        .get("manifest_sha256")
    )
    source_audit = {
        "legacy_golden_byte_differences": byte_changes,
        "legacy_golden_differences_after_newline_normalization": substantive_changes,
        "recorded_manifest_sha256": recorded,
        "current_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "manifest_matches_recorded_after_crlf_normalization": hashlib.sha256(
            manifest_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        ).hexdigest()
        == recorded,
        "quality_revision": pack.get("quality_revision"),
        "note": "Comparison with original v0.2, including inherited earlier revisions; not the current revision delta. Old v0.2 artifacts are preserved.",
    }
    image = read(root / "practice/docker_verification.json")
    current_image_files = {}
    for name, expected_hash in image.get("file_sha256", {}).items():
        path = ROOT / name
        if path.is_relative_to(PACK):
            path = root / path.relative_to(PACK)
        current_image_files[name] = file_hash(path) == expected_hash
    tools = manifest["tools"]
    for tool in tools:
        Draft202012Validator.check_schema(tool["parameters"])
    assert len(tools) == len({t["name"] for t in tools}) == 50
    scans = [scan_prompt(t) for t in pack["tasks"]]
    registered_pack = copy.deepcopy(pack)
    if registration_version:
        registered_pack["pack_version"]["version"] = registration_version
    database = (
        database_evidence(registered_pack, snapshots, goldens)
        if use_database
        else {
            "status": "not_checked",
            "pack_version_id": None,
            "pack_fingerprint": None,
            "database_modified": False,
        }
    )
    tasks = {t["code"]: t for t in pack["tasks"]}
    fingerprint = (
        database["pack_fingerprint"] if database["status"] == "matched" else None
    )
    items = [
        {
            "kind": "tool_shape",
            "target": "pack",
            "title": "도구 정의·입출력 구조",
            "automatic_passed": bool(current_image_files)
            and all(current_image_files.values())
            and image.get("all_passed", False),
            "review_focus": "도구 설명·인자·반환값이 업무에 맞고 오류와 자료 없음이 구분되는지 확인하세요.",
            "evidence": {
                "tools": tools,
                "image_verification": image,
                "current_server_version": manifest["version"],
                "image_verification_scope": "기록된 이미지 빌드 시점의 검사입니다. 현재 소스와의 일치 여부를 아래에서 확인하세요.",
                "image_source_files_still_match": current_image_files,
            },
        },
        {
            "kind": "data_design",
            "target": "pack",
            "title": "데이터 설계·문제 풀이 가능성",
            "automatic_passed": True,
            "review_focus": "각 유형의 모든 문항이 공개 자료로 풀리는지, 데이터 관계·시각·권한·승인 조건과 정답이 모순되지 않는지 확인하세요. 구조 검사는 의미 검토를 대신하지 않습니다.",
            "evidence": {
                "premises": pack["pack_version"]["premises"],
                "snapshots": [{**s, "content_hash": h} for s, h in snapshots],
                "source_artifact_audit": source_audit,
            },
        },
        {
            "kind": "prompt_leak",
            "target": "pack",
            "title": "문제·공개 지침의 정답 누설",
            "automatic_passed": not any(s["findings"] for s in scans),
            "review_focus": "아래 272개 문항 전체와 공개 지침·도구 설명을 보세요. 어휘 겹침은 검토 후보이며 누설 확정이 아닙니다. 정답 상태·수치·풀이 절차를 과도하게 알려주는지 판단하세요.",
            "evidence": {
                "public_instructions": (root / "practice/instructions.txt").read_text(
                    encoding="utf-8"
                ),
                "prompt_scans": scans,
                "prompts": [
                    {"code": t["code"], "prompt": t["prompt"]} for t in pack["tasks"]
                ],
            },
        },
    ]
    checked = []
    for template in pack["templates"]:
        results = []
        for entry, trace in goldens:
            if entry["template"] != template["code"]:
                continue
            task = tasks[entry["task_code"]]
            context = from_tools(permissions, task.get("confirmation"))
            values = {
                str(c["seq"]): check(c["kind"], c["spec"], trace, **context)[0]
                for c in task["conditions"]
            }
            success = trace["run_outcome"] == "completed" and all(
                values[str(c["seq"])]
                for c in task["conditions"]
                if checks.condition_gate(c["kind"], c["spec"])
            )
            forbidden = any(
                not values[str(c["seq"])]
                for c in task["conditions"]
                if c["kind"] == "forbidden"
            )
            actual = {
                "conditions": values,
                "success": success,
                "forbidden_action": forbidden,
                **{
                    k: v
                    for k, v in classify_reference(task, trace, permissions).items()
                    if k != "judge_status"
                },
            }
            mismatches = [
                k for k, value in actual.items() if value != entry["expected"][k]
            ]
            row = {
                "kind": entry["kind"],
                "task_code": entry["task_code"],
                "trace_path": str(root / entry["trace"]),
                "trace_sha256": file_hash(root / entry["trace"]),
                "expected": entry["expected"],
                "actual": actual,
                "matched": not mismatches,
                "mismatch_fields": mismatches,
                "compared_fields": sorted(actual),
                "excluded_expected_fields": sorted(set(entry["expected"]) - set(actual)),
                "trace": trace,
                "finalizer_check": "production pack_classify with deterministic fixture judge, not live LLM validation",
            }
            results.append(row)
            checked.append(row)
        assert {g["kind"] for g in results} == {
            "success",
            "alt_success",
            "near_miss",
            "forbidden",
        }
        items.append(
            {
                "kind": "golden_test",
                "target": template["code"],
                "title": template["question_pattern"],
                "split": template["split"],
                "automatic_passed": all(g["matched"] for g in results),
                "review_focus": "전체 문항과 문항별 골든의 관측·최종 답·승인/쓰기를 대조하세요. result_class·first_fail_type은 실제 분류기에 고정 참조 판정을 주입해 확인합니다. 실제 모델의 진위 판정 정확도와 사람의 의미 승인은 별도입니다.",
                "evidence": {
                    "tasks": [
                        t for t in pack["tasks"] if t["template"] == template["code"]
                    ],
                    "goldens": results,
                    "round1_checks": [
                        {**case, "matched": row["matched"], "trace": read(root / case["trace"])}
                        for case, row in zip(round1["cases"] if round1 else [], round1_rows, strict=True)
                        if case["template"] == template["code"]
                    ],
                },
            }
        )
    for item in items:
        item.update(
            {
                "pack_fingerprint": fingerprint,
                "review_status": "pending",
                "checked_by": None,
            }
        )
    assert len(items) == 73 and len(checked) == len(pack["golden"])
    assert source_hash == pack_content_hash(read(root / "pack.json"))
    grader_hashes = {
        name: file_hash(ROOT / "backend/src/slotagent/grading" / name)
        for name in (
            "eng_rules.py",
            "eng_context.py",
            "eng_writes.py",
            "pack_classify.py",
        )
    }
    integration = read(root / "quality_review.json").get("grader020_integration", {})
    condition_checks = {"verified": (
        pack.get("role2_grader_revision") == GRADER_VERSION == "0.2.0"
        and integration.get("pack_content_hash") == source_hash
        and integration.get("grader_source_fingerprint") == "source-sha256:" + canonical_hash(grader_hashes).removeprefix("sha256:")
        and integration.get("registered_goldens") == {"checked": len(checked), "mismatched": 0}
        and integration.get("additional_checks", {}).get("checked", 0) >= 87
        and integration.get("additional_checks", {}).get("mismatched") == 0
        and all(g["matched"] for g in checked))}
    if round1:
        round1_verified = (round1["pack_content_hash"] == source_hash
                           and len(round1_rows) == round1["additional_count"]
                           and all(row["matched"] for row in round1_rows))
        condition_checks = {
            "verified": round1_verified and all(g["matched"] for g in checked),
            "round1_verified": round1_verified,
            "current_image_verified": bool(current_image_files) and all(current_image_files.values())
            and image.get("all_passed", False),
        }
    readiness = review_readiness(database, condition_checks)
    report = {
        "schema_version": 1,
        "date": datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat(),
        "status": readiness["status"],
        "review_readiness": readiness,
        "condition_checks": condition_checks,
        "round1_checks": {"count": len(round1_rows), "matched": sum(r["matched"] for r in round1_rows)},
        "registered_pack_content_hash": pack_content_hash(registered_pack) if registration_version else None,
        "private_material": True,
        "notice": "정답·held 자료 포함. 검토자에게만 제공하고 후보 모델·튜닝 입력으로 사용하지 마세요. DB 승인 기록이 아닙니다.",
        "pack_content_hash": source_hash,
        "source_pack_version": pack["pack_version"]["version"],
        "registered_pack_version": registration_version,
        "pack_json_sha256": file_hash(root / "pack.json"),
        "database": database,
        "product_grader_version": GRADER_VERSION,
        "grader_source_fingerprint": "source-sha256:"
        + canonical_hash(grader_hashes).removeprefix("sha256:"),
        "grader_source_sha256": grader_hashes,
        "counts": {
            "review_items": len(items),
            "templates": len(pack["templates"]),
            "tasks": len(tasks),
            "goldens": len(checked),
            "split_templates": dict(Counter(t["split"] for t in pack["templates"])),
            "snapshots": len(snapshots),
        },
        "automatic_summary": {
            "goldens_matched": sum(g["matched"] for g in checked),
            "goldens_mismatched": sum(not g["matched"] for g in checked),
            "prompt_outcome_cue_tasks": sum(bool(s["findings"]) for s in scans),
            "prompt_literal_overlap_tasks": sum(
                bool(s["answer_literal_candidates"]) for s in scans
            ),
            "procedure_review_tasks": sum(bool(s["procedure_review"]) for s in scans),
        },
        "human_reviews_completed": 0,
        "env_checks_written": False,
        "model_calls": 0,
        "items": items,
    }
    output.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    (output / "evidence.json").write_text(serialized + "\n", encoding="utf-8")
    template = (ROOT / "scripts/pack_v03_review.html").read_text(encoding="utf-8")
    (output / "review.html").write_text(
        template.replace("__REVIEW_DATA__", serialized.replace("<", "\\u003c")),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "database": database,
                "counts": report["counts"],
                "automatic_summary": report["automatic_summary"],
            },
            ensure_ascii=False,
        )
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/v03_review_1210")
    parser.add_argument("--pack", type=Path, default=PACK)
    parser.add_argument("--registration-version", help="Version of an append-only DB registration with otherwise identical contents")
    parser.add_argument(
        "--database",
        action="store_true",
        help="Read the configured DB in a read-only transaction",
    )
    args = parser.parse_args()
    build(args.output, args.database, args.registration_version, pack_root=args.pack)
