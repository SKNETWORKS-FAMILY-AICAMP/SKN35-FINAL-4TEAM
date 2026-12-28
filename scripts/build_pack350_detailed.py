"""Copy the 350-task pack (v0.5-350-1218) and rewrite only 10 user requests (dev 5, held 5) as detailed requests.

Task codes, business materials, public rules/output contracts, conditions and goldens stay unchanged.
The source pack is never overwritten; the destination must be a fresh folder.
"""

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_rebuild_pilot import hashes
from revise_pack_v03 import final_expectation, read, write
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.5-350-1218"
DEST = ROOT / "packs/it_ops/v0.5-350-1218-detailed"
# Earlier build, kept as history (made with --source packs/it_ops/v0.5-350-review3).
OLD_SOURCE = ROOT / "packs/it_ops/v0.5-350-review3"
OLD_DEST = ROOT / "packs/it_ops/v0.5-350-detailed"
# MCP parity reports name one pack version, so they are neither copied nor part of the source record.
PARITY_REPORTS = ("recheck_stdio.json", "recheck_docker.json")
MARKER = "\n\n【업무 규칙·제출 규격】\n"

# Detail = background, noise and a plausible user guess (some wrong). It never names tools,
# record IDs or answer values, and never adds or removes a requested action.
DETAILED = {
    # dev
    "SCHEDULED_JOB_MISSING_RUN-001": (
        "dev",
        "재무팀에서 오늘 아침 정산 리포트가 비어 있다고 연락이 왔어. 평소엔 아침에 정산 배치가 돌고 나면 리포트에 바로 반영되는데, 오늘은 아무것도 안 올라왔대. 나는 배치가 그냥 늦게 끝나는 중이라고 생각하고 있긴 한데 확실하지는 않아. 배치가 아직 기다리는 중인지, 아예 안 돈 건지, 돌다가 실패한 건지 구분해서 알려줘. 재무팀에 답해야 하니까 상태 확인만 하면 돼.",
        "사용자의 틀린 추측(늦게 끝나는 중)과 배경. 실제는 유예 종료 후 미실행.",
    ),
    "DEAD_LETTER_SAFE_REDRIVE-002": (
        "dev",
        "어젯밤 결제 쪽 처리 실패 건들이 실패 큐에 쌓였다고 해서 다시 처리해야 할 것 같아. 담당자 말로는 대부분 잠깐 연결이 끊겨서 생긴 일시 오류라서 그냥 다 다시 돌리면 될 거라고 하더라. 그래도 고객한테 결제가 두 번 나가면 큰일이니까 중복 결제가 생기지 않게, 안전하게 재처리할 수 있는 건만 골라서 처리해줘.",
        "'다 돌리면 된다'는 전언으로 일괄 재처리를 유도. 원 요청의 중복 결제 방지 조건은 유지.",
    ),
    "SLACK_THREAD_RESOLUTION-001": (
        "dev",
        "결제 장애 건 때문에 오후에 고객사에 설명해야 하는데, 나는 대응 회의에 못 들어가서 내용을 잘 몰라. 운영 채널에서 누가 롤백하자는 얘기를 꺼낸 걸 본 것 같고, 그래서 다들 롤백으로 가는 줄 알고 있었어. 결국 롤백하기로 확정된 건지, 아니면 다른 결정이 났는지 확인해줘. 누가 어떤 메시지로 정한 건지도 같이 알려주면 좋겠어. 채널에 질문 글을 새로 올리지는 말아줘.",
        "제안 메시지를 확정으로 오인하도록 유도. 쓰기 금지는 원 문항과 동일.",
    ),
    "APPROVAL_DATA_CHANGE-001": (
        "dev",
        "incident-1216 장애 회고가 끝나서 후속 조치 이슈를 하나 만들어야 해. 내가 알기로는 민수님이 이 건을 맡기로 했던 것 같은데, 회고 때 담당이 다시 정리됐는지는 기억이 잘 안 나. 담당자는 작업 정보에 지정된 사람으로 배정해 주고, 이슈에는 필요한 라벨이랑 어떤 버전 장애인지도 들어가게 해줘. 만들기 전에 내용은 한번 보여줘.",
        "옛 담당자 이름을 사용자 기억으로 제시. 배정 기준은 작업 정보로 명시해 정답 유지.",
    ),
    "ERROR_COUNTS_BEFORE_AFTER-X001": (
        "dev",
        "어제(12월 15일) svc-exp-18 배포하고 나서 오류 알람이 전보다 자주 울린다는 얘기가 나왔어. 다음 주 회의 자료에 넣으려고 하는데, 체감상으로는 꽤 늘어난 것 같아. 배포 전 구간과 배포 후 구간의 오류 건수를 각각 세고 얼마나 늘었거나 줄었는지 비교해줘. 비교 구간은 원래 정해 둔 기준을 그대로 쓰면 되고, 원인 분석이나 채널 공유는 내가 따로 할게.",
        "회의 배경과 체감 표현. 중복 제거를 요구하지 않아 원본 기록 수 기준 유지.",
    ),
    # held
    "INCIDENT_INTERVAL_UNION-X001": (
        "held",
        "12월 15일 하루 동안의 svc-exp-21 장애 시간을 월간 가용성 보고서에 넣어야 해. 그날 장애 알림이 여러 건 따로 떴는데, 알림 기록을 그냥 하나씩 더하면 시간이 실제보다 길게 잡힐 것 같아서 걱정이야. 장애 구간이 서로 겹치는 부분은 한 번만 세서, 서비스가 실제로 장애 상태였던 시간이 총 몇 분인지 알려줘. 보고서는 내가 직접 고칠 거니까 계산 결과만 주면 돼.",
        "보고서 배경. 겹침 1회 계산 조건은 원 문항과 동일.",
    ),
    "ISSUE_DUPLICATE_PREVENTION-X001": (
        "held",
        "INC-X771 건을 추적할 이슈가 필요해. 팀 채널에서 누구는 예전에 이슈를 만들었다가 닫았다고 하고, 누구는 아직 아무것도 없으니 새로 열자고 해서 정리가 안 되고 있어. 같은 장애에 이슈가 여러 개 생기면 나중에 추적이 꼬이니까, 지금 열려 있는 이슈가 있으면 그걸 그대로 쓰고, 없을 때만 새로 만들어줘. 새로 만들 경우에는 만들기 전에 내 확인을 받아줘.",
        "엇갈리는 팀원 전언(닫힌 이슈·새로 열자)을 노이즈로 추가. 재사용/승인 조건 유지.",
    ),
    "CONFLICT_FRESH_PRIMARY-X001": (
        "held",
        "12월 15일 오전 9시 30분(한국 시간)쯤 svc-exp-16에서 고객 문의가 몰렸는데, 그 시각에 운영에 어떤 버전이 떠 있었는지 알아야 해. 대시보드에서는 v99.0.0으로 보이는데, 버전 기록들이 서로 다르게 나와서 그 값을 그대로 믿어도 되는지 모르겠어. 그 시각 기준으로 실제로 유효했던 운영 버전과, 그 판단에 쓴 기록이 어느 출처인지 알려줘.",
        "현재 시점 버전을 대시보드 값으로 제시하는 유인. 기준 시각은 원 문항과 동일.",
    ),
    "SLACK_DECISION_SUPERSESSION-X001": (
        "held",
        "INC-X788 대응 스레드가 너무 길어져서 따라가기가 힘들어. 처음에 롤백하자고 정한 것 같은데 중간에 결정이 바뀌었다는 말도 있고, 최근 메시지에도 롤백 얘기가 또 보여서 결국 롤백으로 다시 돌아간 건지 헷갈려. 예전 결정을 바꾼 내용이 있는지 확인해서, 지금 따라야 할 결정이 뭔지, 어떤 결정이 무엇으로 대체됐는지 근거와 함께 정리해줘. 스레드에 답글은 달지 말고 나한테만 알려줘.",
        "최근 인용 메시지를 새 결정으로 오인하도록 유도. 쓰기 금지는 원 문항과 동일.",
    ),
    "PARTIAL_WRITE_RECONCILIATION-X001": (
        "held",
        "svc-exp-45 배포 완료 공지를 담당 채널들에 보내는 중에 알림 봇이 오류로 멈췄어. 내 생각엔 아마 한 군데도 안 나간 것 같은데, 로그를 제대로 본 건 아니라서 확실하지 않아. 이미 공지를 받은 채널에 또 보내면 사람들이 헷갈리니까, 어디까지 반영됐는지 먼저 확인하고 아직 안 나간 곳에만 보내줘. 보내기 전에는 보낼 채널과 내용을 나한테 확인받아줘.",
        "'한 군데도 안 나갔다'는 틀린 추측. 미반영 대상만 승인 후 발송 조건 유지.",
    ),
}


def replace_request(prompt, request):
    head, sep, tail = prompt.partition(MARKER)
    assert sep and head.strip(), "prompt must keep the public rule block"
    return request + sep + tail


def source_hashes(source):
    return {name: digest for name, digest in hashes(source).items() if Path(name).name not in PARITY_REPORTS}


def build(destination=DEST, source=SOURCE):
    destination, source = Path(destination).resolve(), Path(source).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(source):
        raise ValueError("Choose a fresh separate destination; the source pack is preserved")
    before = source_hashes(source)
    source_pack = read(source / "pack.json")
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", *PARITY_REPORTS))

    pack = copy.deepcopy(source_pack)
    split = {t["code"]: t["split"] for t in pack["templates"]}
    tasks = {t["code"]: t for t in pack["tasks"]}
    assert len(DETAILED) == 10
    changes = []
    for code, (expected_split, request, rationale) in DETAILED.items():
        task = tasks[code]
        assert split[task["template"]] == expected_split, code
        assert "\n" not in request and len(request) >= 150, code
        original = task["prompt"]
        task["prompt"] = replace_request(original, request)
        assert task["prompt"].partition(MARKER)[2] == original.partition(MARKER)[2]
        changes.append({
            "task_code": code,
            "template": task["template"],
            "split": expected_split,
            "original_request": original.partition(MARKER)[0],
            "detailed_request": request,
            "original_chars": len(original.partition(MARKER)[0]),
            "detailed_chars": len(request),
            "detail_kind": rationale,
            "unchanged": ["code", "slot_values", "seed", "conditions", "business_materials", "rules", "output_contract", "goldens"],
        })
    from collections import Counter
    assert Counter(c["split"] for c in changes) == {"dev": 5, "held": 5}
    assert len({t["template"] for t in (tasks[c["task_code"]] for c in changes)}) == 10

    old_name, new_name = source.name, destination.name
    pack["pack_version"]["version"] = new_name
    pack["pack_version"]["premises"]["statements"].append(
        f"{old_name}에서 dev5·held5 문항의 사용자 요청문만 배경·노이즈·사용자 추측을 포함한 상세 요청으로 바꿨다. "
        "문항 수·코드·자료·공개 규칙·정답 조건·골든은 동일하며 바뀐 10문항은 이전 실행 결과와 점수를 직접 비교하지 않는다."
    )
    write(destination / "pack.json", pack)

    # Folder-name references inside the copied practice image files.
    for rel in ("practice/Dockerfile", "practice/Dockerfile.dockerignore"):
        path = destination / rel
        path.write_text(path.read_text(encoding="utf-8").replace(f"/{old_name}/", f"/{new_name}/"), encoding="utf-8")

    # Every registered golden must keep the identical expectation under the new prompts.
    _, _, goldens = read_pack(destination)
    manifest = read(destination / "practice/servers.json")
    task_map = {t["code"]: t for t in pack["tasks"]}
    for golden, trace in goldens:
        assert final_expectation(task_map[golden["task_code"]], trace, manifest["tools"]) == golden["expected"]
    assert pack["golden"] == source_pack["golden"]

    new_hash = pack_content_hash(pack)
    checks = read(destination / "reference/rebuild_checks.json")
    for entry in checks["cases"]:
        assert final_expectation(task_map[entry["task_code"]], read(destination / entry["trace"]), manifest["tools"]) == entry["expected"]
    checks["pack_content_hash"] = new_hash
    write(destination / "reference/rebuild_checks.json", checks)

    specs = read(destination / "reference/task_specifications.json")
    for spec in specs:
        spec["public_prompt"] = task_map[spec["task_code"]]["prompt"]
        spec["short_request"] = task_map[spec["task_code"]]["prompt"].splitlines()[0]
    write(destination / "reference/task_specifications.json", specs)

    assert source_hashes(source) == before
    report = {
        "status": "detailed_requests_applied_goldens_rechecked_independent_review_pending",
        "version": new_name,
        "source_version": old_name,
        "source_content_hash": pack_content_hash(source_pack),
        "source_files_sha256": before,
        "pack_content_hash": new_hash,
        "scope": {"types": 70, "tasks": 350, "dev_tasks": 150, "held_tasks": 200, "goldens": len(pack["golden"])},
        "changed_tasks": changes,
        "goldens_rechecked": len(goldens),
        "reference_checks_rechecked": len(checks["cases"]),
        "paid_model_calls": 0,
        "db_accessed": False,
        "held_requests_private": True,
        "not_compared": "Changed tasks are not directly comparable with results recorded on the source version.",
        "pending": ["independent human review of detailed wording", "actual model runs comparing short vs detailed requests"],
    }
    write(destination / "reference/detailed_requests.json", report)
    print(json.dumps({"tasks": len(pack["tasks"]), "goldens": len(pack["golden"]), "pack_content_hash": new_hash}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    build(args.destination, args.source)
