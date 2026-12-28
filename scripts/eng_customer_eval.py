"""① 고객 도구로 평가하기 (화면·DB 없는 첫 판). backend 의 Python 환경으로 실행합니다.

1) 도구 읽기    python ../scripts/eng_customer_eval.py tools servers.json --out eval.json
   서버가 조회 전용이라고 밝히지 않은 도구는 write 로 적힙니다. eval.json 에서 조회만 하는 도구를 read 로 고칩니다.
2) 문제 초안    python ../scripts/eng_customer_eval.py draft eval.json --purpose "주문 문의 응대" --count 10
   문제·정답·근거를 보고 맞는 것만 approved 를 true 로 바꿉니다. 고치거나 지워도 됩니다.
3) 구성 비교    python ../scripts/eng_customer_eval.py compare eval.json setups.json --reps 2

servers.json 은 {"servers": {이름: [실행 파일, 인자...]}} 또는 데스크톱 앱의 mcpServers 모양입니다(인자의 파일 경로는 전체 경로로).
setups.json 은 [{"label", "provider", "model", "instructions", "tools": [...], "search": true}] 이고 첫 구성이 기준입니다.
모델 설정이 더 필요하면 "temperature"(생략하면 1)와 "runtime"({"reasoning_effort": "medium", ...})을 적습니다.
모델 회사로 도구 응답이 전달되므로 민감한 값을 뺀 시험용 자료를 씁니다. 쓰기 도구는 실행하지 않고 가짜 결과를 줍니다.
가격(원/1천 토큰)은 --price 모델=입력,출력 으로 줍니다. 예산을 넘으면 다음 모델 호출 전에 멈춥니다.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/src"))

from slotagent.common.llm import Price, ProviderModel  # noqa: E402
from slotagent.orchestrator import customer_tasks as ct  # noqa: E402
from slotagent.runner_mcp_config import normalize_local_config  # noqa: E402

PRICES = {"gpt-5.4-mini": ("1.007925", "6.04755"), "gpt-6.2-sol": ("2.6878", "13.439")}   # db/seeds 0005·0012 와 같은 값


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _save(path: str, data) -> None:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None, model=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    tools = commands.add_parser("tools")
    tools.add_argument("servers")
    tools.add_argument("--out", required=True)
    draft = commands.add_parser("draft")
    draft.add_argument("--purpose", required=True)
    draft.add_argument("--count", type=int, default=10)
    draft.add_argument("--provider", default="openai")
    draft.add_argument("--model", default="gpt-6.2-sol")
    compare = commands.add_parser("compare")
    for sub in (draft, compare):
        sub.add_argument("file")
        sub.add_argument("--budget-krw", type=float, default=1000)
        sub.add_argument("--price", action="append", default=[])
    compare.add_argument("setups")
    compare.add_argument("--reps", type=int, default=1)
    compare.add_argument("--workers", type=int, default=2, help="동시에 푸는 수. 풀이마다 고객 서버를 하나씩 띄움")
    compare.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "tools":
        servers, _ = normalize_local_config(_load(args.servers), Path(args.servers))
        found = asyncio.run(ct.list_tools(servers))
        _save(args.out, {"servers": servers, "tools": found, "tasks": []})
        for tool in found:
            print(tool["access"], tool["name"])
        return 0
    data, meter = _load(args.file), ct.Meter(args.budget_krw)
    prices = {**PRICES, **{name: tuple(value.split(",")) for name, value in (p.split("=", 1) for p in args.price)}}
    prices = {name: Price(*map(Decimal, value)) for name, value in prices.items()}
    model = model or ProviderModel()
    if args.command == "draft":
        if data["tasks"]:
            parser.error("이미 문제가 있는 파일입니다. 확인한 내용을 덮어쓰지 않게 tasks 를 비우거나 새 파일을 쓰세요.")
        out = ct.draft({k: data[k] for k in ("servers", "tools")}, purpose=args.purpose, count=args.count, model=model, meter=meter,
                       price=prices[args.model], setup={"provider": args.provider, "model": args.model, "runtime": {
                           "max_output_tokens": 16000, **({"reasoning_effort": "medium"} if args.provider == "openai" else {})}})
        _save(args.file, out)
        for task in out["tasks"]:
            print(task["code"], task["prompt"].split("\n")[0], "→", {c["spec"]["key"]: c["spec"]["expected"] for c in task["conditions"]})
        for item in out["rejected"]:
            print("버림:", item["reason"])
    else:
        out = ct.compare(data, _load(args.setups), reps=args.reps, model=model, price=prices, meter=meter, workers=args.workers)
        _save(args.out, out)
        print(json.dumps(out["summary"], ensure_ascii=False, indent=2))
        if out["data_changed"]:
            print("실행 중에 자료가 바뀌어 뺀 문제:", ", ".join(out["data_changed"]))
    print(f"쓴 돈 {meter.spent:.0f}원")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
