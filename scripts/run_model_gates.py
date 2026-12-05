"""모델별 기술 관문 (①). 수정 가이드 태민 7절, 실험 탭 7.2.

모델만 다른 에이전트 버전을 모델마다 등록하고(도구 50개·지시문·실행 설정은 예비 실험과 같음), 후보 A·S 로
dev 30유형 × 첫 문항 1개 × 2회 = 모델당 120시행을 돌립니다. held 문항은 쓰지 않습니다.

실행 (backend 폴더에서, .env 의 DATABASE_URL·API 키, SLOTAGENT_USER_ID 설정 뒤):
  uv run python ../scripts/run_model_gates.py create --model anthropic:<모델> --model google:<모델> ...
  uv run python ../scripts/run_model_gates.py run --stage gate
  uv run python ../scripts/run_model_gates.py report --stage gate     # 채점 끝난 뒤

본 실험(held, 사전 등록·잠금 뒤에만): 관문과 같은 에이전트 버전·후보 A·S 로 held 문항 전부를 만듭니다.
held 문항이 열람되었거나 한 번이라도 풀이가 만들어졌으면 거절합니다. 그래서 held 를 쓰는 실험(모델 4종, 프롬프트·E3)은
모두 만든 뒤에 시작(run)합니다. 하나라도 시작하면 뒤에 만드는 held 실험은 거절됩니다.
  uv run python ../scripts/run_model_gates.py held --reps 2 --budget <원> --model <모델> ... --i-registered
  uv run python ../scripts/run_model_gates.py run --stage held      # 시작 직전 held 열람·풀이를 다시 확인
  uv run python ../scripts/run_model_gates.py report --stage held

모델 이름은 config_snapshot 의 model.name 이고, settings 에 price.<모델 이름> 이 있어야 실행됩니다.
상태 파일은 지금 폴더의 gate_state.json (GATE_STATE 로 바꿀 수 있음).
"""

from __future__ import annotations

import argparse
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
KEYS = {"gate": "experiment_id", "held": "held_experiment_id"}   # --stage → 상태 파일의 실험 칸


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
    return {"model_provider": provider, "model": name, "temperature": 0}


def cmd_create(args) -> int:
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
        if "experiment_id" not in st:
            out = pilot.create(client, st, ["A", "S"], tasks_per_type="first", reps=REPS, budget_krw=args.budget,
                               expected_tasks=pilot.STAGES["gate"]["tasks"], key=f"{tag}-{st['agent_version_id']}")
            save(name, experiment_id=out["experiment_id"])
        print(name, state()[name])
    return 0


def experiments(stage: str) -> dict[str, int]:
    """상태 파일에서 그 단계 실험이 있는 모델 → 실험 ID."""
    return {name: st[KEYS[stage]] for name, st in state().items() if KEYS[stage] in st}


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
        if "held_experiment_id" in st[name]:
            print(name, "held 실험 이미 있음:", st[name]["held_experiment_id"])
            continue
        out = pilot.create(client, st[name], ["A", "S"], tasks_per_type="all", reps=args.reps,
                           budget_krw=args.budget, expected_tasks=None, split="held",
                           key=f"held1205-{name}-{st[name]['agent_version_id']}")
        save(name, held_experiment_id=out["experiment_id"])
    return 0


def cmd_report(args) -> int:
    with pilot.connect() as conn:
        result = {name: {"experiment_id": exp, **report_one(conn, exp)} for name, exp in experiments(args.stage).items()}
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    create = sub.add_parser("create")
    create.add_argument("--model", action="append", required=True, help="provider:모델이름 (여러 번)")
    create.add_argument("--budget", type=int, default=BUDGET_KRW, help="모델 하나 실험 예산(원)")
    create.add_argument("--round", type=int, default=1, help="관문을 새로 할 때 2, 3… (새 상태 파일과 함께). 1 은 복구")
    sub.add_parser("run").add_argument("--stage", choices=KEYS, required=True)
    held = sub.add_parser("held")
    held.add_argument("--model", action="append", required=True, help="관문을 통과한 모델 이름 (여러 번)")
    held.add_argument("--reps", type=int, required=True)
    held.add_argument("--budget", type=int, required=True, help="모델 하나 실험 예산(원)")
    held.add_argument("--i-registered", action="store_true")
    report = sub.add_parser("report")
    report.add_argument("--stage", choices=KEYS, required=True)
    report.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    return globals()["cmd_" + args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
