"""① 외부 에이전트 결과(JSONL) 요약. 모델 호출·DB 없음. 순위와 통계 판정은 하지 않습니다(③ 몫).

  python scripts/eng_agent_summary.py 결과1.jsonl [결과2.jsonl ...] [--judged 판정.jsonl] [--leak-check 검사.json] [--json]

성공률에 넣는 시행(② 12/19 합의): 격리 컨테이너 + 모델 중계 + 이미지에 팩 흔적 없음. 나머지는 이유와 함께 건수만 보여 줍니다.
보류와 판정기 대기는 실패가 아니므로 성공률을 범위(모두 실패일 때 ~ 모두 통과일 때)로 적습니다.
고객 주소 서버는 자료가 고정되지 않아 성공률 없이 확정 실패와 보류 건수만 냅니다.
--judged 는 eng_agent_judge.py 결과입니다. 없으면 규칙 채점만이라 통과한 시행도 판정기가 떨어뜨릴 수 있습니다.
--leak-check 는 이미지 검사를 넣기 전(12/19)에 돌린 시행용입니다. slotagent.engine.eng_image_check 결과의 이미지와 설정 파일 이름이 같을 때만 씁니다.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from slotagent.common.hashing import canonical_hash  # noqa: E402

PASS, FAIL, JUDGE, HELD, ENV = "통과", "실패", "판정기 대기", "보류", "환경 오류"
UNDECIDED = "판정 불가"   # 판정기가 근거가 모자란다고 답함
HELD_REASONS = {"rule_undecidable", "data_not_frozen"}


def outcome(row: dict) -> str:
    if row["run_outcome"] == "env_error":   # 답이 없어 submission_missing 으로도 적히므로 먼저 봄
        return ENV
    reason = row["failure_reason"]
    if reason is None:
        if row["rule_success"] is not True:
            raise ValueError("실패 이유 없이 실패한 시행이 있습니다.")
        return PASS
    return HELD if reason in HELD_REASONS else JUDGE if reason == "truth_judge_required" else FAIL


def read_rows(paths: list[Path], *, whole: bool = False) -> list[dict]:
    """JSONL 의 줄들. whole 이면 파일 하나가 JSON 하나."""
    texts = [p.read_text(encoding="utf-8") for p in paths]
    return [json.loads(t) for t in texts] if whole else [json.loads(x) for t in texts for x in t.splitlines() if x.strip()]


def judged_outcome(row: dict, judged: dict[str, dict] | None) -> str:
    """판정까지 붙인 결과. 판정을 주었으면 판정할 시행이 모두 있어야 합니다(일부만 판정한 성공률을 막음)."""
    found = outcome(row)
    if judged is None or found not in (PASS, JUDGE):
        return found
    line = judged.get(row["trial_id"])
    if line is None or line["trace_hash"] != canonical_hash(row["trace"]):
        raise ValueError("판정이 없거나 다른 기록으로 낸 판정인 시행이 있습니다. eng_agent_judge.py 를 끝까지 실행하세요.")
    verdict = line["verdict"]
    return UNDECIDED if verdict["judge_status"] != "ok" else PASS if verdict["result_class"] == "correct" else FAIL


def excluded(row: dict, checks: list[dict]) -> str | None:
    """성공률에 못 넣는 이유. 넣어도 되면 None."""
    if row["practice_environment"] == "customer_http":
        return "고객 주소 서버"
    isolation = row.get("isolation", {})
    if isolation.get("kind") != "container":
        return "격리 안 함"
    if row["observation_scope"] != "gateway_tools_and_relay_models":
        return "모델 중계 안 씀"
    leak = isolation.get("leak_check") or next(
        (c for c in checks if set(isolation.get("files", [])) <= set(c.get("agent_files", []))
         and c["image_id"] == isolation["image_id"]), None)
    if leak is None:
        return "이미지 검사 기록 없음"
    if leak["image_id"] != isolation["image_id"]:
        return "검사한 이미지와 다름"
    return None if leak["clean"] is True else "이미지에 팩 흔적이 있거나 다 못 봄"


def _one(rows: list[dict], name: str, value) -> object:
    found = {value(row) for row in rows}
    if len(found) != 1:
        raise ValueError(f"{name} 이(가) 다른 시행이 섞여 있어 같이 요약하지 않습니다.")
    return found.pop()


def _rate(counts: Counter) -> dict | None:
    total = sum(counts[k] for k in (PASS, FAIL, JUDGE, UNDECIDED, HELD))
    return {"trials": total, "low": counts[PASS] / total, "high": (total - counts[FAIL]) / total} if total else None


def summarize(rows: list[dict], checks: list[dict] = (), judged: list[dict] | None = None) -> dict:
    if not rows:
        raise ValueError("요약할 시행이 없습니다.")
    for row in rows:
        if row.get("grading_mode") != "dev_rules_only":
            raise ValueError("관문의 규칙 채점 결과만 요약합니다.")
    keys = Counter((r["candidate"], r["task_code"], r["rep"]) for r in rows)
    if repeated := [k for k, n in keys.items() if n > 1]:
        raise ValueError(f"같은 후보·문항·반복이 두 번 이상 있습니다({len(repeated)}건). 어느 것을 쓸지 정한 파일만 주세요.")
    premise = {"pack_sha256": _one(rows, "평가팩", lambda r: r["pack_sha256"]),
               "practice_environment": _one(rows, "자료 서버", lambda r: r["practice_environment"]),
               "strict_tools": _one(rows, "--strict-tools 설정", lambda r: r.get("strict_tools", False))}
    if judged is not None:
        if len({json.dumps(line["judge"], sort_keys=True) for line in judged}) > 1:
            raise ValueError("판정기 설정이 다른 판정이 섞여 있습니다.")
        judged = {line["trial_id"]: line for line in judged}
    premise["judged"] = judged is not None
    groups, scored = {}, defaultdict(dict)
    for name in sorted({r["candidate"] for r in rows}):
        mine = [r for r in rows if r["candidate"] == name]
        why = {id(r): excluded(r, checks) for r in mine}
        used = [r for r in mine if why[id(r)] is None]
        for r in used:
            scored[name][r["task_code"], r["rep"]] = judged_outcome(r, judged)
        counts, costs = Counter(scored[name].values()), [r["cost_krw"] for r in used]
        out = [r for r in mine if why[id(r)] is not None]
        groups[name] = {
            "trials": len(mine), "scored": len(used), "counts": dict(counts), "rate": _rate(counts),
            "fail_reasons": dict(Counter(r["failure_reason"] if outcome(r) == FAIL else "judge_failed" for r in used
                                         if scored[name][r["task_code"], r["rep"]] == FAIL)),
            # 판정기도 틀립니다(12/19 DEPLOY_RECOVERY-X001). 규칙과 갈린 시행은 사람이 기록을 봐야 합니다.
            "overturned": sorted(f"{r['task_code']}#{r['rep']}" for r in used
                                 if outcome(r) == PASS and scored[name][r["task_code"], r["rep"]] == FAIL),
            "excluded": dict(Counter(why[id(r)] for r in out)), "excluded_counts": dict(Counter(map(outcome, out))),
            "models": sorted({c["model"] for r in mine for c in r.get("model_calls", []) if c.get("model")}),
            "memo_calls": sum(r.get("memo_tools", {}).get("calls", 0) for r in used),
            "refused_model_calls": sum(len(r.get("model_rejections", [])) for r in used),
            # 하나라도 모르면 평균을 내지 않음(모르는 비용을 0 으로 보이지 않게)
            "cost_krw_mean": sum(costs) / len(costs) if costs and None not in costs else None,
            "seconds_median": median(s) if (s := [r["elapsed_sec"] for r in used if r["elapsed_sec"] is not None]) else None}
    pairs = []
    names = [n for n in groups if scored[n]]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = [(scored[a][k], scored[b][k]) for k in scored[a].keys() & scored[b].keys()]
            sure = Counter((x, y) for x, y in both if {x, y} <= {PASS, FAIL})
            pairs.append({"a": a, "b": b, "common": len(both), "same_trials": scored[a].keys() == scored[b].keys(),
                          "both_pass": sure[PASS, PASS], "only_a": sure[PASS, FAIL], "only_b": sure[FAIL, PASS],
                          "both_fail": sure[FAIL, FAIL], "undecided": len(both) - sum(sure.values())})
    return {"kind": "external_agent_summary", "premise": premise, "candidates": groups, "pairs": pairs}


def render(result: dict) -> str:
    def counted(values):
        return ", ".join(f"{k} {v}" for k, v in sorted(values.items())) or "없음"

    def rate(group):
        if (r := group["rate"]) is None:
            return "내지 않음"
        low, high = (f"{v:.0%}" for v in (r["low"], r["high"]))
        return low if r["low"] == r["high"] else f"{low} ~ {high}"

    premise = result["premise"]
    lines = ["# 외부 에이전트 결과 요약", "",
             f"- 평가팩 `{premise['pack_sha256'][:12]}`, 자료 서버 `{premise['practice_environment']}`, "
             f"strict 도구 모양 {'켬' if premise['strict_tools'] else '끔'}",
             "- 규칙 채점과 판정기(②)까지 한 결과입니다. 순위와 통계 판정이 아닙니다." if premise["judged"] else
             "- **규칙 채점만 했습니다. 통과한 시행도 판정기에서 떨어질 수 있어 성공률은 확정이 아닙니다.** 순위와 통계 판정도 아닙니다.",
             "- 성공률에는 격리 컨테이너, 모델 중계, 깨끗한 이미지를 모두 갖춘 시행만 넣었습니다. "
             "범위는 보류·판정기 대기·판정 불가가 모두 실패일 때와 모두 통과일 때입니다.", "",
             "| 에이전트 | 모델 | 성공률 | 통과 | 실패 | 판정기 대기 | 판정 불가 | 보류 | 환경 오류 | 평균 비용(원) | 시간 중앙값(초) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, g in result["candidates"].items():
        cost = "모름" if g["cost_krw_mean"] is None else f"{g['cost_krw_mean']:,.0f}"
        seconds = "-" if g["seconds_median"] is None else f"{g['seconds_median']:.0f}"
        lines.append(f"| {name} | {', '.join(g['models']) or '모름'} | {rate(g)} | "
                     + " | ".join(str(g["counts"].get(k, 0)) for k in (PASS, FAIL, JUDGE, UNDECIDED, HELD, ENV)) + f" | {cost} | {seconds} |")
    lines.append("")
    for name, g in result["candidates"].items():
        if g["fail_reasons"]:
            lines.append(f"- {name} 실패 이유: {counted(g['fail_reasons'])}")
        if g["overturned"]:
            lines.append(f"- {name} 규칙은 통과했으나 판정기가 떨어뜨린 시행(판정 근거를 사람이 확인할 것): {', '.join(g['overturned'])}")
        if g["excluded"]:
            lines.append(f"- {name} 성공률에서 뺀 시행 {g['trials'] - g['scored']}건: {counted(g['excluded'])} "
                         f"(결과: {counted(g['excluded_counts'])})")
        if g["memo_calls"]:
            lines.append(f"- {name} 메모 도구 사용 {g['memo_calls']}회(확인한 도구라 실패로 세지 않음)")
        if g["refused_model_calls"]:
            lines.append(f"- {name} 중계가 거절한 모델 호출 {g['refused_model_calls']}건. 실패가 우리 제한 때문인지 기록을 확인하세요.")
    for p in result["pairs"]:
        lines.append(f"- {p['a']} 와 {p['b']}, 같은 문항·반복 {p['common']}건: 둘 다 통과 {p['both_pass']}, {p['a']} 만 {p['only_a']}, "
                     f"{p['b']} 만 {p['only_b']}, 둘 다 실패 {p['both_fail']}, 미정 {p['undecided']}"
                     + ("" if p["same_trials"] else ". **푼 문항이 달라 위 성공률끼리 바로 비교하면 안 됩니다.**"))
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, nargs="+")
    parser.add_argument("--judged", type=Path, action="append")
    parser.add_argument("--leak-check", type=Path, action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = summarize(read_rows(args.results), read_rows(args.leak_check, whole=True),
                           read_rows(args.judged) if args.judged else None)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result))


if __name__ == "__main__":
    main()
