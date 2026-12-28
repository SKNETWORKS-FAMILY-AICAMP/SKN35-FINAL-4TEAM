"""① 실패한 dev 풀이마다 "먼저 확인해 볼 곳"을 한 번 만들어 sa_trial_suspects 에 저장합니다. 실제 모델 비용이 듭니다.

이미 만든 풀이는 건너뜁니다. held 와 공개 제한 유형은 보내지 않습니다. 판정·통계는 바꾸지 않습니다.
backend 에서: .venv/Scripts/python.exe ../scripts/eng_make_suspects.py <채점 실행 번호> [--cap-krw 1000] [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
from types import SimpleNamespace

import eng_agent_runner as runner
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.grading.eng_pipeline import _load, load_trace, without_reasoning
from slotagent.orchestrator import suspects

PROVIDER, MODEL = "openai", "gpt-6.2-sol"
MAX_CALL_KRW = 100   # 한 건 최대 예상액. 남은 상한이 이보다 작으면 멈춤 (출력 6,000토큰 81원 + 입력)

TODO = """SELECT g.trial_id, g.trial_grade_id FROM sa_trial_grades g JOIN sa_trials t USING (trial_id) JOIN sa_tasks k USING (task_id)
            JOIN sa_templates tp USING (template_id)
           WHERE g.grading_run_id=%s AND g.success IS FALSE AND tp.split='dev' AND tp.code <> ALL(%s)
             AND NOT EXISTS (SELECT 1 FROM sa_templates h WHERE h.code=tp.code AND h.split='held')
             AND NOT EXISTS (SELECT 1 FROM sa_trial_suspects s WHERE s.trial_grade_id=g.trial_grade_id)
           ORDER BY g.trial_id"""


def todo(conn, grading_run_id: int) -> list[tuple[int, int]]:
    return conn.execute(TODO, (grading_run_id, sorted(TREAT_AS_HELD | PUBLIC_ONLY))).fetchall()


def make(conn, grading_run_id: int, client, *, cap_krw: float, price) -> tuple[int, float]:
    """(저장한 수, 쓴 돈). 한 건씩 바로 저장해 중간에 멈춰도 이어서 할 수 있습니다."""
    run = conn.cursor(row_factory=dict_row).execute(
        "SELECT * FROM sa_grading_runs WHERE grading_run_id=%s", (grading_run_id,)).fetchone()
    saved, spent = 0, 0.0
    for trial_id, trial_grade_id in todo(conn, grading_run_id):
        if spent + MAX_CALL_KRW > cap_krw:
            break
        trial, conditions = _load(conn, run, trial_id)
        trace, snapshot = without_reasoning(load_trace(conn, trial)), trial["config_snapshot"]
        task = {"prompt": trial["prompt"], "conditions": conditions, "confirmation": trial["confirmation"]}
        flow = SimpleNamespace(ROLES={"main": {"tools": True, "runtime": snapshot.get("runtime") or {}}})
        graded = runner.grade(task, trace, snapshot, flow)
        found = suspects.find(client, task, trace, graded, split="dev", provider=PROVIDER, model=MODEL, temperature=1, seed=1,
                              max_tokens=6000, max_api_retries=2, timeout_sec=180, price=price, reasoning_effort="medium")
        cost = found["reply"].cost_krw
        items = [{"span_seq": s["span"], "reason": s["reason"], "certain": s["certain"]} for s in found["suspects"]]
        conn.execute(
            """INSERT INTO sa_trial_suspects(trial_grade_id,source,model,prompt_hash,items,cost_krw)
               VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (trial_grade_id) DO NOTHING""",
            (trial_grade_id, found["source"], MODEL, hashlib.sha256(suspects.PROMPT.encode()).hexdigest(),
             Jsonb(items), cost))
        saved, spent = saved + 1, spent + float(cost)
    return saved, spent


def main(argv=None) -> int:
    import psycopg

    from slotagent.common.db import get_database_url
    from slotagent.common.llm import ProviderModel

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("grading_run_id", type=int)
    p.add_argument("--cap-krw", type=float, default=1000)
    p.add_argument("--dry-run", action="store_true", help="대상 수만 봄 (비용 없음)")
    args = p.parse_args(argv)
    with psycopg.connect(get_database_url(), autocommit=True) as conn:
        print("만들 풀이", len(todo(conn, args.grading_run_id)))
        if not args.dry_run:
            saved, spent = make(conn, args.grading_run_id, ProviderModel(), cap_krw=args.cap_krw,
                                price=runner.DEV_PRICES[(PROVIDER, MODEL)])
            print(f"저장 {saved}, 비용 {spent:.0f}원, 남은 풀이 {len(todo(conn, args.grading_run_id))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
