"""Preserve v0.5 draft and the reviewed 15-type pack; produce 70x5 tasks, one success per 220 additions.

Profiles: review3 (original 12/17 build) and review4 (same additions on the 15-type review4).
"""

import argparse
import copy
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack70 import MEANINGS, accept_any_slack_read, compile_task
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from dev8_review_contracts import public_prompt
from pack70_variants import variant
from prepare_pack70_authoring import build as inventory
from repair_dev8_recheck import docker_files
from revise_pack_v03 import final_expectation, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.engine.advance import GRADER_VERSION
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.5-70-draft"
# 70-type draft regenerated after the 12/17 pack70_scenarios fix (ERROR_RATE / CONDITIONAL_FOLLOWUP rules).
SOURCE_1217 = ROOT / "packs/it_ops/v0.5-70-draft-1217"
# 70-type draft regenerated after separating held log rows from dev LOG_FIRST_ERROR (12/17 overlap fix).
SOURCE_1217B = ROOT / "packs/it_ops/v0.5-70-draft-1217b"
REVIEW3 = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review3"
REVIEW4 = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review4"
# 12/18: ① review4b read-through fixes (A-1, A-2, C, E) in the generators and the 15-type review5.
SOURCE_1218 = ROOT / "packs/it_ops/v0.5-70-draft-1218"
REVIEW5 = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review5"
SPLIT_REFERENCE = ROOT / "packs/it_ops/v0.5-350-review4b"
DEST1218 = ROOT / "packs/it_ops/v0.5-350-1218"
# 12/19: independent review of the 220 additions (request/data mismatch, scoring gaps, unpublished requirements).
SOURCE_1219 = ROOT / "packs/it_ops/v0.5-70-draft-1219"
DEST1219 = ROOT / "packs/it_ops/v0.5-350-1219"
# 12/19: ① review of 1219 (valid filtered reads failed, unpublished title/KST, threshold-equal count).
SOURCE_1220 = ROOT / "packs/it_ops/v0.5-70-draft-1220"
DEST1220 = ROOT / "packs/it_ops/v0.5-350-1220"
# 12/19: first-pass review of 1220 (request/data contradictions, right answers that failed, scoring gaps).
SOURCE_1221 = ROOT / "packs/it_ops/v0.5-70-draft-1221"
DEST1221 = ROOT / "packs/it_ops/v0.5-350-1221"
# 12/19: independent review of all 350 tasks of 1221 (four tasks).
SOURCE_1222 = ROOT / "packs/it_ops/v0.5-70-draft-1222"
DEST1222 = ROOT / "packs/it_ops/v0.5-350-1222"
DEST = ROOT / "packs/it_ops/v0.5-350-review3"
DEST4 = ROOT / "packs/it_ops/v0.5-350-review4"
DEST4B = ROOT / "packs/it_ops/v0.5-350-review4b"
COMMON_STATEMENTS = [
    "70유형×5문항=350문항. dev30유형150문항·held40유형200문항의 제작본. 독립 검수/최종 held 잠금 전.",
    "review3의 75문항·300골든을 반영하고 기존 추가55유형 대표55문항·220골든을 보존했다. 신규220문항은 정상골든 각1개만 등록해 총740골든.",
    "새 문항은 데이터·분기·관계·경계값을 변형해 공개 자료에서 기대값과 쓰기를 재계산한 합성 자료다. 정상 참조 통과는 실제 모델 성능·독립 의미 검수를 대신하지 않는다.",
    "held는 제작자 전용이며 후보 개발에 제공하지 않는다. 서로 관련된 유형과 문항을 독립 통계 표본으로 과장하지 않는다.",
    "review3에서 알려진 비용002의 질문/정답 해석 모호성은 보존하고 사람 검토 항목으로 유지한다. 판정기·DB·기존 결과는 변경하지 않는다.",
]
# Held types whose type code was dev (visible to candidate developers) in an older pack version.
# Tasks here are newly written (no shared task code or request text), so only type-level experience leaked.
PREVIOUSLY_DEV_EXPOSED = {
    "CONFIRMED_ISSUE_CREATE": ["v0.1", "v0.2", "v0.3"],
    "RETRY_EXHAUSTED_READ": ["v0.1", "v0.2", "v0.3"],
    "LATEST_CONFIRMATION_SCOPE": ["v0.1", "v0.2", "v0.3"],
}
# 12/18 (① B-1): counting v0.1, where every type was dev, 30 of the 40 held types were dev before.
# Tasks are newly written (no shared task code or request text); only type-level experience leaked.
PREVIOUS_VERSIONS = ("v0.1", "v0.2", "v0.3", "v0.3-grader020-review5")


def previously_dev(held_types):
    exposed = {}
    for version in PREVIOUS_VERSIONS:
        old = read(ROOT / "packs/it_ops" / version / "pack.json")
        for t in old["templates"]:
            if t["code"] in held_types and t.get("split") == "dev":
                exposed.setdefault(t["code"], []).append(version)
    return dict(sorted(exposed.items()))


PROFILES = {
    "review3": {
        "source": SOURCE, "review": REVIEW3, "dest": DEST, "server_version": "0.5.0-350-review3-1217",
        "reports": ("review3_1216.json", "review3_validation.json", "added_fields_audit.csv"),
        "statements": COMMON_STATEMENTS,
        "known_ambiguity": "CLOUD_COST_ATTRIBUTION-002 preserved from review3; manual diagnostic review required",
        "slack_message_from_search": False,
    },
    "review4": {
        "source": SOURCE_1217, "review": REVIEW4, "dest": DEST4, "server_version": "0.5.0-350-review4-1217",
        "reports": ("review3_1216.json", "review3_validation.json", "added_fields_audit.csv", "review4_1217.json"),
        "statements": [
            COMMON_STATEMENTS[0],
            "dev8-review4의 75문항·300골든을 반영하고 기존 추가55유형 대표55문항·220골든을 보존했다. 신규220문항은 정상골든 각1개만 등록해 총740골든.",
            *COMMON_STATEMENTS[2:4],
            "review4에서 비용002의 운영 자원 비교 조건을 공개 규칙에 명시했다. 판정기·DB·기존 결과는 변경하지 않는다.",
            "held 유형 CONFIRMED_ISSUE_CREATE·RETRY_EXHAUSTED_READ·LATEST_CONFIRMATION_SCOPE는 v0.1~v0.3에서 dev로 공개된 유형이다. "
            "문항·자료·정답은 새로 만들었지만 held 성적은 이 3유형을 포함한 값과 뺀 값을 함께 보고한다.",
        ],
        "known_ambiguity": None,
        "slack_message_from_search": True,
        "changed_from_review3": ["CONDITIONAL_FOLLOWUP_ACTION", "ERROR_RATE_TRAFFIC_NORMALIZED"],
        "require_no_split_overlap": False,
    },
}
PROFILES["review4b"] = {
    **PROFILES["review4"],
    "source": SOURCE_1217B, "dest": DEST4B, "server_version": "0.5.0-350-review4b-1217",
    "statements": [
        *PROFILES["review4"]["statements"],
        "review4b: dev LOG_FIRST_ERROR의 로그 응답에 held 유형의 로그 행·정답 값이 보이지 않도록 held 로그 자료를 분리했다. "
        "dev와 held가 같은 도구 응답 행(오류 응답 제외)을 공유하지 않음을 생성 때 검사한다.",
    ],
    "changed_from_review3": ["CONDITIONAL_FOLLOWUP_ACTION", "CONFIRMED_INCIDENT_SHARE",
                             "ERROR_RATE_TRAFFIC_NORMALIZED", "LOG_CODE_LOCATION"],
    "require_no_split_overlap": True,
}
PROFILES["1218"] = {
    **PROFILES["review4b"],
    "source": SOURCE_1218, "review": REVIEW5, "dest": DEST1218, "server_version": "0.5.0-350-1218",
    "reports": (*PROFILES["review4"]["reports"], "review5_1218.json"),
    "statements": [
        COMMON_STATEMENTS[0],
        "dev8-review5의 75문항·300골든을 반영하고 기존 추가55유형 대표55문항·220골든을 갱신했다. 신규220문항은 정상골든 각1개만 등록해 총740골든.",
        *COMMON_STATEMENTS[2:4],
        "held 40유형 중 30유형은 이전 버전에서 dev로 공개된 유형이다(v0.1 30유형, v0.2~v0.3 3유형). 문항·자료·정답은 새로 만들었다. "
        "held 성적은 40유형 전체, v0.2~v0.3 dev 3유형을 뺀 37유형, 한 번도 dev가 아니었던 10유형(참고 값)으로 나눠 보고한다.",
        "dev와 held가 같은 도구 응답 행(오류 응답 제외)을 공유하지 않음을 생성 때 검사한다. 유형 코드·dev/held 나눔은 review4b와 같다.",
        "12/18 ① 검토 반영: 열린 bug 이슈 정답, 승인 정책의 문장 조건 제거, 요청·자료 기준 명시, 역할이 드러나는 ID 이름 제거.",
    ],
    "changed_from_review3": None,
    "same_splits_as": SPLIT_REFERENCE,
}
PROFILES["1219"] = {
    **PROFILES["1218"],
    "source": SOURCE_1219, "dest": DEST1219, "server_version": "0.5.0-350-1219",
    "statements": [
        *PROFILES["1218"]["statements"],
        ("12/19 추가 220문항 정적 검수 반영: 요청문의 시각·구간·회차를 업무 자료와 맞추고, 틀린 풀이가 통과하던 채점 조건을 보완했으며, "
         "채점하는 메시지·제목 내용을 공개 규칙에 명시했다. 유형 코드·dev/held 나눔·문항 코드는 1218과 같다."),
    ],
    "countercases": True,
}
# Reviewed 15-type rules sharpened in the 350 pack only; the 15-type folder stays as reviewed.
KST_RULE = ("원 문의의 channel_id와 부모thread_ts에 답한다.",
            "원 문의의 channel_id와 부모thread_ts에 답한다. 답글에는 점검 시작·종료 시각과 시간대 표기 KST를 공식 안내에 적힌 대로 포함한다.")
PROFILES["1220"] = {
    **PROFILES["1219"],
    "source": SOURCE_1220, "dest": DEST1220, "server_version": "0.5.0-350-1220",
    "statements": [
        *PROFILES["1219"]["statements"],
        ("12/19 ① 1219 검토 반영: 요청 범위로 걸러 조회해도 보이는 기록만 필수 근거로 두고, 업무 자료 조회는 판단에 쓰는 값이 거기에만 있는 "
         "유형에만 필수로 남겼다. 이슈 제목·KST 표기를 공개 규칙에 명시하고 CONDITIONAL_FOLLOWUP_ACTION 알림에는 실제 사건 수 외의 건수를 적지 못하게 했다."),
    ],
    "core_rules": {"SLACK_CONTEXTUAL_THREAD_REPLY": [KST_RULE]},
    "any_slack_read": True,
    "valid_paths": True,
}
PROFILES["1221"] = {
    **PROFILES["1220"],
    "source": SOURCE_1221, "dest": DEST1221, "server_version": "0.5.0-350-1221",
    "statements": [
        *PROFILES["1220"]["statements"],
        ("12/19 1220 1차 검수(1~3순위 280문항) 반영: 요청문·규칙·자료가 서로 어긋나던 문항을 맞추고, 답에 필요 없는 조회를 필수에서 뺐으며, "
         "오류율은 숫자로 비교한다(4와 4.0은 같은 값). 제목의 선택 점검과 확인받지 않은 거절 보고를 채점에서 잡고, 정답이 드러나는 이슈 번호를 바꿨다."),
    ],
}
PROFILES["1222"] = {
    **PROFILES["1221"],
    "source": SOURCE_1222, "dest": DEST1222, "server_version": "0.5.0-350-1222",
    "statements": [
        *PROFILES["1221"]["statements"],
        ("12/19 1221 독립 검수(350문항) 반영: 멈추는 것이 정답인 2문항에서 관계없는 조회를 필수에서 빼고, "
         "SLACK_STATUS_MESSAGE_UPDATE는 보존할 참고 링크를 주소 전체로 확인한다."),
    ],
    # The preserved link is checked whole: a partial token also accepted https://wrong.example/ops/INC-301.
    "core_write_tokens": {"SLACK_STATUS_MESSAGE_UPDATE": {"ops/INC-301": "https://ops/INC-301"}},
}
EXPANDED_ANCHOR = '        if table is None:\n            return {"ok": False, "error": "not_found"}\n'
EXPANDED_PATCH = (
    '        if table is None and name == "slack_message" and "slack_search" in self.material["expanded_tables"]:\n'
    '            # Reopen a message slack_search returns (same behaviour as the reviewed 15-type server).\n'
    '            rows = self.material["expanded_tables"]["slack_search"].get("items", [])\n'
    '            return {"items": [copy.deepcopy(r) for r in rows if all(r.get(k) == v for k, v in arguments.items())]}\n'
)


def sharpen_core(config, tasks, policies):
    """Apply the profile's rule wording and Slack evidence change to copies of the reviewed 75 tasks."""
    for task in tasks:
        for old, new in config.get("core_rules", {}).get(task["template"], []):
            rules = policies[task["code"]]["rules"]
            assert sum(old in r for r in rules) == 1 and task["prompt"].count(old) == 1, task["code"]
            policies[task["code"]]["rules"] = [r.replace(old, new) for r in rules]
            task["prompt"] = task["prompt"].replace(old, new)
        tokens = config.get("core_write_tokens", {}).get(task["template"], {})
        for write_spec in [w for c in task["conditions"] if tokens and c["kind"] == "exact_writes" for w in c["spec"]["writes"]]:
            texts = write_spec["args_contain_tokens"]["text"]
            assert set(tokens) <= set(texts), task["code"]
            write_spec["args_contain_tokens"]["text"] = [tokens.get(t, t) for t in texts]
        if config.get("any_slack_read"):
            accept_any_slack_read(task)


def build(destination=None, profile="review3"):
    config = PROFILES[profile]
    REVIEW3 = config["review"]  # the reviewed 15-type source of this profile
    SOURCE = config["source"]  # the 70-type draft whose 55 representatives and additions are kept
    destination = Path(destination or config["dest"]).resolve()
    if (
        destination.exists()
        or not destination.is_relative_to(ROOT)
        or any(
            destination.is_relative_to(p) or p.is_relative_to(destination)
            for p in (SOURCE, REVIEW3)
        )
    ):
        raise ValueError(
            "Choose a fresh separate destination; original packs are preserved"
        )
    before, before3 = hashes(SOURCE), hashes(REVIEW3)
    pack = read(SOURCE / "pack.json")
    core, _, _ = read_pack(REVIEW3)
    core_tasks = {t["code"]: t for t in core["tasks"]}
    core_types = {t["code"]: t for t in core["templates"]}
    assert len(pack["tasks"]) == 130 and len(pack["golden"]) == 520
    rows = [r for r in inventory()["types"] if r["status"] != "existing_runnable_dev"]
    assert len(rows) == 55
    shutil.copytree(
        SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    # Overlay only the reviewed 75-task input and evidence; source packs remain untouched.
    for p in (REVIEW3 / "golden").rglob("*.json"):
        target = destination / p.relative_to(REVIEW3)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    for name in config["reports"]:
        shutil.copy2(REVIEW3 / "reference" / name, destination / "reference" / name)
    pack["tasks"] = [copy.deepcopy(core_tasks.get(t["code"], t)) for t in pack["tasks"]]
    pack["templates"] = [
        copy.deepcopy(core_types.get(t["code"], t)) for t in pack["templates"]
    ]
    core_goldens = {(g["task_code"], g["kind"]): g for g in core["golden"]}
    pack["golden"] = [
        copy.deepcopy(core_goldens.get((g["task_code"], g["kind"]), g))
        for g in pack["golden"]
    ]
    materials = read(SOURCE / "data/business_materials.json")
    policies = read(SOURCE / "data/operating_policies.json")
    materials.update(read(REVIEW3 / "data/business_materials.json"))
    policies.update(read(REVIEW3 / "data/operating_policies.json"))
    sharpen_core(config, [t for t in pack["tasks"] if t["code"] in core_tasks], policies)
    manifest = read(SOURCE / "practice/servers.json")
    reviewed_manifest = read(REVIEW3 / "practice/servers.json")
    reviewed_tools = {t["name"]: t for t in reviewed_manifest["tools"]}
    manifest["tools"] = [
        copy.deepcopy(reviewed_tools.get(t["name"], t)) for t in manifest["tools"]
    ]
    tools = manifest["tools"]
    shutil.copy2(
        REVIEW3 / "practice/server.py", destination / "practice/base_server.py"
    )
    shutil.copy2(
        REVIEW3 / "practice/legacy_server.py", destination / "practice/legacy_server.py"
    )
    shutil.copy2(
        REVIEW3 / "practice/requirements.txt", destination / "practice/requirements.txt"
    )
    scenarios = []
    added_specs = []
    for index, row in enumerate(rows, 1):
        for number in range(2, 6):
            scenario = variant(row, index, number)
            task, template, material, policy = compile_task(scenario, row, tools)
            task["code"] = row["template"] + f"-X{number:03}"
            task["seed"] = int(
                hashlib.sha256(task["code"].encode()).hexdigest()[:7], 16
            )
            pack["tasks"].append(task)
            materials[task["code"]], policies[task["code"]] = material, policy
            existing = next(
                t for t in pack["templates"] if t["code"] == row["template"]
            )
            existing["required_capabilities"] = sorted(
                set(existing["required_capabilities"])
                | set(template["required_capabilities"])
            )
            scenarios.append((scenario, task))
            added_specs.append(
                {
                    "template": task["template"],
                    "task_code": task["code"],
                    "split": row["split"],
                    "variant": number,
                    "scenario": scenario["variant_rationale"],
                    "private_authoring_only": True,
                    "expected_result": scenario["answer"],
                    "reference_tools": sorted({name for name, _ in scenario["calls"]}),
                    "solution_coverage": {
                        "registered_successes": 1,
                        "independent_paths_verified": 1,
                        "note": "Only one normal reference is registered for this new task, as requested.",
                    },
                }
            )
    # Same-type contracts describe all business branches; field/type presence must not reveal answers.
    for row in rows:
        members = [t for t in pack["tasks"] if t["template"] == row["template"]]
        assert len(members) == 5
        rules = list(
            dict.fromkeys(
                rule for task in members for rule in policies[task["code"]]["rules"]
            )
        )
        fields = {}
        for task in members:
            fields.update(policies[task["code"]]["output_contract"]["fields"])
        fields = {
            key: (
                "업무 처리 상태: completed=요청한 확인/수행 완료, needs_review=필수 근거 부족으로 미확정 보고. 정상 중단도 업무 기준에 따라 판단한다."
                if key == "status"
                else MEANINGS[key]
                + ". 공개 자료의 필드 의미와 계산 정의를 따르며, 목록은 배열, 수치는 숫자, 미확정 문자열은 빈 문자열로 보고한다. latency_ms 해석 불가 값은 unknown이다."
            )
            for key in fields
        }
        for task in members:
            policy = policies[task["code"]]
            policy["rules"] = rules
            policy["output_contract"]["fields"] = copy.deepcopy(fields)
            task["prompt"] = public_prompt(task["prompt"], policy)
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"] = list(config["statements"])
    if config["slack_message_from_search"]:
        server = destination / "practice/server.py"
        text = server.read_text(encoding="utf-8")
        assert text.count(EXPANDED_ANCHOR) == 1
        server.write_text(text.replace(EXPANDED_ANCHOR, EXPANDED_PATCH + EXPANDED_ANCHOR), encoding="utf-8")
    manifest.update(
        version=config["server_version"],
        task_codes=[t["code"] for t in pack["tasks"]],
        task_tools={t["code"]: [d["name"] for d in tools] for t in pack["tasks"]},
        fixture_hash=canonical_hash({"materials": materials, "policies": policies}),
    )
    for path, value in (
        ("pack.json", pack),
        ("data/business_materials.json", materials),
        ("data/operating_policies.json", policies),
        ("practice/servers.json", manifest),
    ):
        write(destination / path, value)
    docker_files(destination)
    docker = destination / "practice/Dockerfile"
    relative = destination.relative_to(ROOT).as_posix()
    docker.write_text(
        docker.read_text(encoding="utf-8").replace(
            "ENV PYTHONDONTWRITEBYTECODE",
            f"COPY {relative}/practice/base_server.py /workspace/{relative}/practice/base_server.py\nENV PYTHONDONTWRITEBYTECODE",
        ),
        encoding="utf-8",
    )
    with (destination / "practice/Dockerfile.dockerignore").open(
        "a", encoding="utf-8"
    ) as file:
        file.write(f"!{relative}/practice/base_server.py\n")
    checks = []
    for i, (scenario, task) in enumerate(scenarios, 1):
        plan = {
            "calls": [("get_business_context", {}), *scenario["calls"]],
            "answer": scenario["answer"],
        }
        trial = run_reference(destination, {"task": task}, "single", plan)
        actual = final_expectation(task, trial["trace"], tools)
        if not actual["success"]:
            failed = [
                c["seq"]
                for c in task["conditions"]
                if not actual["conditions"][str(c["seq"])]
            ]
            raise AssertionError((task["code"], trial["trace"]["run_outcome"], failed))
        path = f"golden/expansion350/{task['code']}.success.json"
        write(destination / path, trial["trace"])
        entry = {
            "template": task["template"],
            "task_code": task["code"],
            "kind": "success",
            "trace": path,
            "expected": actual,
        }
        pack["golden"].append(entry)
        checks.append(
            {
                **entry,
                "case": "single_success",
                "provenance": "engine_FakeModel_reference_not_live",
            }
        )
        if i % 20 == 0:
            print(f"New normal references {i}/220", flush=True)
    task_map = {t["code"]: t for t in pack["tasks"]}
    for entry in pack["golden"]:
        assert (
            final_expectation(
                task_map[entry["task_code"]], read(destination / entry["trace"]), tools
            )
            == entry["expected"]
        )
    counts = Counter(t["template"] for t in pack["tasks"])
    assert len(counts) == 70 and set(counts.values()) == {5}
    assert len(pack["golden"]) == 740
    write(destination / "pack.json", pack)
    read_pack(destination)
    new_hash = pack_content_hash(pack)
    inherited = [
        r
        for r in read(SOURCE / "reference/rebuild_checks.json")["cases"]
        if r["task_code"] not in core_tasks
    ]
    all_checks = (
        read(REVIEW3 / "reference/rebuild_checks.json")["cases"] + inherited + checks
    )
    assert len(all_checks) == 1020
    for entry in all_checks:
        assert (
            final_expectation(
                task_map[entry["task_code"]], read(destination / entry["trace"]), tools
            )
            == entry["expected"]
        )
    write(
        destination / "reference/rebuild_checks.json",
        {
            "cases": all_checks,
            "pack_content_hash": new_hash,
            "task_count": 350,
            "golden_count": 740,
            "checks": 1020,
            "product_grader_version": GRADER_VERSION,
            "paid_model_calls": 0,
        },
    )
    old_specs = read(SOURCE / "reference/task_specifications.json")
    specifications = (
        read(REVIEW3 / "reference/task_specifications.json")
        + [s for s in old_specs if s["task_code"] not in core_tasks]
        + added_specs
    )
    for spec in specifications:
        task = task_map[spec["task_code"]]
        spec["public_prompt"] = task["prompt"]
        spec["short_request"] = task["prompt"].splitlines()[0]
    assert len(specifications) == 350
    write(destination / "reference/task_specifications.json", specifications)
    split = {t["code"]: t["split"] for t in pack["templates"]}
    usage = {t["code"]: set() for t in pack["templates"]}
    for entry in pack["golden"]:
        if entry["kind"] == "success":
            usage[entry["template"]].update(
                s["name"]
                for s in read(destination / entry["trace"])["spans"]
                if s["kind"] == "tool"
            )
    write(
        destination / "reference/tool_usage.json",
        {
            "available_tools_all_tasks": [t["name"] for t in tools],
            "availability_is_not_required_usage": True,
            "by_split": {
                name: {
                    code: sorted(names)
                    for code, names in usage.items()
                    if split[code] == name
                }
                for name in ("dev", "held")
            },
        },
    )
    assert hashes(SOURCE) == before and hashes(REVIEW3) == before3
    report = {
        "status": "350_task_authoring_complete_local_reference_checks_passed_independent_review_pending",
        "version": destination.name,
        "pack_content_hash": new_hash,
        "fixture_hash": manifest["fixture_hash"],
        "server_version": manifest["version"],
        "source_version": read(SOURCE / "pack.json")["pack_version"]["version"],
        "source_content_hash": pack_content_hash(read(SOURCE / "pack.json")),
        "source_files_sha256": before,
        "review3_content_hash": pack_content_hash(core),
        "review3_files_sha256": before3,
        "sources_preserved": True,
        "reviewed_tasks_synced": 75,
        "additional_types": 55,
        "new_tasks": 220,
        "new_goldens": 220,
        "new_golden_kind": "success_only",
        "registered_goldens": 740,
        "scope": {
            "types": 70,
            "tasks": 350,
            "tasks_per_type": 5,
            "dev_tasks": 150,
            "held_tasks": 200,
        },
        "reference_checks": 1020,
        "variant_specs": added_specs,
        "paid_model_calls": 0,
        "db_accessed": False,
        "copied_reports_are_historical": True,
        "pending": [
            "independent semantic review of 220 new cases",
            "held freeze after candidate development",
            "actual model diagnostics",
            "platform DB/queue/LLM truth validation",
        ],
        "known_ambiguity": config["known_ambiguity"],
    }
    if profile != "review3":
        splits = {t["code"]: t["split"] for t in pack["templates"]}
        assert all(splits[code] == "held" for code in PREVIOUSLY_DEV_EXPOSED)
        # The 1218 profile replaces this 3-type list with the computed 30-type list below.
        report.update(
            profile=profile,
            review_source_version=core["pack_version"]["version"],
            previously_dev_exposed_held_types={
                "types": PREVIOUSLY_DEV_EXPOSED,
                "tasks": sorted(t["code"] for t in pack["tasks"] if t["template"] in PREVIOUSLY_DEV_EXPOSED),
                "decision": "held 유지(사용자 12/17). 문항·자료·정답은 새로 작성. held 성적은 포함/제외 값을 함께 보고",
            },
            slack_message_reopen_types=sorted({t["template"] for t in pack["tasks"]
                                               if "slack_search" in materials[t["code"]].get("expanded_tables", {})
                                               and "slack_message" not in materials[t["code"]]["expanded_tables"]}),
        )
    if config.get("same_splits_as"):
        reference = read(config["same_splits_as"] / "pack.json")
        expected = {t["code"]: t["split"] for t in reference["templates"]}
        actual = {t["code"]: t["split"] for t in pack["templates"]}
        assert actual == expected, "type codes or dev/held splits changed"
        assert sorted(t["code"] for t in pack["tasks"]) == sorted(t["code"] for t in reference["tasks"])
        free_text = [(t["code"], r["args_include"]) for t in pack["tasks"]
                     for r in (t.get("confirmation") or {}).get("responses", [])
                     if {"text", "title", "body"} & set(r.get("args_include", {}))]
        assert not free_text, free_text
        held_types = {code for code, s in actual.items() if s == "held"}
        exposed = previously_dev(held_types)
        recent = {code for code, versions in exposed.items() if set(versions) - {"v0.1"}}
        report.update(
            same_splits_as=reference["pack_version"]["version"],
            previously_dev_exposed_held_types={
                "types": exposed,
                "tasks": sorted(t["code"] for t in pack["tasks"] if t["template"] in exposed),
                "decision": "held 유지(사용자 12/17). 문항·자료·정답은 새로 작성. held 성적은 세 묶음으로 보고",
            },
            held_reporting_groups={
                "all_held": sorted(held_types),
                "without_v02_v03_dev": sorted(held_types - recent),
                "never_dev": sorted(held_types - set(exposed)),
            },
        )
    if config.get("require_no_split_overlap"):
        from check_split_overlap import overlaps

        shared = overlaps(destination)
        assert not shared, shared
        report["split_overlap"] = {"checked_by": "scripts/check_split_overlap.py", "shared_dev_held_pairs": shared}
    if config.get("countercases"):
        from check_pack350_countercases import check

        report["countercases"] = check(destination, config.get("valid_paths", False))
    write(destination / "reference/expansion350_checks.json", report)
    print(
        json.dumps(
            {"tasks": 350, "goldens": 740, "pack_content_hash": new_hash},
            ensure_ascii=False,
        ),
        flush=True,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="review3")
    args = parser.parse_args()
    build(args.destination, args.profile)
