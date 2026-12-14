"""pack.json을 기준으로 단일 전체 문항 목록을 갱신한다. --check는 수정 없이 최신성 검사."""

import argparse
import csv
import io
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def classification_rows(root=ROOT, version="v0.2"):
    base = Path(root) / "packs/it_ops" / version
    public_summary = base.parent / (version + ".public.json")
    if not (base / "pack.json").exists() and public_summary.exists():
        return json.loads(public_summary.read_text(encoding="utf-8"))["_classification"]
    def read(name):
        return json.loads((base / name).read_text(encoding="utf-8"))
    pack = read("pack.json")
    groups = read("groups.json")["groups"]
    github_caps = {cap for tool in read("practice/servers.json")["tools"]
                   if (tool["service"], tool["access"]) == ("github", "read")
                   for cap in tool["capabilities"]}
    dynamic = set(read("data/new_tasks.json"))
    frozen = set(read("data/legacy_reads.json"))
    rows = []
    for template in pack["templates"]:
        code = template["code"]
        tasks = {t["code"] for t in pack["tasks"] if t["template"] == code}
        assert tasks and tasks <= dynamic | frozen and not tasks & dynamic & frozen, code
        modes = {"dynamic" if task in dynamic else "fixed_call" for task in tasks}
        assert len(modes) == 1, f"Mixed server modes: {code}"
        membership = [(key, group) for key, group in groups.items() if code in group["template_codes"]]
        assert len(membership) == 1, code
        group_id, group = membership[0]
        required = sorted(set(template["required_capabilities"]) & github_caps)
        rows.append({"template_code": code, "split": template["split"], "task_count": len(tasks),
                         "server_mode": modes.pop(), "group_id": group_id, "group_label": group["label"],
                         "required_github_read_count": len(required),
                         "required_github_read_bucket": str(len(required)) if len(required) < 2 else "2+",
                         "required_github_read_capabilities": ";".join(required)})
    return rows


def render_classification(root=ROOT, version="v0.2"):
    rows = classification_rows(root, version)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def render_catalog(root=ROOT):
    packs_dir = Path(root) / "packs"
    metadata = {}
    for summary in packs_dir.glob("*/v*.public.json"):
        value = json.loads(summary.read_text(encoding="utf-8"))
        if not value.get("_metadata_only"):
            raise ValueError("Public summary must be metadata only")
        # The summary filename follows the source directory, even if the DB version changes.
        target = (summary.parent / summary.name.removesuffix(".public.json") / "pack.json").resolve()
        metadata[target] = value
    paths = set(packs_dir.glob("*/v*/pack.json")) | set(metadata)
    packs = [(path, metadata[path.resolve()] if path.resolve() in metadata else json.loads(path.read_text(encoding="utf-8")))
             for path in sorted(paths)]
    held_codes = {t["code"] for _, pack in packs for t in pack["templates"] if t.get("split", "held") == "held"}
    totals = [sum(len(pack[key]) for _, pack in packs) for key in ("templates", "tasks", "golden")]
    lines = ["# 전체 평가팩 문항 목록", "",
             "자동 생성 파일. 원본은 각 pack.json이며 이 파일을 직접 수정하지 않는다.", "",
             "개발 문항의 정답·승인 정책을 포함한 내부 검수용 자료다. 에이전트·러너·연습 서버에 전달하지 않는다.",
             "어느 버전에서든 held로 분류된 유형은 문항 ID와 유형만 표시한다. 본문·정답·고정 응답·쓰기 시나리오는 원본 비공개 팩에서만 관리한다.", "",
             f"평가팩 {len(packs)}개 · 템플릿 {totals[0]}개 · 문항 {totals[1]}개 · 골든 {totals[2]}개.", "",
             "수량은 파일 등록 기준이며 제품 검증·독립 검수·DB 잠금 완료를 뜻하지 않는다.", "",
             "재생성: `.venv/Scripts/python.exe scripts/update_pack_catalog.py`", "",
             "최신성 검사: `.venv/Scripts/python.exe scripts/update_pack_catalog.py --check`", ""]
    for path, pack in packs:
        version = pack["pack_version"]
        relative = path.relative_to(packs_dir).as_posix()
        counts = Counter(task["template"] for task in pack["tasks"])
        lines += [f"## {version['pack_code']} / {version['version']}", "",
                  f"원본: [pack.json]({relative}) · 도메인: `{version['domain_code']}`", "",
                  f"템플릿 {len(pack['templates'])}개 · 문항 {len(pack['tasks'])}개 · 골든 {len(pack['golden'])}개", "",
                  "| 템플릿 | 문항 수 | 구분 | 필수 기능 |", "|---|---:|---|---|"]
        lines += [f"| {t['code']} | {counts[t['code']]} | {t.get('split', 'held')} | {', '.join(t.get('required_capabilities', []))} |"
                  for t in pack["templates"]]
        groups_path = path.parent / "groups.json"
        if "_groups" in pack or groups_path.exists():
            groups = pack["_groups"] if "_groups" in pack else json.loads(groups_path.read_text(encoding="utf-8"))["groups"]
            lines += ["", "업무 그룹은 팩 내부 분류이며 별도 평가팩이 아니다.", "", "| 업무 그룹 | 템플릿 | 문항 |", "|---|---:|---:|"]
            lines += [f"| {g['label']} | {len(g['template_codes'])} | {sum(counts[c] for c in g['template_codes'])} |" for g in groups.values()]
        lines += [""]
        for task in pack["tasks"]:
            if pack.get("_metadata_only") or task["template"] in held_codes:
                protection = "메타데이터 전용" if pack.get("_metadata_only") else "held 보호"
                lines += [f"### {task['code']}", "", f"유형: `{task['template']}` · {protection}: 상세 비공개", ""]
                continue
            lines += [f"### {task['code']}", "", f"유형: `{task['template']}`", "", task["prompt"], "",
                      "정답 조건:", "", "```json", json.dumps(task["conditions"], ensure_ascii=False, indent=2), "```", ""]
            if task.get("confirmation") is not None:
                lines += ["고정 사용자 응답 정책(엔진 전용):", "", "```json",
                          json.dumps(task["confirmation"], ensure_ascii=False, indent=2), "```", ""]
            if task.get("write_scenario") is not None:
                lines += ["가짜 쓰기·상태 시나리오(엔진 전용):", "", "```json",
                          json.dumps(task["write_scenario"], ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines).rstrip() + "\n"


def write_catalog(root=ROOT):
    path = Path(root) / "packs/QUESTIONS.md"
    path.write_text(render_catalog(root), encoding="utf-8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        path = ROOT / "packs/QUESTIONS.md"
        if not path.exists() or path.read_text(encoding="utf-8") != render_catalog():
            raise SystemExit("문항 목록이 오래되었습니다. update_pack_catalog.py를 실행하세요.")
        print("전체 문항 목록이 pack.json과 일치합니다.")
    else:
        print(write_catalog())
    classification = ROOT / "packs/it_ops/v0.2/analysis_classification.csv"
    expected = render_classification()
    if args.check:
        if not classification.exists() or classification.read_text(encoding="utf-8-sig") != expected:
            raise SystemExit("분류표가 오래되었습니다. update_pack_catalog.py를 실행하세요.")
        print("분류표가 평가팩 명세와 일치합니다.")
    else:
        classification.write_text(expected, encoding="utf-8-sig", newline="\n")
        print(classification)
