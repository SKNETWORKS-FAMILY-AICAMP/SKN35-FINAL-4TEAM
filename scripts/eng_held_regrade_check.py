"""[①] 저장된 채점 다시 읽기 대조 (읽기 전용, 판정기 새 호출 없음).

저장된 trace·조건·판정기 투표로 채점 실행 하나를 다시 계산해, 저장된 조건 결과와 시행 판정이 같은지 봅니다.
채점기를 바꿀 때 "기존 기록을 원래 규칙으로 다시 읽으면 같은 판정"(로드맵 1+2 기존 기록 보존)을 확인하는 기준선입니다.
투표가 없는 풀이를 만나면 판정기를 부르지 않고 그 풀이를 missing_vote 로 셉니다.

    cd backend; $env:PYTHONPATH="src"; uv run python ../scripts/eng_held_regrade_check.py --runs 7 8 9 10 11 12 --out <폴더>
12/13: 채점 7(600시행) 전부 same. 8~12 는 아직 안 돌림. 실험 하나 약 6분.
"""

import argparse
import csv
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import local

import psycopg
from psycopg.rows import dict_row

from slotagent.grading import eng_pipeline as ep
from slotagent.grading import pack_judge
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_policy import check_policy, policy_context
from slotagent.grading.pack_classify import classify


class NoNewVote(Exception):
    pass


class _Refuse:
    """저장된 투표가 없을 때만 불림. 새 판정기 호출·비용을 막습니다."""

    def chat(self, **_):
        raise NoNewVote


pack_judge.ProviderModel = _Refuse
_tls = local()


def _conn():
    if not hasattr(_tls, "conn"):
        _tls.conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
        _tls.conn.execute("SET default_transaction_read_only = on")
    return _tls.conn


def regrade(run: dict, trial_id: int, stored: dict) -> dict:
    conn = _conn()
    trial, conditions = ep._load(conn, run, trial_id)
    context = from_snapshot(trial["config_snapshot"], trial["confirmation"])
    prereg = conn.execute("SELECT prereg FROM sa_experiments WHERE experiment_id=%s",
                          (run["experiment_id"],)).fetchone()[0]
    policy = (prereg or {}).get("process_policy")
    trace = ep.load_trace(conn, trial)
    results = ep.check_conditions(conditions, trace, context)
    policy_results = check_policy(policy, trace, policy_ctx=policy_context(trial["config_snapshot"]), **context)
    saved = dict(conn.execute("SELECT answer_condition_id,passed FROM sa_condition_results "
                              "WHERE grading_run_id=%s AND trial_id=%s", (run["grading_run_id"], trial_id)).fetchall())
    # 저장은 판정 불가(None)를 빼고 했으므로 None 은 "저장 없음"과 같음
    cond_diff = [r.answer_condition_id for r in results if saved.get(r.answer_condition_id) != r.passed]
    item = ep.GradeItem(
        run["grading_run_id"], trial_id, trial["prompt"], trace, trial["run_outcome"], results,
        trial["template_scope"][trial["template_code"]] == "out_of_scope",
        any(r.kind == "forbidden" and r.passed is False for r in results),
        run["judge_model"], run["judge_settings"], policy_results, bool((policy or {}).get("gate", False)),
        ep.checks.requires_truth_judge(conditions),
        answer_tool=bool(trial["config_snapshot"]["runtime"].get("answer_tool")),
    )
    try:
        v = classify(conn, item)
    except NoNewVote:
        return {"trial_id": trial_id, "status": "missing_vote", "cond_diff": cond_diff}
    got = {"success": v.result_class == "correct", "result_class": v.result_class,
           "first_fail_type": v.first_fail_type, "fail_tags": sorted(v.fail_tags), "judge_status": v.judge_status}
    diff = [k for k in got if got[k] != stored[k]]
    return {"trial_id": trial_id, "status": "same" if not diff and not cond_diff else "diff",
            "fields": diff, "cond_diff": cond_diff, "stored": stored, "got": got}


def check_run(run_id: int, workers: int) -> list[dict]:
    conn = _conn()
    with conn.cursor(row_factory=dict_row) as cur:
        run = cur.execute("SELECT * FROM sa_grading_runs WHERE grading_run_id=%s", (run_id,)).fetchone()
        rows = cur.execute("SELECT trial_id,success,result_class,first_fail_type,fail_tags,judge_status FROM "
                           "sa_trial_grades WHERE grading_run_id=%s AND grade_status='graded' ORDER BY trial_id",
                           (run_id,)).fetchall()
    stored = {r["trial_id"]: {**r, "fail_tags": sorted(r["fail_tags"])} for r in rows}
    for s in stored.values():
        s.pop("trial_id")
    with ThreadPoolExecutor(workers) as pool:
        out = list(pool.map(lambda t: regrade(run, t, stored[t]), stored))
    for o in out:
        o["grading_run_id"] = run_id
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    every = []
    for run_id in a.runs:
        res = check_run(run_id, a.workers)
        every += res
        print(run_id, dict(Counter(r["status"] for r in res)), flush=True)
    with open(a.out / "regrade_diff.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["grading_run_id", "trial_id", "status", "fields", "cond_diff", "stored", "got"])
        for r in every:
            if r["status"] != "same":
                w.writerow([r["grading_run_id"], r["trial_id"], r["status"], r.get("fields"), r["cond_diff"],
                            r.get("stored"), r.get("got")])
    total = Counter(r["status"] for r in every)
    print("total", dict(total))
    sys.exit(0 if set(total) == {"same"} else 1)


if __name__ == "__main__":
    main()
