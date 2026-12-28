"""본실험(held) 실행 도우미 (①). 사전 등록 docs/experiments/prereg_main_draft_1220.md (12/23 팩).

12/11 예비·본 실험 도구(run_pilot_1205.py·run_model_gates.py)의 함수를 그대로 쓰고 본실험 값만 바꿉니다.
그 두 파일과 12/11 기록은 고치지 않습니다.

후보 (github 조회 자리 32개만 다르고 나머지 도구 27개·모델·지시문·실행 설정은 같음)
  A  32개를 처음부터 모두 보여 줌 (tool_bundle, 등록 때 자동 기준)
  S  32개를 숨기고 BM25 검색(top_k 5)으로 찾게 함
  F  S 와 같고 get_business_context 하나만 늘 보임 (always_loaded)
모델 gpt-6.2-sol (temperature 1, reasoning medium, 출력 8,000), max_steps 60, 300초. 판정기는 DB judge.settings(rc-1.15).

실행 (backend 폴더에서, .env 의 DATABASE_URL·OPENAI_API_KEY, SLOTAGENT_USER_ID 설정 뒤):
  uv run python ../scripts/run_main_1223.py <명령> [옵션]

명령 (순서대로):
  plan                     DB 없이 후보 명세 해시를 ② candidate_scope.json 과 대조, 70유형 범위 계산
  check                    가격·판정 설정·팩 상태·시작 전 검사·dev/held 문항 수 (빠진 것이 있으면 종료 코드 1)
  servers --image IMG      워커 서버 설정 쓰기. IMG = slotagent-it-ops-v05@sha256:<digest>
  register                 에이전트(도구 59개) 등록 + S·F 후보 등록
  create-gate              dev 관문: dev 30유형 × 첫 문항 1개 × A·S·F × 1회 = 90
  run --stage gate|held    실험 시작. held 는 시작 직전 열람·풀이 재검사
  status --stage gate|held 진행 상태
  gate-check               관문 멈춤 기준(제외율 5%·판정기 형식 오류 3%) + 검색 기록
  cost --reps N            관문 실측 단가로 held 예산 제안 (× 200문항 × N회 × 1.3)
  create-held --reps N --budget 원 --detectable SUP,NI --i-registered
                           held 200문항 × A·S·F × N회. 사전 등록 확정·팩 잠금 뒤에만. SUP·NI = ③ 최소 판별 차이(%p)
  report --stage gate|held [--out 파일]   후보별 종료 사유·검색·비용·제출 누락·판정기 형식 오류

팩 잠금은 이 스크립트로 하지 않습니다. 4인 확인 뒤 시작 전 검사 기록(sa_env_checks)과 한 트랜잭션으로 따로 합니다.
상태 파일은 지금 폴더의 main_state_1223.json (MAIN_STATE 로 바꿀 수 있음). 워커는 따로 띄웁니다:
  $env:PYTHONPATH = "src"; uv run python -m slotagent.workers.eng_serve --stdio <servers 가 쓴 파일> --grade --stats
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_model_gates as gates  # noqa: E402
import run_pilot_1205 as pilot  # noqa: E402

from slotagent.common import checks  # noqa: E402
from slotagent.common.hashing import canonical_hash  # noqa: E402

PACK = pilot.ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
GATE_BUDGET_KRW = 20000   # 계획서 7절: 관문 상한 2만 원(풀이 + sol 판정)
ALWAYS = ["get_business_context"]
LABELS = ["A", "S", "F"]
STAGE_KEYS = {"gate": "gate_experiment_id", "held": "held_experiment_id"}


def components(spec: dict) -> dict[str, dict]:
    """A(자동 기준)·S·F 의 component_spec. ② check_held20_candidates.py 와 같은 모양."""
    base = checks.baseline_component(spec, {"service": pilot.SLOT[0], "access": pilot.SLOT[1]})
    return {"A": base,
            "S": {**copy.deepcopy(base), "kind": "tool_search", "search": dict(pilot.SEARCH)},
            "F": {**copy.deepcopy(base), "kind": "tool_search", "search": {**pilot.SEARCH, "always_loaded": ALWAYS}}}


def configure(set_=setattr) -> None:
    """run_pilot_1205 의 함수들이 모듈 전역을 읽으므로 본실험 값으로 바꿔 넣음. import 만으로는 안 바꿈
    (같은 프로세스의 12/11 시험·도구가 영향받지 않게). 시험은 set_=monkeypatch.setattr 로 부름."""
    values = {
        "PACK": PACK,
        "PACK_HASH": "sha256:9d2b599b452fc73e2f6b9b701d3efd18a0735e3d57bce17fc920db9d13ac62ce",
        "STATE": Path(os.environ.get("MAIN_STATE", "main_state_1223.json")).resolve(),
        "TAG": "main1223",
        "RUNTIME": {**pilot.RUNTIME, "max_steps": 60},   # 사전 등록 1절. 30 으로 돌린 기록과 합치지 않음
        "SPLITS": pilot.pack_splits(PACK),
        "HELD_DETECTABLE": None,   # ③ 값을 create-held --detectable 로만 받음 (12/11 값은 후보 2개 기준)
        "DROP_REGRESSION_LIMIT": True,   # 본실험 판정에 회귀율 한도를 쓰지 않음 (사전 등록 3절)
        "STAGES": {},   # 12/11 의 gate·main 단계는 안 씀 (cost 가 held 로 채움)
        "components": components,   # register·check 의 범위 계산이 A·S·F 를 씀
    }
    for name, value in values.items():
        set_(pilot, name, value)


def cmd_plan(_args) -> int:
    spec = pilot.agent_spec()
    want = pilot.read(PACK / "reference/candidate_scope.json")["candidates"]
    templates = pilot.read(pilot.PACK / "pack.json")["templates"]
    bad = []
    print(f"에이전트 도구 {len(spec['tools'])}개, github 조회 자리 {len(pilot.slot_tools(spec))}개")
    for label, comp in components(spec).items():
        snap = pilot.snapshot(spec, comp)
        scope = checks.template_scope(snap["tools"], templates)
        off = sorted(code for code, s in scope.items() if s != "in_scope")
        got, expect = canonical_hash(comp), want[label]["component_spec_hash"]
        hidden = len(snap.get("tool_search", {}).get("deferred", []))
        print(f"{label}: {got} ({'② 와 같음' if got == expect else '② 와 다름 ' + expect}), 숨김 {hidden}개, "
              f"범위 밖 {len(off)}/{len(scope)}유형, runtime max_steps {snap['runtime']['max_steps']}")
        bad += [f"{label} 해시"] * (got != expect) + [f"{label} 범위"] * bool(off)
    print("문제:", bad if bad else "없음")
    return 1 if bad else 0


def cmd_register(_args) -> int:
    if "agent_version_id" in pilot.state():
        print("이미 등록됨:", {k: pilot.state()[k] for k in ("agent_version_id", "slot_id", "candidates")})
        return 0
    pilot.save(**pilot.register(pilot.api(), pilot.MODEL, pilot.TAG, "본실험 1223"))
    print("등록:", pilot.state())
    return 0


def created(stage: str) -> bool:
    if STAGE_KEYS[stage] in pilot.state():
        print(f"{stage} 실험 이미 있음:", pilot.state()[STAGE_KEYS[stage]])
        return True
    if "candidates" not in pilot.state():
        raise SystemExit("먼저 register")
    return False


def cmd_create_gate(_args) -> int:
    if created("gate"):
        return 0
    st = pilot.state()
    out = pilot.create(pilot.api(), st, LABELS, tasks_per_type="first", reps=1, budget_krw=GATE_BUDGET_KRW,
                       expected_tasks=pilot.SPLITS["dev"][0], key=f"{pilot.TAG}-gate-{st['agent_version_id']}")
    pilot.save(**{STAGE_KEYS["gate"]: out["experiment_id"]})
    return 0


def parse_detectable(text: str) -> dict:
    try:
        sup, ni = (float(x) for x in text.split(","))
    except ValueError:
        raise SystemExit("--detectable 은 우월,비열등 %p 두 숫자 (예: 12.5,8.0)") from None
    if not (0 < sup <= 100 and 0 < ni <= 100):
        raise SystemExit("--detectable 값은 0 초과 100 이하")
    return {"superiority_pp": sup, "noninferiority_pp": ni, "method": "approximate"}


def cmd_create_held(args) -> int:
    if not args.i_registered:
        raise SystemExit("사전 등록 확정·팩 잠금이 끝났을 때만 --i-registered 로 부르세요 (held 는 한 번만 씀).")
    if created("held"):
        return 0
    pilot.HELD_DETECTABLE = parse_detectable(args.detectable)
    st = pilot.state()
    out = pilot.create(pilot.api(), st, LABELS, tasks_per_type="all", reps=args.reps, budget_krw=args.budget,
                       expected_tasks=pilot.SPLITS["held"][1], split="held",
                       key=f"{pilot.TAG}-held-{st['agent_version_id']}")
    pilot.save(**{STAGE_KEYS["held"]: out["experiment_id"]})
    return 0


def experiment(stage: str) -> int:
    if STAGE_KEYS[stage] not in pilot.state():
        raise SystemExit(f"{stage} 실험이 없습니다 (먼저 create-{stage})")
    return pilot.state()[STAGE_KEYS[stage]]


def cmd_run(args) -> int:
    exp = experiment(args.stage)
    if args.stage == "held":
        with pilot.connect() as conn:
            pilot.check_held_before_run(conn, [exp])
    print(pilot.call(pilot.api(), "POST", f"/api/experiments/{exp}/run"))
    return 0


def cmd_status(args) -> int:
    print(json.dumps(pilot.call(pilot.api(), "GET", f"/api/experiments/{experiment(args.stage)}/status"),
                     ensure_ascii=False, indent=2))
    return 0


def cmd_gate_check(_args) -> int:
    experiment("gate")
    return pilot.cmd_gate_check(None)   # 상태 파일의 gate_experiment_id 를 읽음


def cmd_cost(args) -> int:
    experiment("gate")
    pilot.STAGES = {"main": {"reps": args.reps, "tasks": pilot.SPLITS["held"][1]}}   # 출력의 "본 실행" = held
    return pilot.cmd_cost(None)


def cmd_report(args) -> int:
    exp = experiment(args.stage)
    with pilot.connect() as conn:
        text = json.dumps({"experiment_id": exp, **gates.report_one(conn, exp)}, ensure_ascii=False, indent=2,
                          default=str)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "register", "create-gate", "gate-check"):
        sub.add_parser(name)
    sub.add_parser("check").set_defaults(fn=pilot.cmd_check)
    sub.add_parser("servers").add_argument("--image", required=True, help="이름@sha256:<digest> 만")
    for name in ("run", "status", "report"):
        p = sub.add_parser(name)
        p.add_argument("--stage", choices=list(STAGE_KEYS), required=True)
        if name == "report":
            p.add_argument("--out", type=Path)
    sub.add_parser("cost").add_argument("--reps", type=int, required=True)
    held = sub.add_parser("create-held")
    held.add_argument("--reps", type=int, required=True)
    held.add_argument("--budget", type=int, required=True, help="held 실험 예산(원)")
    held.add_argument("--detectable", required=True, help="③ 최소 판별 차이 우월,비열등 %%p")
    held.add_argument("--i-registered", action="store_true")
    args = parser.parse_args(argv)
    if pilot.PACK != PACK:   # 이미 바꿔 넣었으면(시험의 monkeypatch) 다시 안 바꿈
        configure()
    if args.cmd == "servers":
        return pilot.cmd_servers(args)
    fn = getattr(args, "fn", None) or globals()["cmd_" + args.cmd.replace("-", "_")]
    return fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
