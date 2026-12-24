"""① 멈춘 실험과 누적 비용 점검. DB 를 읽기만 합니다(읽기 전용 트랜잭션). 모델 호출 없음.

  uv run --project backend python scripts/eng_ops_check.py [--minutes 30]

보는 DB 는 DATABASE_URL(없으면 루트 .env)이고, 첫 줄에 주소를 찍습니다.
비용은 sa_cost_ledger 에 적힌 것만 더합니다. DB 밖에서 돌린 스크립트의 비용은 없습니다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from psycopg.rows import dict_row  # noqa: E402

from slotagent.common.db import connect  # noqa: E402
from slotagent.engine.advance import failed_jobs  # noqa: E402

NEEDS_PERSON, STALLED, WAITING, ACTIVE = "사람 확인 필요", "멈춤", "순서 대기", "진행 중"

# 진행 = 풀이 시작·끝, 모델 호출 비용 기록, 작업 완료. 임대 연장(updated_at)은 워커가 살아 있다는 뜻일 뿐이라 넣지 않습니다.
_EXPERIMENTS = """
WITH active AS (SELECT * FROM sa_experiments WHERE status IN ('locked','running')),
refs AS (
    SELECT experiment_id, 'trial_id' AS key, trial_id::text AS ref FROM sa_trials JOIN active USING (experiment_id)
    UNION ALL SELECT experiment_id, 'grading_run_id', grading_run_id::text FROM sa_grading_runs JOIN active USING (experiment_id)
    UNION ALL SELECT experiment_id, 'analysis_id', analysis_id::text FROM sa_analyses JOIN active USING (experiment_id)
), jobs AS (
    SELECT r.experiment_id,
           count(*) FILTER (WHERE j.status='queued' AND j.kind<>'runner_trial') AS queued,
           count(*) FILTER (WHERE j.status='queued' AND j.kind='runner_trial') AS runner_queued,
           count(*) FILTER (WHERE j.status='leased' AND j.lease_until>now()) AS leased,
           count(*) FILTER (WHERE j.status='leased' AND j.lease_until<=now()) AS expired,
           max(j.updated_at) FILTER (WHERE j.status='done') AS last_done
    FROM sa_jobs j JOIN refs r ON r.key = CASE WHEN j.kind IN ('run_trial','runner_trial') THEN 'trial_id'
                                               WHEN j.kind='report' THEN 'analysis_id' ELSE 'grading_run_id' END
                              AND r.ref = j.payload->>r.key
    GROUP BY r.experiment_id
), trials AS (
    SELECT experiment_id, count(*) AS total, count(*) FILTER (WHERE t.status NOT IN ('pending','running')) AS ended,
           greatest(max(started_at), max(finished_at)) AS last_trial
    FROM sa_trials t JOIN active USING (experiment_id) GROUP BY experiment_id
), costs AS (
    SELECT experiment_id, sum(cost_krw) AS cost, max(occurred_at) AS last_cost
    FROM sa_cost_ledger JOIN active USING (experiment_id) GROUP BY experiment_id
)
SELECT a.experiment_id, a.status, a.budget_krw, coalesce(c.cost,0) AS cost, coalesce(t.total,0) AS total, coalesce(t.ended,0) AS ended,
       coalesce(j.queued,0) AS queued, coalesce(j.runner_queued,0) AS runner_queued,
       coalesce(j.leased,0) AS leased, coalesce(j.expired,0) AS expired,
       (extract(epoch FROM now() - greatest(a.locked_at, t.last_trial, c.last_cost, j.last_done)) / 60)::float8 AS idle_min
FROM active a LEFT JOIN jobs j USING (experiment_id) LEFT JOIN trials t USING (experiment_id) LEFT JOIN costs c USING (experiment_id)
ORDER BY a.experiment_id
"""


def judge(row: dict, failed: list[dict], minutes: float, others_busy: bool) -> tuple[str, str]:
    """(상태, 이유). others_busy = 다른 실험의 작업을 잡고 있는 워커가 있음."""
    if failed:
        first = failed[0]
        return NEEDS_PERSON, f"실패 작업 {len(failed)}개 (작업 {first['job_id']} {first['kind']}: {first['last_error']})"
    if row["idle_min"] < minutes:
        return ACTIVE, ""
    if row["leased"]:
        return STALLED, f"워커가 작업 {row['leased']}개를 잡고 있지만 새 기록이 없음"
    if row["expired"]:
        return STALLED, f"임대가 끝난 작업 {row['expired']}개를 아무도 회수하지 않음 (워커가 꺼졌는지 확인)"
    if row["queued"]:
        return (WAITING, "워커가 다른 실험을 돌리는 중") if others_busy else (STALLED, "대기 작업을 가져가는 워커가 없음")
    if row["runner_queued"]:
        return STALLED, "고객 러너가 풀이를 가져가지 않음 (러너가 꺼졌는지 확인)"
    return STALLED, "안 끝났는데 남은 작업이 없음"


def collect(conn, minutes: float = 30) -> dict:
    cur = conn.cursor(row_factory=dict_row)
    rows = cur.execute(_EXPERIMENTS).fetchall()
    # 러너는 자기 에이전트의 풀이만 받으므로 플랫폼 작업의 순서와 상관없습니다.
    busy = cur.execute(
        "SELECT count(*) AS n FROM sa_jobs WHERE status='leased' AND lease_until>now() AND kind<>'runner_trial'").fetchone()["n"]
    for row in rows:
        row["state"], row["reason"] = judge(row, failed_jobs(conn, row["experiment_id"]), minutes, busy > 0)
    cost = cur.execute(
        """SELECT coalesce(sum(cost_krw),0) AS total,
                  coalesce(sum(cost_krw) FILTER (WHERE occurred_at > now() - interval '24 hours'),0) AS day FROM sa_cost_ledger"""
    ).fetchone()
    cost["models"] = cur.execute(
        """SELECT coalesce(model,'(모델 모름: 외부 에이전트 합계)') AS model, sum(cost_krw) AS cost
           FROM sa_cost_ledger GROUP BY model ORDER BY cost DESC, model""").fetchall()
    return {"experiments": rows, "cost": cost}


def show(result: dict, minutes: float) -> str:
    rows, cost = result["experiments"], result["cost"]
    bad = [r for r in rows if r["state"] in (NEEDS_PERSON, STALLED)]
    lines = [f"멈춘 실험 {len(bad)}개 / 안 끝난 실험 {len(rows)}개 (기준: {minutes:g}분 동안 새 기록 없음, 또는 실패 작업)"]
    for r in sorted(rows, key=lambda r: r not in bad):
        budget = "" if r["budget_krw"] is None else f" / 예산 {r['budget_krw']:,.0f}원"
        lines.append(f"  [{r['state']}] 실험 {r['experiment_id']} · 풀이 {r['ended']}/{r['total']} · {r['cost']:,.0f}원{budget}"
                     f" · 마지막 기록 {r['idle_min']:,.0f}분 전" + (f" · {r['reason']}" if r["reason"] else ""))
    lines.append(f"누적 비용 {cost['total']:,.0f}원 (최근 24시간 {cost['day']:,.0f}원)")
    lines += [f"  {m['model']}: {m['cost']:,.0f}원" for m in cost["models"]]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="멈춘 실험과 누적 비용 점검 (읽기 전용)")
    parser.add_argument("--minutes", type=float, default=30, help="새 기록이 이만큼 없으면 멈춤으로 봄 (기본 30)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    with connect() as conn:
        conn.read_only = True
        print(f"DB: {conn.info.host}/{conn.info.dbname}")
        print(show(collect(conn, args.minutes), args.minutes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
