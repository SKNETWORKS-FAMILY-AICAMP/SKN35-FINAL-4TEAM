"""판정이 약속한 만큼 맞는지 확인하는 모의실험 (E2-1 합성 데이터). 모델 호출·DB 없음, 0원.

제품 코드(stats.analyze 의 bootstrap_pair·success_conclusion, stats.sample_size)를 그대로 부릅니다.
특정 실험에 맞춘 것이 아니라 유형 수·유형당 문항 수·성공률을 바꿔 가며 봅니다.

실행 (저장소 맨 위에서):
  cd backend; uv run python ../scripts/stats_calibration.py --sims 1000 --out ../docs/statistics/calibration_1222.json
  cd backend; uv run python ../scripts/stats_calibration.py --family --sims 1000 --out ../docs/statistics/calibration_family_1222.json

두 가지를 따로 봅니다.
  기본      비교 1건의 95% 구간이 맞는지 (여러 후보의 전체 오류율은 아님)
  --family  후보 2개가 같은 기준을 쓸 때, 비교마다 97.5% 구간으로 하나라도 틀릴 확률. 흔들림의 구조도 세 가지로 바꿔 봄
결과는 아래에 적은 조건에서만 확인한 것이라 모든 실험에 일반화하지 않습니다.

자료 만드는 법: 성공 여부 = 정규 잠재값이 문턱보다 큰지. 잠재값의 분산 1 을 아래처럼 나눕니다.
  유형 공통 0.2, 문항 공통 0.2 (두 후보가 같이 받음) / 유형 × 후보 0.06, 문항 × 후보 0.14 / 나머지 0.4 는 풀이마다 새로
읽는 법 (비교 1건, 95% 구간이라 한쪽 오판 목표는 2.5%):
  false_ni        실제로 마진(5%p)만큼 나쁜데 비열등이라고 한 비율
  false_superior  실제 차이가 0 인데 우월이라고 한 비율
  coverage        95% 구간이 실제 차이를 담은 비율 (구간을 낸 경우만)
  ni_power        실제 차이가 0 일 때 비열등을 입증한 비율, ni_power_planned = sample_size 가 미리 말한 확률
확증 최소 유형 수를 1 로 낮춘 값(raw)도 같이 적어, 최소 유형 수를 두기 전에 어땠는지 볼 수 있게 합니다.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import NormalDist

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/src"))

from slotagent.stats import analyze  # noqa: E402
from slotagent.stats.sample_size import sample_size  # noqa: E402

SHARED_TEMPLATE, SHARED_TASK, OWN_TEMPLATE, OWN_TASK = 0.2, 0.2, 0.06, 0.14
MARGIN, REPS, SEED = 5.0, 2, 20261222
GRID = list(product((5, 10, 20, 40), (1, 3, 5), (0.6, 0.9, 0.97)))   # 유형 수, 유형당 문항 수, 기준 성공률
PREREG = {"margin_pp": MARGIN, "alpha": 0.05, "test": "ni_then_sup"}


def make_pair(rng, templates: int, tasks: int, p_base: float, p_cand: float) -> analyze.PairData:
    n = templates * tasks
    rest = (1 - SHARED_TEMPLATE - SHARED_TASK - OWN_TEMPLATE - OWN_TASK) ** 0.5
    template = np.repeat(rng.normal(0, SHARED_TEMPLATE**0.5, templates), tasks)[:, None]
    task = rng.normal(0, SHARED_TASK**0.5, n)[:, None]

    def side(p):
        own = np.repeat(rng.normal(0, OWN_TEMPLATE**0.5, templates), tasks)[:, None] + rng.normal(0, OWN_TASK**0.5, n)[:, None]
        return (template + task + own + rng.normal(0, rest, (n, REPS)) < NormalDist().inv_cdf(p)).astype(float)

    ones = np.ones((n, REPS))
    return analyze.PairData(tuple(range(n)), tuple(np.repeat(range(templates), tasks).tolist()), side(p_base), side(p_cand),
                            ones, ones, ones, ones, ())


def one_cell(args) -> dict:
    index, (templates, tasks, p_base), sims, n_boot = args
    out = {"templates": templates, "tasks_per_template": tasks, "p_base": p_base}
    for diff in (-MARGIN / 100, 0.0):   # 마진만큼 나쁠 때, 같을 때
        rng = np.random.default_rng([SEED, index, int(diff != 0)])
        count = dict.fromkeys(("ni", "sup", "raw_ni", "raw_sup", "covered", "computed"), 0)
        inputs = []
        for sim in range(sims):
            boot = analyze.bootstrap_pair(make_pair(rng, templates, tasks, p_base, p_base + diff),
                                          seed=[SEED, index, sim], n_boot=n_boot)
            inputs.append(analyze.design_inputs(boot))
            for prefix, floor in (("", analyze.MIN_CONFIRMATORY_TEMPLATES), ("raw_", 1)):
                saved, analyze.MIN_CONFIRMATORY_TEMPLATES = analyze.MIN_CONFIRMATORY_TEMPLATES, floor
                code = analyze.success_conclusion(boot, prereg=PREREG, ci_level=0.95)["code"]
                analyze.MIN_CONFIRMATORY_TEMPLATES = saved
                count[prefix + "sup"] += code == "superior"
                count[prefix + "ni"] += code in ("superior", "noninferior", "noninferior_but_lower")
            if analyze.not_computable(boot) is None:
                ci = analyze._success_interval(boot, 0.95)
                count["computed"] += 1
                count["covered"] += ci.low <= diff + 1e-9 and ci.high >= diff - 1e-9
        coverage = round(count["covered"] / count["computed"], 3) if count["computed"] else None
        if diff:
            out |= {"false_ni": count["ni"] / sims, "raw_false_ni": count["raw_ni"] / sims, "coverage_worse": coverage}
        else:
            # 미리 말한 확률: 이 조건에서 잰 엇갈림·상관의 평균을 sample_size 에 넘긴 값
            mean = {k: float(np.mean([i[k] for i in inputs if k in i])) for k in ("discordance", "template_corr", "rep_corr")
                    if any(k in i for i in inputs)}
            if "template_corr" in mean and "rep_corr" in mean:
                mean["rep_corr"] = max(mean["rep_corr"], mean["template_corr"])
            plan = sample_size(MARGIN, 0.05, 0.8, p_base, tasks_per_template=tasks, reps=REPS,
                               available_templates=templates, **mean)
            out |= {"false_superior": count["sup"] / sims, "raw_false_superior": count["raw_sup"] / sims,
                    "coverage_equal": coverage, "ni_power": count["ni"] / sims,
                    "ni_power_planned": plan["power_if_equal"]}
    return out


# 잠재값 분산의 몫 (유형 공통, 문항 공통, 유형 × 후보, 문항 × 후보). 나머지는 풀이마다 새로
STRUCTURES = {"기본": (0.2, 0.2, 0.06, 0.14), "유형마다 후보 차이가 큼": (0.1, 0.1, 0.3, 0.1), "풀이마다 흔들림이 큼": (0.1, 0.1, 0.02, 0.08)}
FAMILY = list(product(STRUCTURES, ((40, 5), (15, 3))))


def make_family(rng, structure, templates: int, tasks: int, p_base: float, p_cand: float) -> list[analyze.PairData]:
    """기준 풀이를 함께 쓰는 후보 2개."""
    shared_t, shared_k, own_t, own_k = STRUCTURES[structure]
    n, ones = templates * tasks, np.ones((templates * tasks, REPS))
    common = np.repeat(rng.normal(0, shared_t**0.5, templates), tasks)[:, None] + rng.normal(0, shared_k**0.5, n)[:, None]

    def side(p):
        own = np.repeat(rng.normal(0, own_t**0.5, templates), tasks)[:, None] + rng.normal(0, own_k**0.5, n)[:, None]
        rest = rng.normal(0, (1 - shared_t - shared_k - own_t - own_k) ** 0.5, (n, REPS))
        return (common + own + rest < NormalDist().inv_cdf(p)).astype(float)

    base = side(p_base)
    return [analyze.PairData(tuple(range(n)), tuple(np.repeat(range(templates), tasks).tolist()), base, side(p_cand),
                             ones, ones, ones, ones, ()) for _ in range(2)]


def family_cell(args) -> dict:
    index, (structure, (templates, tasks)), sims, n_boot = args
    out = {"structure": structure, "templates": templates, "tasks_per_template": tasks, "p_base": 0.9}
    level = analyze.comparison_level(0.05, 2)
    for key, diff, wrong in (("any_false_superior", 0.0, ("superior",)),
                             ("any_false_ni", -MARGIN / 100, ("superior", "noninferior", "noninferior_but_lower"))):
        rng = np.random.default_rng([SEED, 1000 + index, int(diff != 0)])
        hits = 0
        for sim in range(sims):
            pairs = make_family(rng, structure, templates, tasks, 0.9, 0.9 + diff)
            codes = [analyze.success_conclusion(analyze.bootstrap_pair(pair, seed=[SEED, index, sim, i], n_boot=n_boot),
                                                prereg=PREREG, ci_level=level)["code"] for i, pair in enumerate(pairs)]
            hits += any(code in wrong for code in codes)
        out[key] = hits / sims
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sims", type=int, default=1000)
    parser.add_argument("--n-boot", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--family", action="store_true", help="후보 2개를 함께 볼 때 하나라도 틀릴 확률")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.family:
        with ProcessPoolExecutor(args.workers) as pool:
            rows = list(pool.map(family_cell, [(i, cell, args.sims, args.n_boot) for i, cell in enumerate(FAMILY)]))
        for r in rows:
            print(f"{r['structure']} · 유형 {r['templates']} × 문항 {r['tasks_per_template']}: "
                  f"하나라도 잘못된 우월 {r['any_false_superior']:.3f}, 하나라도 잘못된 비열등 {r['any_false_ni']:.3f}")
        return save(args, rows, 0.975)
    jobs = [(i, cell, args.sims, args.n_boot) for i, cell in enumerate(GRID)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one_cell, jobs))
    print(f"{'유형':>3} {'문항':>3} {'성공률':>5} | {'잘못된 비열등':>8} (하한 전) | {'잘못된 우월':>7} (하한 전) | 구간 포함률 | 비열등 확률 실제/예상")
    for r in rows:
        print(f"{r['templates']:>4} {r['tasks_per_template']:>4} {r['p_base']:>7} | {r['false_ni']:>10.3f} ({r['raw_false_ni']:.3f}) | "
              f"{r['false_superior']:>9.3f} ({r['raw_false_superior']:.3f}) | {r['coverage_worse']} {r['coverage_equal']} | "
              f"{r['ni_power']:.2f} / {r['ni_power_planned']}")
    save(args, rows, 0.95)


def save(args, rows: list[dict], ci_level: float) -> None:
    if args.out:
        args.out.write_text(json.dumps({"seed": SEED, "sims": args.sims, "n_boot": args.n_boot, "reps": REPS,
                                        "margin_pp": MARGIN, "ci_level": ci_level, "rows": rows}, ensure_ascii=False,
                                       indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
