"""① 외부 에이전트 결과(JSONL)를 ②의 판정기로 마저 채점합니다. 에이전트는 다시 돌리지 않고 DB 도 안 씁니다. 유료(OpenAI).

  python scripts/eng_agent_judge.py 결과.jsonl [...] --pack-version v0.5-350-1218 --out 판정.jsonl [--leak-check 검사.json] [--cap-krw 1000]

DB 채점과 같은 설정·표결(seeds 0002·0011)입니다. 규칙으로 다 확인되는 문항은 규칙만으로 정하므로(12/20 ①② 합의)
규칙을 통과했고 글 내용까지 봐야 하는 시행만 판정합니다. 예전 방법으로 낸 판정 파일에는 이어 쓰지 못합니다.
성공률에 넣을 수 있는 시행(eng_agent_summary.excluded)만 판정합니다. 규칙으로 이미 떨어진 것, 보류, 환경 오류는 부르지 않습니다.
결과는 eng_agent_summary.py --judged 로 붙입니다. 이미 판정한 시행은 건너뛰므로 멈춘 뒤 같은 명령으로 이어집니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs/it_ops"
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]

from eng_agent_summary import JUDGE, METHOD, excluded, outcome, read_rows  # noqa: E402
from psycopg.pq import TransactionStatus  # noqa: E402

from slotagent.common import checks  # noqa: E402
from slotagent.common.hashing import canonical_hash  # noqa: E402
from slotagent.common.llm import Price, ProviderModel  # noqa: E402
from slotagent.engine.eng_gateway import ReadOnlyPack  # noqa: E402
from slotagent.engine.write_proxy import BUILTIN_NAMES, SUBMIT  # noqa: E402
from slotagent.grading.eng_context import from_tools  # noqa: E402
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem  # noqa: E402
from slotagent.grading.eng_rules import check  # noqa: E402
from slotagent.grading.pack_classify import classify  # noqa: E402
from slotagent.grading.pack_judge import judge_messages, parse, system_prompt  # noqa: E402

MODEL = "gpt-4.1-mini"
SETTINGS = {"schema_version": 1, "temperature": 0, "votes": 3, "grounded_model": "gpt-4.1", "tiebreak_model": "gpt-4.1",
            "questions": ["plan_steps", "grounded", "result_class"], "rubric_version": "rc-1.15"}
PRICES = {"gpt-4.1-mini": Price(Decimal("0.53756"), Decimal("2.15024")),   # seeds 0004·0006 (원/1k)
          "gpt-4.1": Price(Decimal("2.6878"), Decimal("10.7512"))}


def identity() -> dict:
    """같은 판정기로 낸 판정인지 가르는 값."""
    prompts = "".join(system_prompt(q, SETTINGS["rubric_version"]) for q in SETTINGS["questions"])
    return {"model": MODEL, "settings": SETTINGS, "method": METHOD,
            "prompt_sha256": hashlib.sha256(prompts.encode()).hexdigest()}


def grade_item(number: int, row: dict, pack) -> GradeItem:
    task = pack.task(row["task_code"])
    writable = any(t["access"] == "write" for t in pack.tools)
    context = from_tools(pack.tools, task.get("confirmation"), BUILTIN_NAMES | {SUBMIT} if writable else frozenset())
    conditions = []
    for c in task["conditions"]:
        passed, evidence = check(c["kind"], c["spec"], row["trace"], **context)
        saved = row["conditions"][str(c["seq"])]
        if passed != (True if row["undecided"].get(str(c["seq"])) == "truth_judge_required" else saved):
            raise ValueError(f"{row['trial_id']}: 다시 한 규칙 채점이 저장된 결과와 다릅니다. 팩이나 채점기가 바뀌었습니다.")
        conditions.append(ConditionResult(c["seq"], c["seq"], c["kind"], passed, evidence, None,
                                          checks.condition_gate(c["kind"], c["spec"])))
    return GradeItem(0, number, task["prompt"], row["trace"], row["run_outcome"], tuple(conditions), False, False, MODEL, SETTINGS,
                     requires_truth_judge=checks.requires_truth_judge(task["conditions"]))


def judge_rows(rows: list[dict], pack, save, *, adapter, cap_krw: Decimal, spent: Decimal = Decimal(0), workers: int = 4) -> None:
    items = [grade_item(n, row, pack) for n, row in enumerate(rows)]   # 모델을 부르기 전에 모두 확인
    conn, lock, held = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE)), Lock(), {}
    votes = {n: [] for n in range(len(rows))}

    def vote(conn, item, question, number, model, _):   # classify 는 adapter 를 안 넘겨 기본(실제 모델)이 오므로 바깥 것을 씀
        nonlocal spent
        specs = [(c["seq"], c["spec"]) for c in pack.task(rows[item.trial_id]["task_code"])["conditions"]]
        messages, price = judge_messages(item, question, specs), PRICES[model]
        bound = price.calculate(len(json.dumps(messages, ensure_ascii=False).encode()) + 1024, 1200)
        with lock:
            if spent + sum(held.values(), Decimal(0)) + bound > cap_krw:
                raise RuntimeError("비용 상한에 닿아 멈춥니다. --cap-krw 를 올리고 같은 명령을 다시 실행하면 이어집니다.")
            held[key := object()] = bound
        try:
            reply = adapter.chat(provider="openai", model=model, messages=messages, tools=[], temperature=SETTINGS["temperature"],
                                 seed=number, max_tokens=1200, max_api_retries=0, timeout_sec=60, price=price)
        except BaseException:
            with lock:   # 청구됐는지 모르므로 잡아 둔 값을 쓴 것으로 봄
                spent += held.pop(key)
            raise
        with lock:
            del held[key]
            spent += reply.cost_krw
        try:
            data = parse(reply.text, question, SETTINGS["rubric_version"])
        except (ValueError, KeyError, TypeError):   # pack_judge.vote 와 같은 처리
            data = {"answer": "undecidable", "result_class": "ask_or_giveup", "first_fail_type": "final_answer",
                    "judge_status": "undecidable", "quote": "invalid_judge_response"}
        votes[item.trial_id].append({"question": question, "vote_no": number, "model": model, "answer": data["answer"],
                                     "quote": data["quote"], "cost_krw": float(reply.cost_krw)})
        return data

    def one(number):
        verdict, row = classify(conn, items[number]), rows[number]
        with lock:
            save({"trial_id": row["trial_id"], "trace_hash": canonical_hash(row["trace"]), "judge": identity(),
                  "verdict": asdict(verdict), "votes": votes[number], "cost_krw": sum(v["cost_krw"] for v in votes[number])})

    with patch("slotagent.grading.pack_judge.vote", vote), ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(one, n) for n in range(len(rows))]
        try:
            for job in jobs:
                job.result()
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def main(argv=None):
    from dotenv import load_dotenv
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, nargs="+")
    parser.add_argument("--pack-version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--leak-check", type=Path, action="append", default=[])
    parser.add_argument("--cap-krw", type=Decimal, default=Decimal(1000))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    pack = ReadOnlyPack(PACKS / args.pack_version, writes=True)
    rows, checked = read_rows(args.results), read_rows(args.leak_check, whole=True)
    if any(r["pack_sha256"] != pack.sha256 for r in rows):
        parser.error("시행에 쓴 평가팩이 --pack-version 과 다릅니다.")
    done = read_rows([args.out]) if args.out.exists() else []
    if any(d["judge"] != identity() for d in done):
        parser.error("채점 방법이나 판정기 설정이 다른 판정이 든 파일입니다. 새 파일에 쓰세요.")
    seen = {d["trial_id"] for d in done}
    todo = [r for r in rows if excluded(r, checked) is None and outcome(r) == JUDGE and r["trial_id"] not in seen]
    print(f"판정할 시행 {len(todo)}건, 이미 판정 {len(seen)}건")
    load_dotenv(ROOT / ".env")
    with args.out.open("a", encoding="utf-8") as out:
        def save(line):
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            out.flush()
        judge_rows(todo, pack, save, adapter=ProviderModel(), cap_krw=args.cap_krw,
                   spent=sum((Decimal(str(d["cost_krw"])) for d in done), Decimal(0)))
    print(f"누계 {sum(d['cost_krw'] for d in read_rows([args.out])):,.0f}원")


if __name__ == "__main__":
    main()
