"""모델별 기술 관문 (①). 수정 가이드 태민 7절, 실험 탭 7.2.

모델만 다른 에이전트 버전을 모델마다 등록하고(도구 50개·지시문·실행 설정은 예비 실험과 같음), 후보 A·S 로
dev 30유형 × 첫 문항 1개 × 2회 = 모델당 120시행을 돌립니다. held 문항은 쓰지 않습니다.

실행 (backend 폴더에서, .env 의 DATABASE_URL·API 키, SLOTAGENT_USER_ID 설정 뒤):
  uv run python ../scripts/run_model_gates.py create --model anthropic:<모델> --model google:<모델> ...
  uv run python ../scripts/run_model_gates.py run --stage gate
  uv run python ../scripts/run_model_gates.py report --stage gate     # 채점 끝난 뒤
  uv run python ../scripts/run_model_gates.py check --stage gate      # 멈춤 기준(제외율·형식 오류), A/P(prompt_gate_id) 포함

본 실험(held, 사전 등록·잠금 뒤에만): 관문과 같은 에이전트 버전·후보 A·S 로 held 문항 전부를 만듭니다.
held 문항이 열람되었거나 한 번이라도 풀이가 만들어졌으면 거절합니다. 그래서 held 를 쓰는 실험(모델 4종, 프롬프트·E3)은
모두 만든 뒤에 시작(run)합니다. 하나라도 시작하면 뒤에 만드는 held 실험은 거절됩니다.
  uv run python ../scripts/run_model_gates.py held --reps 2 --budget <원> --model <모델> ... --i-registered
  uv run python ../scripts/run_model_gates.py run --stage held      # 시작 직전 held 열람·풀이를 다시 확인
  uv run python ../scripts/run_model_gates.py report --stage held

12/10 본 실험(held, 사전 등록 1절)에는 S′ 를 넣지 않음 → create 에 --s-prime 을 주지 않음. 아래는 다음 라운드용.
S′(dev 진단으로 만든 S 개선안, `make_s_prime_1209.py` 결과)는 모델 하나에만 보조 후보 SP 로 넣습니다:
  uv run python ../scripts/run_model_gates.py create --model openai:gpt-5.4-mini ... --s-prime <s_prime_1209.json> --s-prime-model gpt-5.4-mini
그 모델의 관문은 A·S·SP(dev 연기 확인), held 는 본 실험 A·S 와 따로 A 대 SP(탐색적 보조 비교, Holm 묶음 분리). SP 는 S 와 always_loaded 만 달라야 하고(도구 이름만),
등록한 뒤에는 상태 파일의 후보 ID 로만 씀 — held 를 만든 뒤 S′ 파일을 바꿔도 반영되지 않음.

모델 이름은 config_snapshot 의 model.name 이고, settings 에 price.<모델 이름> 이 있어야 실행됩니다.
상태 파일은 지금 폴더의 gate_state.json (GATE_STATE 로 바꿀 수 있음).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_pilot_1205 as pilot  # noqa: E402

STATE = Path(os.environ.get("GATE_STATE", "gate_state.json")).resolve()
REPS = 2
BUDGET_KRW = 10000   # 모델 하나 120시행. 비싼 모델이면 --budget 으로 올림
PROVIDERS = ("openai", "anthropic", "google", "deepseek")
KEYS = {"gate": "experiment_id", "held": "held_experiment_id"}   # --stage → 상태 파일의 Tool 비교 실험 칸
# 메인 모델 하나의 별도 실험 (기획서 1.3 7.1): 프롬프트 자리 A 대 P, E3 A/A(A 대 A2). 실험 이름 = "<모델>:<종류>"
EXTRA = {"gate": {"prompt": "prompt_gate_id"},
         "held": {"prompt": "held_prompt_id", "e3": "held_e3_id", "sp": "held_sp_id"}}


def state() -> dict:
    return pilot.read(STATE) if STATE.exists() else {}


def save(model: str, **values) -> None:
    data = state()
    data[model] = {**data.get(model, {}), **values}
    STATE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_model(text: str) -> dict:
    provider, _, name = text.partition(":")
    if provider not in PROVIDERS or not name:
        raise SystemExit(f"--model 은 provider:모델이름 (provider = {', '.join(PROVIDERS)}): {text}")
    return {"model_provider": provider, "model": name, "temperature": 1 if name in pilot.MODEL_RUNTIME else 0}


SP = "SP"   # S′ 라벨 (계약 라벨 규칙에 ′ 가 없음)
P, A2 = "P", "A2"   # 프롬프트 후보, E3 용 A 복제(같은 명세)
PAIRS = {"prompt": ["A", P], "e3": ["A", A2], "sp": ["A", SP]}


def prompt_component(path: Path) -> dict:
    """프롬프트 후보: 평가팩 지시문(instructions.txt) 원문 뒤에 덧붙인 것만 받음. ② 의 응답 규칙·업무 기준이
    A 와 똑같아야 결과 차이가 답 형식이 아니라 일하는 방식에서 나옴."""
    base = (pilot.PACK / "practice/instructions.txt").read_text(encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    if not text.startswith(base) or not text[len(base):].strip():
        raise SystemExit("프롬프트 후보는 instructions.txt 원문을 그대로 두고 뒤에 덧붙인 것이어야 합니다")
    return {"schema_version": 1, "kind": "prompt", "instructions": text}


def add_main_candidates(client, st: dict, prompt: dict, tag: str) -> dict:
    """P(프롬프트)·A2(A 와 같은 명세, E3 A/A) 등록. 둘 다 github 조회 자리에 붙임 (자리 정의는 ④ 와 확인 중)."""
    ids = {}
    for label, comp, name in ((P, prompt, "P (프롬프트 후보)"),
                              (A2, pilot.components(pilot.agent_spec())["A"], "A2 (E3: A 와 같은 구성)")):
        ids[label] = pilot.call(client, "POST", f"/api/slots/{st['slot_id']}/candidates",
                                {"label": label, "name": name, "component_spec": comp,
                                 "idempotency_key": f"{tag}-{st['agent_version_id']}-{label}"})["candidate_id"]
    return ids


def s_prime_component(path: Path) -> dict:
    """S′ 초안 검사: status draft, S 와 search.always_loaded 만 다르고 그 값은 S 도구 이름. 다른 내용이 섞이면 거절
    (dev 진단 결과 밖의 정보, 특히 held 에서 온 것이 후보 설정에 들어가지 않게)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") != "draft":
        raise SystemExit(f"S′ 초안이 아닙니다 (status {data.get('status')})")
    draft, s = data["draft"], pilot.components(pilot.agent_spec())["S"]
    def rest(c):
        return {**c, "search": {k: v for k, v in c["search"].items() if k != "always_loaded"}}
    loaded = draft["search"].get("always_loaded", [])
    if rest(draft) != rest(s) or not loaded or not set(loaded) <= {t["name"] for t in s["tools"]}:
        raise SystemExit("S′ 는 S 에서 search.always_loaded(S 도구 이름)만 달라야 합니다")
    return draft


def add_s_prime(client, st: dict, comp: dict, tag: str) -> int:
    out = pilot.call(client, "POST", f"/api/slots/{st['slot_id']}/candidates",
                     {"label": SP, "name": f"S′ (tool_search, always_loaded {len(comp['search']['always_loaded'])}개)",
                      "component_spec": comp, "idempotency_key": f"{tag}-{st['agent_version_id']}-{SP}"})
    return out["candidate_id"]


def labels(st: dict) -> list[str]:
    return ["A", "S", *[SP] * (SP in st["candidates"])]


def cmd_create(args) -> int:
    if bool(args.s_prime) != bool(args.s_prime_model):
        raise SystemExit("--s-prime 과 --s-prime-model 은 같이 씁니다")
    if args.s_prime_model and args.s_prime_model not in [parse_model(m)["model"] for m in args.model]:
        raise SystemExit("--s-prime-model 은 --model 중 하나여야 합니다")
    comp = s_prime_component(args.s_prime) if args.s_prime else None
    if bool(args.prompt) != bool(args.main_model):
        raise SystemExit("--prompt 와 --main-model 은 같이 씁니다")
    if args.main_model and args.main_model not in [parse_model(m)["model"] for m in args.model]:
        raise SystemExit("--main-model 은 --model 중 하나여야 합니다")
    prompt = prompt_component(args.prompt) if args.prompt else None
    client = pilot.api()
    with pilot.connect() as conn:
        missing = [m for m in args.model
                   if conn.execute("SELECT 1 FROM sa_settings WHERE key=%s",
                                   (f"price.{parse_model(m)['model']}",)).fetchone() is None]
    if missing:
        raise SystemExit(f"가격 시드가 없습니다: {missing}")
    for text in args.model:
        model = parse_model(text)
        name, st = model["model"], state().get(model["model"], {})
        tag = f"gate1205-{name}"
        if "agent_version_id" not in st:
            save(name, provider=model["model_provider"], round=args.round,
                 **pilot.register(client, model, tag, pilot.round_name(f"기술 관문 {name}", args.round)))
        st = state()[name]
        if name == args.s_prime_model and SP not in st["candidates"]:
            if "experiment_id" in st:
                raise SystemExit(f"{name}: 관문 실험이 이미 있어 SP 를 넣을 수 없습니다 (새 --round 로)")
            save(name, candidates={**st["candidates"], SP: add_s_prime(client, st, comp, tag)},
                 s_prime_sha256=hashlib.sha256(args.s_prime.read_bytes()).hexdigest())
            st = state()[name]
        if name == args.main_model and P not in st["candidates"]:
            save(name, candidates={**st["candidates"], **add_main_candidates(client, st, prompt, tag)},
                 prompt_sha256=hashlib.sha256(args.prompt.read_bytes()).hexdigest())
            st = state()[name]
        if P in st["candidates"] and "prompt_gate_id" not in st:   # 새 지시문 dev 연기 확인 (A 대 P)
            out = pilot.create(client, st, PAIRS["prompt"], tasks_per_type="first", reps=REPS, budget_krw=args.budget,
                               expected_tasks=pilot.STAGES["gate"]["tasks"], key=f"{tag}-prompt-{st['agent_version_id']}")
            save(name, prompt_gate_id=out["experiment_id"])
        if "experiment_id" not in st:
            out = pilot.create(client, st, labels(st), tasks_per_type="first", reps=REPS, budget_krw=args.budget,
                               expected_tasks=pilot.STAGES["gate"]["tasks"], key=f"{tag}-{st['agent_version_id']}")
            save(name, experiment_id=out["experiment_id"])
        print(name, state()[name])
    return 0


def experiments(stage: str) -> dict[str, int]:
    """상태 파일에서 그 단계 실험이 있는 모델 → 실험 ID."""
    out = {name: st[KEYS[stage]] for name, st in state().items() if KEYS[stage] in st}
    out.update({f"{name}:{kind}": st[key] for name, st in state().items()
                for kind, key in EXTRA[stage].items() if key in st})
    return out


def cmd_run(args) -> int:
    exps = experiments(args.stage)
    if not exps:
        raise SystemExit(f"{args.stage} 실험이 없습니다 (먼저 {'create' if args.stage == 'gate' else 'held'})")
    if args.stage == "held":
        with pilot.connect() as conn:
            pilot.check_held_before_run(conn, list(exps.values()))
    client = pilot.api()
    for name, exp in exps.items():
        print(name, pilot.call(client, "POST", f"/api/experiments/{exp}/run"))
    return 0


def report_one(conn, exp: int) -> dict:
    """모델 하나: 후보별 종료 사유, 도구 오류 span, 검색 기록, 풀이당 비용, 제출 누락, 판정기 형식 오류, 반복 일치율(실험의 reps 기준).
    횟수는 최종 유효 풀이(sa_effective_trials) 기준, 환경 오류로 다시 돈 실행은 reruns 에 따로."""
    outcomes = conn.execute(
        """SELECT ec.label, coalesce(t.outcome_reason, t.run_outcome), count(*)
             FROM sa_effective_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE ec.experiment_id=%s GROUP BY 1, 2 ORDER BY 1, 2""", (exp,)).fetchall()
    reruns = conn.execute(
        """SELECT ec.label, coalesce(t.outcome_reason, t.run_outcome), count(*)
             FROM sa_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE ec.experiment_id=%s AND t.status IN ('finished','error')
              AND t.trial_id NOT IN (SELECT trial_id FROM sa_effective_trials WHERE experiment_id=%s)
            GROUP BY 1, 2 ORDER BY 1, 2""", (exp, exp)).fetchall()
    tool_errors = conn.execute(
        """SELECT ec.label, count(s.span_id)
             FROM sa_effective_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             JOIN sa_spans s ON s.trial_id=t.trial_id AND s.attempt=t.attempt AND s.kind='tool' AND s.error IS NOT NULL
            WHERE ec.experiment_id=%s GROUP BY 1 ORDER BY 1""", (exp,)).fetchall()
    # [후보, 풀이당 비용(없으면 None), 비용 없는 실행 수] — 수가 0 이 아니면 비용은 덜 센 값
    cost = [[label, float(c) / n if c is not None else None, m]
            for label, n, c, _, _, m in pilot.cost_per_trial(conn, exp) if n]
    graded = {}
    run = conn.execute("SELECT max(grading_run_id) FROM sa_grading_runs WHERE experiment_id=%s "
                       "AND finished_at IS NOT NULL AND purpose IN ('initial','regrade')", (exp,)).fetchone()[0]
    if run is not None:
        bad, votes = pilot.judge_bad(conn, run)
        missing = conn.execute(
            """SELECT ec.label, count(*) FILTER (WHERE 'submission_missing' = ANY(g.fail_tags)), count(*)
                 FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
                 JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                WHERE g.grading_run_id=%s GROUP BY 1 ORDER BY 1""", (run,)).fetchall()
        graded = {"grading_run_id": run, "submission_missing": [list(r) for r in missing],
                  "judge_votes": votes, "judge_bad": bad, "judge_bad_rate": bad / votes if votes else 0.0}
    reps = conn.execute("SELECT reps FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
    agree = conn.execute(
        """WITH g AS (SELECT tg.trial_id, tg.success FROM sa_trial_grades tg
                       WHERE tg.grading_run_id=%s AND tg.grade_status='graded'),
                p AS (SELECT ec.label, t.task_id, count(*) AS n, bool_and(g.success) AS all_ok, bool_or(g.success) AS any_ok
                        FROM sa_effective_trials t JOIN g USING (trial_id)
                        JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                       WHERE t.experiment_id=%s GROUP BY 1, 2)
           SELECT label, count(*) FILTER (WHERE n=%s), count(*) FILTER (WHERE n=%s AND all_ok = any_ok)
             FROM p GROUP BY 1 ORDER BY 1""", (run, exp, reps, reps)).fetchall()
    return {"outcomes": [list(r) for r in outcomes], "reruns": [list(r) for r in reruns],
            "tool_error_spans": [list(r) for r in tool_errors],
            "search": [list(r) for r in pilot.search_record(conn, exp)],
            "cost_per_trial_krw": cost, "graded": graded,
            "rep_agreement": [[label, n, same, same / n if n else None] for label, n, same in agree]}


def cmd_held(args) -> int:
    if not args.i_registered:
        raise SystemExit("사전 등록·평가팩·후보 잠금이 끝났을 때만 --i-registered 로 부르세요 (held 는 한 번만 씀).")
    client, st = pilot.api(), state()
    for name in args.model:
        if name not in st:
            raise SystemExit(f"{name}: 기술 관문(create)부터")
        # Tool 비교 + (메인 모델이면) 프롬프트 자리·E3. 모두 만든 뒤에 run (held 는 run 때 한꺼번에 재검사)
        # SP 는 본 실험(A·S)에 안 넣음: 같이 넣으면 Holm 묶음이 커져 그 모델만 A 대 S 기준이 달라짐 → 따로 A 대 SP
        todo = [("", "held_experiment_id", ["A", "S"])]
        if SP in st[name]["candidates"]:
            todo.append(("sp-", EXTRA["held"]["sp"], PAIRS["sp"]))
        if P in st[name]["candidates"]:
            todo += [(f"{kind}-", EXTRA["held"][kind], PAIRS[kind]) for kind in ("prompt", "e3")]
        for prefix, key, pair in todo:
            if key in st[name]:
                print(name, key, "이미 있음:", st[name][key])
                continue
            out = pilot.create(client, st[name], pair, tasks_per_type="all", reps=args.reps,
                               budget_krw=args.budget, expected_tasks=pilot.SPLITS["held"][1], split="held",
                               key=f"held1205-{prefix}{name}-{st[name]['agent_version_id']}")
            save(name, **{key: out["experiment_id"]})
    return 0


def cmd_report(args) -> int:
    with pilot.connect() as conn:
        result = {name: {"experiment_id": exp, **report_one(conn, exp)} for name, exp in experiments(args.stage).items()}
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    return 0


def cmd_check(args) -> int:
    """관문 멈춤 기준(제외율 5%·판정기 형식 오류 3%)을 상태 파일의 실험마다 (모델 비교·`<모델>:prompt` 등).
    풀이·본 채점이 안 끝난 실험이 있으면 SystemExit. 하나라도 넘으면 1."""
    stop = False
    with pilot.connect() as conn:
        for name, exp in experiments(args.stage).items():
            g = pilot.gate_numbers(conn, exp)
            over = g["excluded_rate"] > 0.05 or g["judge_bad_rate"] > 0.03
            stop |= over
            print(f"{name} (실험 {exp}): 풀이 {g['trials']}, 제외 {g['env_error'] + g['undecidable']} "
                  f"→ {g['excluded_rate']:.1%} (기준 5%), 판정 표 {g['judge_votes']} 중 형식 오류 {g['judge_bad']} "
                  f"→ {g['judge_bad_rate']:.1%} (기준 3%) {'멈춤' if over else '통과'}")
    return 1 if stop else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    create = sub.add_parser("create")
    create.add_argument("--model", action="append", required=True, help="provider:모델이름 (여러 번)")
    create.add_argument("--budget", type=int, default=BUDGET_KRW, help="모델 하나 실험 예산(원)")
    create.add_argument("--round", type=int, default=1, help="관문을 새로 할 때 2, 3… (새 상태 파일과 함께). 1 은 복구")
    create.add_argument("--s-prime", type=Path, help="make_s_prime_1209.py 의 s_prime_1209.json")
    create.add_argument("--s-prime-model", help="SP 를 넣을 모델 이름 하나 (관문·held 모두)")
    create.add_argument("--prompt", type=Path, help="프롬프트 후보 지시문 파일 (instructions.txt 뒤에 덧붙인 것)")
    create.add_argument("--main-model", help="프롬프트 자리·E3 를 돌릴 메인 모델 이름 (기획서: gpt-5.4-mini)")
    sub.add_parser("run").add_argument("--stage", choices=KEYS, required=True)
    held = sub.add_parser("held")
    held.add_argument("--model", action="append", required=True, help="관문을 통과한 모델 이름 (여러 번)")
    held.add_argument("--reps", type=int, required=True)
    held.add_argument("--budget", type=int, required=True, help="모델 하나 실험 예산(원)")
    held.add_argument("--i-registered", action="store_true")
    report = sub.add_parser("report")
    report.add_argument("--stage", choices=KEYS, required=True)
    report.add_argument("--out", type=Path)
    sub.add_parser("check").add_argument("--stage", choices=KEYS, required=True)
    args = parser.parse_args(argv)
    return globals()["cmd_" + args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
