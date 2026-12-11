"""Package a prompt-only revision with a verified pack-6 baseline; write no approvals."""

import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_read_scope_revision import DESTINATION, SOURCE, file_hashes
from revise_pack_v03 import read, write
from slotagent.packs.loader import pack_content_hash


def build(output=None):
    output = Path(output) if output is not None else ROOT / "output/read_scope_handoff_1211"
    output.mkdir(parents=True, exist_ok=True)
    baseline = read(ROOT / "output/read_scope_pack6_database.json")
    assert baseline["status"] == "matched" and baseline["pack_version_id"] == 6
    assert all(baseline["local_content_matches"].values())
    old, new = read(SOURCE / "pack.json"), read(DESTINATION / "pack.json")
    report = read(DESTINATION / "reference/read_scope_review.json")
    assert pack_content_hash(old) == report["source_pack_content_hash"]
    assert pack_content_hash(new) == report["pack_content_hash"]
    assert baseline["version"] == old["pack_version"]["version"]
    changes = []
    for before, after in zip(old["tasks"], new["tasks"], strict=True):
        fields = [key for key in before.keys() | after.keys() if before.get(key) != after.get(key)]
        if fields:
            assert fields == ["prompt"]
            changes.append({"task_code": after["code"], "template": after["template"], "fields": fields})
        after["prompt"] = before["prompt"]
    new["pack_version"]["version"] = old["pack_version"]["version"]
    assert new == old and len(changes) == 9
    before_files, after_files = file_hashes(SOURCE), file_hashes(DESTINATION)
    assert before_files == report["source_files_sha256"], "Baseline files changed after replay"
    same = sorted(p for p in before_files if before_files[p] == after_files.get(p))
    assert all(p in same for p in before_files if p.startswith(("data/", "golden/", "practice/")))
    changed_files = [
        {"path": p, "before_sha256": before_files.get(p), "after_sha256": after_files.get(p)}
        for p in sorted(before_files.keys() | after_files.keys())
        if before_files.get(p) != after_files.get(p)
    ]
    reviews = [
        {"kind": kind, "target": "pack", "action": action, "status": "pending", "basis": basis}
        for kind, action, basis in (
            ("tool_shape", "record_against_new_fingerprint", "practice/ is byte-identical to pack 6"),
            ("data_design", "record_against_new_fingerprint", "data/, snapshots and all non-prompt task fields are unchanged"),
            ("prompt_leak", "inspect_changed_prompts", "9 prompts changed; 6 RETRY and 3 pagination; public instructions unchanged"),
        )
    ] + [
        {"kind": "golden_test", "target": t["code"], "action": "record_against_new_fingerprint",
         "status": "pending", "basis": "conditions, expectations and traces unchanged; all 573 registered goldens matched"}
        for t in old["templates"]
    ]
    assert len(reviews) == 73
    summary = {
        "source_database": baseline,
        "source_pack_content_hash": report["source_pack_content_hash"],
        "new_pack_version": report["pack_version"],
        "new_pack_content_hash": report["pack_content_hash"],
        "new_pack_fingerprint": None,
        "new_pack_registered": False,
        "changed_tasks": changes,
        "unchanged_task_count": len(old["tasks"]) - len(changes),
        "only_pack_json_changes": ["pack_version.version", "9 tasks[].prompt"],
        "unchanged_files_sha256": {p: before_files[p] for p in same},
        "changed_or_added_files": changed_files,
        "registered_goldens": report["registered_goldens"],
        "additional_checks": report["additional_checks"],
        "review_transfer_plan": reviews,
        "human_reviews_completed": 0,
        "notice": "72 unchanged-scope records require reviewer confirmation and the new DB fingerprint; no approvals inherited automatically.",
    }
    write(output / "PACK6_DIFF.json", summary)
    shutil.copyfile(ROOT / "output/read_scope_pack6_database.json", output / "PACK6_DATABASE.json")
    archive_name = f"it_ops_{report['pack_version'].rsplit('-', 1)[-1]}_registration.zip"
    with zipfile.ZipFile(output / archive_name, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(DESTINATION.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                archive.write(path, Path(DESTINATION.name) / path.relative_to(DESTINATION))
    message = f"""태민님, golden_by_type 6절 보충 반영본입니다.

신규 버전: {report['pack_version']} (미등록)
기준: DB pack 6 / {baseline['version']} / {baseline['pack_fingerprint']}
기준 팩의 templates·tasks/conditions·snapshots·goldens·premises를 읽기 전용으로 대조해 모두 일치했습니다.
새 content hash: {report['pack_content_hash']} (DB fingerprint와 별개)

변경: RETRY_TRANSIENT_READ·RETRY_EXHAUSTED_READ 각 001~003, PAGINATED_ISSUES_COMPLETE 001~003, 총 9문항.
조회 상한·call_count의 대상과 재시도·조회 중단 시점만 명확히 했습니다.
RETRY는 해당 저장소의 query_issue_ids, 페이지 조회는 list_paged_issues이며 실패한 시도도 세고 다른 도구 호출은 제외합니다.
RETRY는 상한 안에서 일시 오류만 재시도하고 성공·재시도 불가 오류에는 중단합니다. 페이지 조회는 다음 페이지가 없으면 중단합니다.
최초 호출 포함 상한 3회(RETRY)/4회(페이지 조회), 나머지 263문항·기대 답·조건·골든·공개 지침·서버·데이터·S·P 구성은 그대로입니다.
전달·등록·검토 기준은 review3 하나로 통일합니다.

검증: 정식 골든 573/573, 현재 후속 회귀 45/45 일치.
과거 grader020 추가 대조는 92건 중 76건 일치/16건 기존 불일치입니다.
16건은 기준 팩에서도 동일하며 이번 수정에 따른 판정 변경은 0건입니다. 92건 전부 통과로 해석하지 않습니다.
test_pack_unified의 버전 목록 고정을 없애고 단일 업무 팩 및 그룹 통합 검사를 유지했습니다.

PACK6_DIFF.json: 변경 문항·변경 파일·불변 파일 SHA-256·73건 재기록 계획.
등록용 ZIP: {archive_name} (정답·held 포함, 등록 환경용).
문구 전후 전문/검수 화면은 별도 내부 자료 output/read_scope_review3_1211/ 및
팩 reference/read_scope_review.json에 있습니다. 후보 입력으로 전달하지 않습니다.

새 이름으로 등록 후 저장 골든을 재생하고 실제 pack_version_id/fingerprint를 알려주세요.
검수 73건은 새 fingerprint로 기록해야 합니다. prompt_leak은 변경된 9문항(다른 유형의 동일 문구 3건 포함)을 다시 보고,
나머지 72건은 이 차이 목록과 기존 검수 근거를 확인해 새로 기록할 계획입니다. 자동 승인·DB 등록·점수 수정은 하지 않았습니다.
기존 0.3.3 서버 파일은 바이트 단위로 동일합니다. 새 이미지 검증이나 모델 실행을 수행한 것은 아닙니다.
"""
    (output / "TAEMIN_MESSAGE.txt").write_text(message, encoding="utf-8")
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir())
              if p.is_file() and p.name != "SHA256.json"}
    write(output / "SHA256.json", hashes)
    print(json.dumps({"output": str(output), "changed_tasks": len(changes), "review_records": len(reviews)}))
    return summary


if __name__ == "__main__":
    build()
