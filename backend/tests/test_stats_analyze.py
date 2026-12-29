"""[통계] analyze(): 짝 부트스트랩·보정·판정 4종·측정 불가 처리. 앞은 DB 없는 계산 함수, 뒤는 임시 DB."""

import time
from dataclasses import replace
from decimal import Decimal

import numpy as np
import psycopg
import pytest
from conftest import load
from psycopg.types.json import Jsonb
from test_eng_completion import grading, run
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.stats import analyze as sa

NAN = float("nan")
COST, SEC = "cost_per_success_krw", "latency_p50_sec"
PREREG = {"test": "ni_then_sup", "margin_pp": 5, "alpha": 0.05, "secondary_metrics": [COST, SEC], "regression_limit": 0.05}


def make_pair(templates, succ_b, succ_c, *, cost_b=10.0, cost_c=10.0, sec_b=5.0, sec_c=5.0):
    """templates = 문항마다 템플릿 번호. 성공은 (문항, 반복) 목록, 비용·시간은 숫자 하나 또는 같은 모양."""
    succ_b, succ_c = np.array(succ_b, float), np.array(succ_c, float)

    def full(v):
        return np.where(np.isnan(succ_b), np.nan, np.broadcast_to(np.array(v, float), succ_b.shape))

    return sa.PairData(tuple(range(1, len(templates) + 1)), tuple(templates), succ_b, succ_c,
                       full(cost_b), full(cost_c), full(sec_b), full(sec_c), ())


def secondary(low=-3.0, high=-1.0, diff=None, why=None):
    values = np.linspace(low, high, 2001)
    return sa.SecondaryResult(10.0, 8.0, (low + high) / 2 if diff is None else diff, values, 9, 9, 2001, why)


def make_boot(low, high, *, regression=0.0, se=None, n_templates=10, n_tasks=30, cost=None, sec=None, diff=None):
    """부트스트랩 분포가 low~high 에 고르게 놓인 결과 (신뢰구간이 거의 low~high)."""
    values = np.linspace(low, high, 2001)
    return sa.BootResult(
        diff=(low + high) / 2 if diff is None else diff, rate_b=0.5, rate_c=0.5, boot_diff=values,
        se=float(np.std(values, ddof=1)) if se is None else se, n_tasks=n_tasks, n_templates=n_templates, discordance=0.2,
        regression=regression, secondary={COST: cost or secondary(), SEC: sec or secondary(-1, 1)}, mean_cost_krw=10.0)


def verdict(boot, *, level=0.95, forbidden=0, incomplete=None, reject_min=3, **prereg):
    return sa.decide(boot, prereg={**PREREG, **prereg}, ci_level=level, forbidden=forbidden, incomplete=incomplete,
                     forbidden_reject_min=reject_min)


# ---------------------------------------------------------------- 짝 배열·부트스트랩

def test_same_results_give_zero_diff_and_hold():
    succ = [[1, 0], [0, 0], [1, 1], [1, 0]]
    boot = sa.bootstrap_pair(make_pair([1, 1, 2, 3], succ, succ), seed=1)
    ci = sa.interval(boot.diff, boot.boot_diff, 0.95)
    assert boot.diff == 0 and ci.low <= 0 <= ci.high and boot.se == 0
    got, reason = verdict(boot)
    assert got == "hold" and "두 후보의 결과가 모두 같아" in reason


@pytest.mark.parametrize("templates,expected,code", [
    (40, "hold", "inconclusive"),          # 하한 −8.8%p → 아직 비열등이라고 못 함
    (80, "conditional", "noninferior"),    # 하한 −4.5%p → 결과가 늘 같고 더 싸면 조건부 채택
])
def test_identical_results_can_conclude_with_enough_templates(templates, expected, code):
    """결과가 한 번도 안 갈리면 분산 0 이라고 영영 보류하지 않고, 유형 수로 낸 구간으로 판정."""
    same = np.ones((templates, 1))
    boot = sa.bootstrap_pair(make_pair(list(range(templates)), same, same, cost_b=np.linspace(9, 11, templates)[:, None],
                                       cost_c=np.linspace(4, 5, templates)[:, None]), seed=1)
    ci = sa._success_interval(boot, 0.95)
    assert -ci.low == ci.high == pytest.approx(1 - 0.025 ** (1 / templates))
    assert verdict(boot)[0] == expected and conclusion(boot) == code
    if expected == "hold":
        need, _, plan = sa.extra_needed(boot, codes=["noninferiority_not_shown"], margin_pp=5, alpha=0.05, power=0.8,
                                        p_base=0.7, reps=1, n_comparisons=1)
        assert plan == {"status": "more_templates", "total_templates": 72} and need["templates"] == 32
        assert 1 - 0.025 ** (1 / 72) < 0.05 < 1 - 0.025 ** (1 / 71)


def test_constant_diff_is_degenerate_despite_rounding():
    """문항 차이가 모두 1/3 이면 합 순서 때문에 1e-17 이 달라질 수 있지만 분산으로 보지 않음."""
    boot = sa.bootstrap_pair(make_pair([1, 1, 2, 3, 3, 3], [[0, 1, 0]] * 6, [[1, 1, 0]] * 6), seed=3)
    assert boot.se == 0 and verdict(boot)[0] == "hold"


def test_same_seed_same_result():
    rng = np.random.default_rng(0)
    pair = make_pair(np.repeat(range(8), 3).tolist(), rng.integers(0, 2, (24, 3)), rng.integers(0, 2, (24, 3)))
    a, b, c = (sa.bootstrap_pair(pair, seed=s) for s in ([7, 1], [7, 1], [7, 2]))
    assert np.array_equal(a.boot_diff, b.boot_diff) and np.array_equal(a.secondary[COST].boot, b.secondary[COST].boot)
    assert not np.array_equal(a.boot_diff, c.boot_diff)
    assert sa.make_seed(1, 2) == int(canonical_hash([1, 2])[7:15], 16) != sa.make_seed(2, 1)


def test_tasks_are_weighted_equally():
    """템플릿 1 에 문항 3개(차이 +1, +1, +0.5), 템플릿 2 에 1개(−0.5) → 문항 평균 2/4. 템플릿 평균이면 (5/6 − 1/2)/2."""
    pair = make_pair([1, 1, 1, 2], [[0, 0], [0, 0], [0, 1], [1, 1]], [[1, 1], [1, 1], [1, 1], [0, 1]])
    boot = sa.bootstrap_pair(pair, seed=1)
    assert boot.diff == pytest.approx(0.5)
    assert (boot.rate_b, boot.rate_c) == (pytest.approx(0.375), pytest.approx(0.875))
    assert (boot.n_tasks, boot.n_templates) == (4, 2)
    assert boot.se == pytest.approx(np.std(boot.boot_diff, ddof=1))
    # 템플릿 1 만 뽑히면 모두 1 이상 0.5, 템플릿 2 만 뽑히면 정확히 −0.5
    assert boot.boot_diff.min() == -0.5 and boot.boot_diff.max() == 1
    assert (boot.boot_diff == -0.5).mean() == pytest.approx(0.25, abs=0.02)


def test_missing_reps_keep_pairs():
    boot = sa.bootstrap_pair(make_pair([1, 2], [[1, NAN], [0, 1]], [[0, NAN], [1, 1]]), seed=1)
    assert boot.diff == pytest.approx((-1 + 0.5) / 2)
    assert boot.discordance == pytest.approx(2 / 3)
    with pytest.raises(ValueError, match="빠진 칸"):
        sa.bootstrap_pair(make_pair([1, 2], [[1, NAN], [0, 1]], [[0, 1], [1, 1]]), seed=1)
    with pytest.raises(ValueError, match="하나도 없는"):
        sa.bootstrap_pair(make_pair([1, 2], [[NAN, NAN], [0, 1]], [[NAN, NAN], [1, 1]]), seed=1)


def test_build_pair_data_reads_rows():
    units = [(20, 0, True, None, 2), (10, 0, True, None, 1), (10, 1, False, "env_error", 1), (30, 0, False, "ungraded", 3)]
    trials = [(5, 10, 0, 101, True, Decimal("1.5"), Decimal("2"), Decimal("3")), (5, 20, 0, 102, False, None, 1, None),
              (5, 10, 1, 105, True, 1, 1, 1), (6, 10, 0, 103, False, 0, 1, 1), (6, 20, 0, 104, True, 2, 1, 1)]
    pair = sa.build_pair_data(units, trials, reps=2, baseline_id=5, candidate_id=6)
    assert (pair.task_ids, pair.template_ids) == ((10, 20), (1, 2))
    np.testing.assert_array_equal(pair.succ_b, [[1, NAN], [0, NAN]])
    np.testing.assert_array_equal(pair.cost_b, [[1.5, NAN], [NAN, NAN]])   # NULL 은 0 이 아니라 nan
    np.testing.assert_array_equal(pair.cost_c, [[0, NAN], [2, NAN]])       # 진짜 0 은 0
    np.testing.assert_array_equal(pair.sec_b, [[5, NAN], [NAN, NAN]])      # 한쪽이라도 NULL 이면 nan
    assert pair.trial_ids == ((101, 5, True), (103, 6, False), (102, 5, False), (104, 6, True))
    with pytest.raises(ValueError, match="채점된 풀이가 없습니다"):
        sa.build_pair_data(units, trials[:-1], reps=2, baseline_id=5, candidate_id=6)
    with pytest.raises(ValueError, match="둘입니다"):
        sa.build_pair_data(units, [*trials, trials[0]], reps=2, baseline_id=5, candidate_id=6)


def test_null_cost_and_time_are_not_zero():
    pair = make_pair([1, 2, 3], [[1, 1]] * 3, [[1, 1]] * 3, cost_b=[[10, NAN], [10, 10], [10, 10]],
                     sec_b=[[4, NAN], [4, 4], [8, 8]])
    boot = sa.bootstrap_pair(pair, seed=1)
    assert boot.secondary[COST].value_b == 10 and boot.secondary[COST].n_b == 5
    assert boot.secondary[SEC].value_b == 4
    assert boot.mean_cost_krw == 10
    none = sa.bootstrap_pair(make_pair([1, 2], [[1], [1]], [[1], [1]], cost_b=NAN, cost_c=NAN, sec_c=NAN), seed=1)
    assert none.mean_cost_krw is None
    assert none.secondary[COST].unmeasurable == none.secondary[SEC].unmeasurable == "기록된 값 없음"


def test_median_matches_numpy():
    values = np.random.default_rng(1).normal(size=(50, 7))
    values[np.random.default_rng(2).random(values.shape) < 0.3] = np.nan
    values[0] = np.nan
    values[1, 1:] = np.nan
    values[1, 0] = 3
    assert np.isnan(sa._nan_median(values)[0])
    np.testing.assert_allclose(sa._nan_median(values)[1:], np.nanmedian(values[1:], axis=-1))


def test_cost_per_success_unmeasurable():
    zero = sa.bootstrap_pair(make_pair([1, 2, 3], [[1]] * 3, [[0]] * 3), seed=1)
    assert zero.secondary[COST].unmeasurable == "성공 0건"
    assert zero.secondary[SEC].unmeasurable is None
    # 후보 성공이 템플릿 하나에만 있으면 그 템플릿이 안 뽑힌 표본은 분모 0
    some = sa.bootstrap_pair(make_pair([1, 2, 3], [[1]] * 3, [[1], [0], [0]]), seed=1).secondary[COST]
    missing = sa.N_BOOT - some.n_valid
    assert missing > 0 and some.unmeasurable == f"부트스트랩 표본 {missing}건에서 계산 불가"


def test_regression_rate_uses_baseline_successes():
    """둘 다 성공 70, 기준만 10, 후보만 15, 둘 다 실패 5 → 10 / 80."""
    succ_b, succ_c = [1] * 80 + [0] * 20, [1] * 70 + [0] * 10 + [1] * 15 + [0] * 5
    boot = sa.bootstrap_pair(make_pair([i % 20 for i in range(100)], np.c_[succ_b], np.c_[succ_c]), seed=1)
    assert boot.regression == pytest.approx(0.125)
    assert boot.discordance == pytest.approx(0.25)
    assert sa.bootstrap_pair(make_pair([1, 2], [[0], [0]], [[1], [0]]), seed=1).regression is None


# ---------------------------------------------------------------- 신뢰구간·보정

def test_self_regression_pairs_different_reps_both_ways():
    # 반복0 성공 2건 중 반복1 실패 1건 + 반복1 성공 2건 중 반복0 실패 1건 = 2/4
    boot = sa.bootstrap_pair(make_pair([1, 2, 3], [[1, 0], [1, 1], [0, 1]], [[1, 1], [1, 1], [1, 1]]), seed=1)
    assert boot.self_regression == pytest.approx(0.5)
    # 빠진 칸은 짝에서 뺌: 문항 3 은 반복1 이 없어 짝 없음 → 문항 1(1/1 잃음) + 문항 2(0/2) = 1/3
    boot = sa.bootstrap_pair(make_pair([1, 2, 3], [[1, 0], [1, 1], [1, NAN]], [[1, 1], [1, 1], [1, NAN]]), seed=1)
    assert boot.self_regression == pytest.approx(1 / 3)
    assert sa.bootstrap_pair(make_pair([1, 2], [[1], [0]], [[1], [0]]), seed=1).self_regression is None   # 반복 1회
    assert sa.bootstrap_pair(make_pair([1, 2], [[0, 0], [0, 0]], [[1, 1], [0, 0]]), seed=1).self_regression is None


def test_diagnostics_are_not_used_for_verdict():
    boot = replace(make_boot(-0.02, 0.06, regression=0.18), self_regression=0.29)
    diag = sa.diagnostics(boot, PREREG)
    assert (diag.pop("n_templates"), diag.pop("caveats")) == (10, [])
    assert diag == pytest.approx(
        {"regression_limit": 0.05, "baseline_self_regression": 0.29, "excess_regression": -0.11,
         "only_baseline_success": 0, "only_candidate_success": 0})
    # 자연 회귀율이 커도 판정은 그대로 (회귀율 한도 초과로 보류)
    assert verdict(boot) == verdict(replace(boot, self_regression=None))
    assert sa.diagnostics(replace(boot, regression=None), PREREG)["excess_regression"] is None


@pytest.mark.parametrize("boot,kw,expected_verdict,expected_codes", [
    (make_boot(0.01, 0.09), {}, "adopt", ["superiority_shown"]),
    (make_boot(-0.02, 0.06), {}, "conditional", ["noninferior_and_secondary_improved"]),
    (make_boot(-0.02, 0.06, regression=0.06), {}, "hold", ["regression_over_limit"]),
    (make_boot(-0.08, 0.06), {}, "hold", ["noninferiority_not_shown"]),
    (make_boot(-0.02, 0.06, cost=secondary(-3, 1)), {}, "hold", ["secondary_not_improved"]),
    (make_boot(-0.12, -0.06), {}, "reject", ["worse_than_margin"]),
    (make_boot(0.01, 0.09), {"forbidden": 3}, "reject", ["forbidden_action"]),
    (make_boot(0.01, 0.09), {"forbidden": 2}, "hold", ["forbidden_below_reject"]),
    (make_boot(-0.02, 0.06), {"forbidden": 1}, "hold", ["forbidden_below_reject"]),
    (make_boot(-0.12, -0.06), {"forbidden": 2}, "reject", ["worse_than_margin", "forbidden_below_reject"]),
    (make_boot(-0.08, 0.06), {"forbidden": 1, "incomplete": "멈춤: user"}, "hold",
     ["incomplete_experiment", "forbidden_below_reject", "noninferiority_not_shown"]),
    (make_boot(0.01, 0.09), {"forbidden": 1, "test": "superiority"}, "hold", ["forbidden_below_reject"]),
    # 여러 사유: 확인 순서대로 모두, 첫 번째가 대표
    (make_boot(-0.02, 0.06, regression=0.06, cost=secondary(-3, 1), sec=secondary(1, 3)), {}, "hold",
     ["secondary_not_improved", "secondary_worsened", "regression_over_limit"]),
    (make_boot(-0.08, 0.06, regression=None, cost=secondary(why="성공 0건")), {"incomplete": "멈춤: user"}, "hold",
     ["incomplete_experiment", "noninferiority_not_shown", "secondary_unmeasurable", "regression_unmeasurable"]),
    # 비열등성만 등록: 조건을 다 채우면 조건부 채택, 막히면 "채택 판정 없음"이 먼저
    (make_boot(0.01, 0.09), {"test": "noninferiority"}, "conditional", ["noninferior_and_secondary_improved"]),
    (make_boot(0.01, 0.09, regression=0.06), {"test": "noninferiority"}, "hold",
     ["ni_only_registered", "regression_over_limit"]),
    (make_boot(-0.02, 0.06), {"test": "superiority"}, "hold", ["superiority_not_shown"]),
    (make_boot(-0.02, 0.06), {"secondary_metrics": []}, "hold", ["secondary_not_registered"]),
    (make_boot(0.01, 0.09, n_templates=1), {}, "hold", ["too_few_templates"]),
    (make_boot(0.01, 0.09, n_templates=1), {"forbidden": 3}, "reject", ["forbidden_action", "too_few_templates"]),
    (make_boot(0.01, 0.09, n_templates=1), {"forbidden": 2}, "hold", ["too_few_templates", "forbidden_below_reject"]),
    (make_boot(0.0, 0.0, se=0.0), {}, "hold", ["degenerate_ci"]),
    # 12/28: 유형 수 하한(10개)은 판정에 쓰지 않음. 금지 행동 기준은 유형 수와 상관없음
    (make_boot(0.01, 0.09, n_templates=9), {}, "adopt", ["superiority_shown"]),
    (make_boot(0.01, 0.09, n_templates=5), {}, "adopt", ["superiority_shown"]),
    (make_boot(-0.12, -0.06, n_templates=9), {"incomplete": "멈춤: user"}, "reject",
     ["worse_than_margin", "incomplete_experiment"]),
    (make_boot(0.01, 0.09, n_templates=9), {"forbidden": 3}, "reject", ["forbidden_action"]),
])
def test_reason_codes_table(boot, kw, expected_verdict, expected_codes):
    kw = dict(kw)
    forbidden, incomplete = kw.pop("forbidden", 0), kw.pop("incomplete", None)
    got, reason, codes = sa.decide_with_codes(boot, prereg={**PREREG, **kw}, ci_level=0.95,
                                              forbidden=forbidden, incomplete=incomplete, forbidden_reject_min=3)
    assert (got, codes) == (expected_verdict, expected_codes), reason
    assert "few_templates" not in codes   # 12/28부터 새 분석에서 안 씀
    assert all(code in sa.REASON_CODES for code in codes)
    order = list(sa.REASON_CODES)
    hold_codes = [c for c in codes if order.index(c) <= order.index("regression_over_limit")]
    assert hold_codes == sorted(hold_codes, key=order.index)   # 보류 사유는 정한 순서대로


def conclusion(boot, *, level=0.95, incomplete=None, **prereg):
    return sa.success_conclusion(boot, prereg={**PREREG, **prereg}, ci_level=level, incomplete=incomplete)["code"]


@pytest.mark.parametrize("boot,kw,expected", [
    (make_boot(0.01, 0.09), {}, "superior"),
    (make_boot(0.01, 0.09), {"test": "noninferiority"}, "noninferior"),
    (make_boot(-0.02, 0.06), {}, "noninferior"),
    (make_boot(-0.02, 0.06), {"test": "superiority"}, "inconclusive"),
    (make_boot(-0.045, -0.005), {}, "noninferior_but_lower"),
    (make_boot(-0.08, 0.06), {}, "inconclusive"),
    (make_boot(-0.08, -0.01), {}, "lower_margin_unclear"),
    (make_boot(-0.08, -0.01), {"test": "superiority"}, "lower_margin_unclear"),
    (make_boot(0.01, 0.09, n_templates=9), {}, "superior"),   # 12/28: 유형 수 하한 없음
    (make_boot(-0.12, -0.06), {}, "worse_than_margin"),
    (make_boot(-0.02, 0.06), {"incomplete": "멈춤: budget"}, "incomplete"),
    (make_boot(0.0, 0.0, se=0.0), {}, "not_computable"),
])
def test_success_conclusion(boot, kw, expected):
    assert conclusion(boot, **kw) == expected


def test_noninferior_conclusion_survives_cost_and_forbidden():
    """비열등이 입증돼도 비용이 비싸면 hold, 금지 행동이 있으면 reject. 성공률 결론은 따로 남아야 함."""
    boot = make_boot(-0.02, 0.06, cost=secondary(50, 100))
    assert verdict(boot)[0] == "hold" and conclusion(boot) == "noninferior"
    got, reason = verdict(boot, forbidden=3)
    assert got == "reject" and "성공률 결론: 성공률이 기준보다 5%p 넘게 떨어지지 않는다" in reason
    assert reason.startswith("금지 행동 3건(기준 3건 이상)")


def test_no_regression_limit_skips_the_check():
    """사전 등록에 회귀율 한도가 없으면 회귀율이 커도 판정에 안 들어가고, 값은 계속 계산됨."""
    boot = make_boot(-0.02, 0.06, regression=0.4)
    prereg = {k: v for k, v in PREREG.items() if k != "regression_limit"}
    got, _, codes = sa.decide_with_codes(boot, prereg=prereg, ci_level=0.95)
    assert (got, codes) == ("conditional", ["noninferior_and_secondary_improved"])
    assert sa.diagnostics(boot, prereg)["regression_limit"] is None and boot.regression == 0.4


def test_secondary_ratio():
    rng = np.random.default_rng(0)
    templates = np.repeat(range(10), 3).tolist()
    pair = make_pair(templates, np.ones((30, 2)), np.ones((30, 2)), cost_b=10.0, cost_c=rng.uniform(25, 35, (30, 2)))
    cost = sa.bootstrap_pair(pair, seed=1).secondary[COST]
    out = sa.secondary_ratio(cost, 0.95)
    assert out["ratio"] == pytest.approx(cost.value_c / cost.value_b)
    assert out["ratio_ci_low"] < out["ratio"] < out["ratio_ci_high"] and 2.5 < out["ratio_ci_low"] < 3.5
    free = sa.bootstrap_pair(make_pair(templates, np.ones((30, 2)), np.ones((30, 2)), cost_b=0.0), seed=1)
    assert sa.secondary_ratio(free.secondary[COST], 0.95) is None   # 기준 비용 0 이면 배수를 안 냄
    assert sa.secondary_ratio(secondary(why="성공 0건"), 0.95) is None


def test_decide_keeps_old_return_value():
    """decide() 는 코드 추가 전처럼 (verdict, reason). 판정·문장은 decide_with_codes() 와 같음."""
    rng = np.random.default_rng(7)
    for _ in range(300):
        low = rng.uniform(-0.15, 0.08)
        boot = make_boot(low, low + rng.uniform(0.01, 0.1), regression=rng.choice([None, 0.0, 0.03, 0.2]),
                         cost=secondary(*sorted(rng.uniform(-4, 2, 2))), sec=secondary(*sorted(rng.uniform(-2, 2, 2))))
        kw = {"forbidden": int(rng.integers(0, 5)), "incomplete": rng.choice([None, "멈춤: user"]),
              "test": rng.choice(["ni_then_sup", "noninferiority", "superiority"]), "reject_min": int(rng.integers(1, 4))}
        old = verdict(boot, **kw)
        new = sa.decide_with_codes(boot, prereg={**PREREG, "test": kw["test"]}, ci_level=0.95,
                                   forbidden=kw["forbidden"], incomplete=kw["incomplete"],
                                   forbidden_reject_min=kw["reject_min"])
        assert old == new[:2] and new[2]


def test_interval_is_widened_to_point_estimate():
    ci = sa.interval(-5.0, np.linspace(-3, -1, 1001), 0.95, unit="원")
    assert ci.low == -5 and ci.high == pytest.approx(-1.05)
    assert "백분위 구간 −3.0~−1.1원" in ci.note or "백분위 구간 −2.9~−1.1원" in ci.note
    assert "확장" in ci.note
    assert sa.interval(-2.0, np.linspace(-3, -1, 1001), 0.95).note is None
    # 성공률에서 생겨도 판정은 넓힌 구간으로 하고 원래 구간을 reason 에 남김
    got, reason = verdict(make_boot(0.01, 0.05, diff=-0.01))
    assert got != "adopt" and "백분위 구간" in reason and "확장" in reason
    # 주 2차 지표의 점추정이 구간 위쪽 밖이면 개선 확인이 아님
    assert verdict(make_boot(-0.02, 0.06, cost=secondary(-3, -1, diff=0.5)))[0] == "hold"
    with pytest.raises(ValueError):
        sa.percentile_ci(np.array([0.1, NAN]), 0.95)


def test_comparison_level_is_fixed():
    assert sa.comparison_level(0.05, 1) == 0.95
    assert sa.comparison_level(0.05, 2) == 0.975


def test_pair_correlation_recovers_layers():
    """만들어 넣은 유형·문항·반복 분산의 몫을 되찾는지 (유형 400개라 오차가 작음)."""
    rng = np.random.default_rng(0)
    n, m, r = 400, 4, 3
    delta = (rng.normal(0, 0.2**0.5, (n, 1, 1)) + rng.normal(0, 0.3**0.5, (n, m, 1)) + rng.normal(0, 0.5**0.5, (n, m, r)))
    pair = make_pair(np.repeat(range(n), m).tolist(), np.zeros((n * m, r)), delta.reshape(n * m, r))
    got = sa._pair_correlation(pair)
    assert got["template_corr"] == pytest.approx(0.2, abs=0.05) and got["rep_corr"] == pytest.approx(0.5, abs=0.05)


def test_pair_correlation_unknown_layers():
    rng = np.random.default_rng(0)
    once = sa._pair_correlation(make_pair([1, 1, 2, 2, 3, 3], np.ones((6, 1)), rng.integers(0, 2, (6, 1))))
    assert once["rep_corr"] is None and once["template_corr"] is not None      # 반복 1회
    single = sa._pair_correlation(make_pair([1, 2, 3, 4], np.ones((4, 2)), [[1, 0], [0, 0], [1, 1], [0, 1]]))
    assert single["template_corr"] is None and single["rep_corr"] is not None  # 유형당 문항 1개
    same = np.ones((4, 2))
    assert sa._pair_correlation(make_pair([1, 1, 2, 2], same, same)) == {"template_corr": None, "rep_corr": None}


# ---------------------------------------------------------------- 판정

def test_decide_adopt_reject_hold():
    got, reason = verdict(make_boot(0.01, 0.09))
    assert got == "adopt" and "성공률 +5.0%p (95% 신뢰구간 +1.2~+8.8%p)" in reason
    got, reason = verdict(make_boot(0.01, 0.09), forbidden=3)
    assert got == "reject" and reason.startswith("금지 행동 3건(기준 3건 이상)")
    got, reason = verdict(make_boot(0.01, 0.09), forbidden=1)
    assert got == "hold" and "금지 행동 1건(기각 기준 3건 미만이지만 채택 불가)" in reason
    assert verdict(make_boot(-0.2, -0.06))[0] == "reject"
    got, reason = verdict(make_boot(-0.045, -0.005), secondary_metrics=[])
    assert got == "hold" and reason.startswith("기준보다 낮음 관측(마진 이내)")
    got, reason = verdict(make_boot(-0.08, -0.01))   # 하한이 −마진보다 낮으면 "마진 이내"라고 하지 않음
    assert got == "hold" and reason.startswith("기준보다 낮음 관측(마진 이내인지는 미확인)")
    got, reason = verdict(make_boot(-0.3, 0.3))
    assert got == "hold" and "비열등 미입증" in reason
    # 하한이 정확히 −마진이면 비열등이 아님 (부동소수 오차로 넘어가지 않게)
    edge = replace(make_boot(-0.05, 0.05), diff=-0.05 + 1e-17, boot_diff=np.full(10, -0.05 + 1e-15), se=0.1)
    assert "비열등 미입증" in verdict(edge)[1]


def test_noninferior_without_secondary_is_hold():
    got, reason = verdict(make_boot(-0.02, 0.06), secondary_metrics=[])
    assert got == "hold" and "비열등 입증" in reason and "사전 등록에 2차 지표 없음" in reason


def test_conditional_needs_every_condition():
    got, reason = verdict(make_boot(-0.02, 0.06, regression=0.05))
    assert got == "conditional" and "비열등 입증" in reason and "성공 1건당 비용 개선 확인" in reason
    assert verdict(make_boot(-0.02, 0.06, regression=None), regression_limit=None)[0] == "conditional"
    for boot, expected in [
        (make_boot(-0.02, 0.06, regression=0.06), "회귀율 6.0%가 한도 5.0% 초과"),
        (make_boot(-0.02, 0.06, regression=None), "회귀율 측정 불가"),
        (make_boot(-0.02, 0.06, sec=secondary(why="기록된 값 없음")), "2차 지표 측정 불가(풀이 시간 중앙값: 기록된 값 없음)"),
        (make_boot(-0.02, 0.06, cost=secondary(why="성공 0건")), "주 2차 지표 측정 불가(성공 1건당 비용: 성공 0건)"),
        (make_boot(-0.02, 0.06, cost=secondary(-3, 1)), "성공 1건당 비용 개선 미확인"),
        (make_boot(-0.02, 0.06, sec=secondary(1, 3)), "풀이 시간 중앙값 악화 확인"),
    ]:
        got, reason = verdict(boot)
        assert got == "hold" and expected in reason, reason
    got, reason = verdict(make_boot(-0.02, 0.06), secondary_metrics=[COST, "tool_calls_mean"])
    assert got == "hold" and "1차판 미지원 지표" in reason


def test_test_kind_limits_verdicts():
    got, reason = verdict(make_boot(0.01, 0.09, cost=secondary(-3, 1)), test="noninferiority")
    assert got == "hold" and "채택 판정 없음" in reason
    assert verdict(make_boot(0.01, 0.09), test="noninferiority")[0] == "conditional"
    got, reason = verdict(make_boot(-0.02, 0.06), test="superiority")
    assert got == "hold" and "우월 미입증" in reason
    assert verdict(make_boot(0.01, 0.09), test="superiority")[0] == "adopt"


def test_incomplete_experiment_blocks_adopt_and_conditional():
    for boot in (make_boot(0.01, 0.09), make_boot(-0.02, 0.06)):
        got, reason = verdict(boot, incomplete="멈춤: budget")
        assert got == "hold" and "불완전 실험(멈춤: budget)" in reason
    assert verdict(make_boot(0.01, 0.09), incomplete="멈춤: user", test="superiority")[0] == "hold"


@pytest.mark.parametrize("templates", [0, 1])
def test_too_few_templates_hold(templates):
    shape = (0, 2) if not templates else (2, 2)
    pair = make_pair([1] * shape[0], np.ones(shape), np.zeros(shape))
    boot = sa.bootstrap_pair(pair, seed=1)
    assert boot.n_templates == templates and np.isnan(boot.se)
    assert all(s.unmeasurable for s in boot.secondary.values())
    got, reason = verdict(boot, secondary_metrics=[])
    assert got == "hold" and "측정값 아님" in reason and "사전 등록에 2차 지표 없음" in reason
    assert verdict(boot, forbidden=2)[0] == "hold" and verdict(boot, forbidden=3)[0] == "reject"
    kw = dict(codes=["too_few_templates"], margin_pp=5, alpha=0.05, power=None, p_base=None, reps=2, n_comparisons=1)
    for planned in (None, 2.5):
        need, notes, _ = sa.extra_needed(boot, planned_tasks_per_template=planned, **kw)
        contracts.validate("analysis", need, part="extra_needed")
        assert need["templates"] > 0 and need["tasks"] >= need["templates"]
        assert ("유형당 문항 3개로 가정" in notes) == (not templates and planned is None)


def test_extra_needed_arguments(monkeypatch):
    seen = []

    def spy(margin_pp, alpha, power, p_base, **kw):
        seen.append(((margin_pp, alpha, power, p_base), kw))
        return {"n_templates": 14}

    monkeypatch.setattr(sa, "sample_size", spy)
    kw = dict(codes=["noninferiority_not_shown"], margin_pp=5, alpha=0.05, power=0.9, p_base=0.7, reps=3, n_comparisons=2)
    boot = replace(make_boot(-0.1, 0.1), template_corr=0.2, rep_corr=0.4)
    need, notes, plan = sa.extra_needed(boot, **kw)
    assert seen[-1] == ((5, 0.05, 0.9, 0.7), {"discordance": 0.2, "template_corr": 0.2, "rep_corr": 0.4,
                                              "tasks_per_template": 3.0, "reps": 3, "n_comparisons": 2,
                                              "test": "ni_then_sup"})
    assert need == {"templates": 4, "tasks": 12, "cost_krw": 10.0 * 12 * 3 * 3}
    assert notes == ["다음 실험을 새로 설계하면 문항 유형 14개 필요(지금 10개, 성공률 결론 기준)"]
    assert plan == {"status": "more_templates", "total_templates": 14}
    # 문항으로 안 풀리는 사유가 섞이면 그 사유는 남는다고 알림
    _, notes, plan = sa.extra_needed(boot, **{**kw, "codes": ["noninferiority_not_shown", "secondary_not_registered"]})
    assert notes[-1] == "나머지 보류 사유는 문항을 늘려도 남음" and plan["status"] == "more_templates"
    # 유형 수는 충분한데 비열등을 못 보인 경우
    need, notes, plan = sa.extra_needed(replace(boot, n_templates=20, n_tasks=60), **kw)
    assert need["templates"] == 0 and plan["status"] == "size_enough" and "실패 원인" in notes[0]
    need, notes, _ = sa.extra_needed(replace(make_boot(-0.1, 0.1), mean_cost_krw=None, discordance=0.0),
                                  **{**kw, "power": None, "p_base": None})
    assert seen[-1][0][2:] == (0.8, 0.5)
    assert not {"discordance", "template_corr", "rep_corr"} & set(seen[-1][1])   # 못 잰 값은 안 넘김 → 보수적 기본값
    assert need["cost_krw"] == 0 and any("추정 불가" in n for n in notes)


@pytest.mark.parametrize("codes,status", [
    (["secondary_not_improved"], "not_applicable"),
    (["secondary_not_registered"], "not_applicable"),
    (["regression_over_limit"], "not_applicable"),
    (["no_data"], "not_applicable"),
    (["incomplete_experiment", "noninferiority_not_shown"], "finish_first"),
])
def test_extra_needed_only_when_more_tasks_help(codes, status):
    """비용이 비싸서 보류된 후보에게 문항을 더 넣으라고 안내하지 않음."""
    need, notes, plan = sa.extra_needed(make_boot(-0.02, 0.06), codes=codes, margin_pp=5, alpha=0.05, power=0.8,
                                        p_base=0.7, reps=2, n_comparisons=1)
    assert need == {"templates": 0, "tasks": 0, "cost_krw": 0} and len(notes) == 1
    assert plan == {"status": status, "total_templates": None}


def test_diff_if_excluded_failed():
    """빠진 짝을 기준 성공·후보 실패로 셈: 문항 1 = (0 − 1)/2, 문항 2 = 0, 문항 3(통째로 빠짐) = −1."""
    pair = make_pair([1, 2], [[1, NAN], [1, 1]], [[1, NAN], [1, 1]])
    units = [(1, 0, True, None, 1), (1, 1, False, "env_error", 1), (2, 0, True, None, 2), (2, 1, True, None, 2),
             (3, 0, False, "env_error", 3), (3, 1, False, "env_error", 3)]
    assert sa.diff_if_excluded_failed(units, pair) == pytest.approx(-0.5)
    assert sa.diff_if_excluded_failed(units[2:4], make_pair([2], [[1, 1]], [[1, 1]])) is None


def test_speed_at_main_experiment_size():
    """템플릿 40·문항 120·반복 3. 숫자는 pytest -s 로 봄."""
    rng = np.random.default_rng(0)
    pair = make_pair(np.repeat(range(40), 3).tolist(), rng.integers(0, 2, (120, 3)), rng.integers(0, 2, (120, 3)),
                     cost_b=rng.random((120, 3)), cost_c=rng.random((120, 3)), sec_b=rng.random((120, 3)))
    started = time.perf_counter()
    sa.bootstrap_pair(pair, seed=1)
    took = time.perf_counter() - started
    print(f"bootstrap_pair 40템플릿·120문항·3반복·{sa.N_BOOT}회: {took:.2f}초")
    assert took < 110


# ---------------------------------------------------------------- DB

def comparisons(conn, analysis_id):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        return cur.execute("""SELECT c.*, e.label FROM sa_comparisons c
                              JOIN sa_experiment_candidates e ON e.experiment_candidate_id=c.exp_candidate_id
                              WHERE analysis_id=%s ORDER BY e.label, c.comparison_id""", (analysis_id,)).fetchall()


def test_analyze_saves_contract_rows_once(experiment, monkeypatch):
    conn, ids = experiment
    monkeypatch.setenv("SLOTAGENT_CODE_VERSION", "abc123")
    run(conn, *ids["trials"])
    gr = grading(conn, ids)
    analysis_id = sa.analyze(conn, gr)
    assert isinstance(analysis_id, int)
    method, code, input_hash, interim, batch = conn.execute(
        "SELECT method,code_version,input_hash,is_interim,batch_no FROM sa_analyses WHERE analysis_id=%s", (analysis_id,)).fetchone()
    prereg = conn.execute("SELECT prereg FROM sa_experiments WHERE experiment_id=%s", (ids["experiment"],)).fetchone()[0]
    contracts.validate("analysis", method, part="method")
    checks.check_method(method, prereg)
    assert code == f"abc123; numpy {np.__version__}" and (interim, batch) == (False, None)
    graded = conn.execute("SELECT trial_id, success FROM sa_trial_grades WHERE grading_run_id=%s ORDER BY trial_id", (gr,)).fetchall()
    assert len(graded) == 2 and input_hash == canonical_hash(graded)
    row, = comparisons(conn, analysis_id)   # 템플릿 1개라 2차 지표 행은 없음
    contracts.validate("analysis", row["exclusions"], part="exclusions")
    contracts.validate("analysis", row["extra_needed"], part="extra_needed")
    assert (row["metric"], row["verdict"], row["n_tasks"], row["n_templates"]) == ("success_rate", "hold", 1, 1)
    assert (row["ci_low"], row["ci_high"]) == (-1, 1) and "템플릿 1개" in row["reason"]
    assert row["exclusions"]["unmeasurable"] == [COST, SEC] and row["exclusions"]["coverage"] == {"A": 1, "B": 1}
    assert sa.analyze(conn, gr) == analysis_id
    assert conn.execute("SELECT count(*) FROM sa_analyses WHERE grading_run_id=%s", (gr,)).fetchone()[0] == 1
    assert len(comparisons(conn, analysis_id)) == 1


def test_analyze_refuses_unsupported(experiment):
    conn, ids = experiment
    run(conn, *ids["trials"])
    unfinished = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)).fetchone()[0]
    with pytest.raises(ValueError, match="끝나지 않은"):
        sa.analyze(conn, unfinished)
    with pytest.raises(ValueError, match="채점 실행이 없습니다"):
        sa.analyze(conn, 2**40)
    gr = grading(conn, ids)
    with pytest.raises(NotImplementedError, match="중간 분석"):
        sa.analyze(conn, gr, is_interim=True, batch_no=1)
    with conn.transaction(force_rollback=True):   # 잠긴 prereg 는 못 바꾸므로 되돌릴 트랜잭션 안에서만
        conn.execute("SET LOCAL session_replication_role=replica")
        conn.execute("""UPDATE sa_experiments SET prereg=jsonb_set(prereg,'{sequential}','{"method":"group_sequential","looks":2}')
                        WHERE experiment_id=%s""", (ids["experiment"],))
        with pytest.raises(NotImplementedError, match="순차 검정"):
            sa.analyze(conn, gr)
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL session_replication_role=replica")
        conn.execute("""UPDATE sa_experiments SET prereg=jsonb_set(prereg,'{margin_pp}','null')
                        WHERE experiment_id=%s""", (ids["experiment"],))
        with pytest.raises(ValueError, match="margin_pp"):
            sa.analyze(conn, gr)
    assert conn.execute("SELECT count(*) FROM sa_analyses WHERE grading_run_id=%s", (gr,)).fetchone()[0] == 0


TEMPLATES, TASKS, REPS = 12, 2, 2


@pytest.fixture
def bigger(experiment):
    """픽스처 실험의 설정을 빌려 템플릿 12·문항 24·반복 2·후보 A/B/C 실험을 잠그고, 풀이와 채점 행을 직접 채우는 함수."""
    conn, ids = experiment

    def one(query, *values):
        return conn.execute(query, values).fetchone()[0]

    def build(outcome, *, batches=1, graded_upto=None, stop=None, snapshots=None, prereg=None, include_c=True):
        """outcome(label, 템플릿 번호, 문항 번호, 반복) → dict(success, cost, forbidden, undecidable, env_error, trial).
        snapshots = {label: config_snapshot}, trial = sa_trials 에 더 넣을 칸."""
        pack = one("""INSERT INTO sa_pack_versions(domain_code,pack_code,version) SELECT domain_code,pack_code,'big'
                      FROM sa_pack_versions JOIN sa_experiments USING (pack_version_id) WHERE experiment_id=%s
                      RETURNING pack_version_id""", ids["experiment"])
        conn.execute("""INSERT INTO sa_data_snapshots(pack_version_id,source_kind,location,content_hash,frozen_at)
                        VALUES (%s,'repo','fake://big','x',now())""", (pack,))
        where, tasks = {}, []
        for t in range(TEMPLATES):
            template = one("INSERT INTO sa_templates(pack_version_id,code,question_pattern) VALUES (%s,%s,'q') RETURNING template_id",
                           pack, f"T{t}")
            for k in range(TASKS):
                task = one("INSERT INTO sa_tasks(template_id,code,prompt,seed) VALUES (%s,%s,'q',1) RETURNING task_id",
                           template, f"T{t}-{k}")
                where[task] = (t, k)
                tasks.append({"task_id": task, "batch_no": 1 + t * batches // TEMPLATES})
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        slot = one("SELECT slot_id FROM sa_experiments WHERE experiment_id=%s", ids["experiment"])
        if include_c:
            conn.execute("""INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,is_baseline)
                        SELECT slot_id,'C','C',component_kind,component_spec,'sha256:c',false FROM sa_candidates
                        WHERE slot_id=%s AND label='B'""", (slot,))
        exp = one("""INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,created_by)
                     SELECT kind,agent_version_id,slot_id,%s,%s,%s,%s,created_by FROM sa_experiments WHERE experiment_id=%s
                     RETURNING experiment_id""", pack, REPS, Jsonb({**load("experiment.json")["prereg"], **(prereg or {})}),
                  Jsonb({"schema_version": 1, "tasks": tasks}), ids["experiment"])
        conn.execute("""INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash)
                        SELECT %s,candidate_id,label,CASE WHEN is_baseline THEN 'baseline' ELSE 'candidate' END,'{}','h'
                        FROM sa_candidates WHERE slot_id=%s ORDER BY label""", (exp, slot))
        for label, snapshot in (snapshots or {}).items():
            conn.execute("UPDATE sa_experiment_candidates SET config_snapshot=%s WHERE experiment_id=%s AND label=%s",
                         (Jsonb(snapshot), exp, label))
        conn.execute("SELECT lock_experiment(%s)", (exp,))
        rows = conn.execute("""SELECT t.trial_id,e.label,t.task_id,t.rep FROM sa_trials t
                               JOIN sa_experiment_candidates e USING (experiment_candidate_id)
                               WHERE t.experiment_id=%s AND (%s::int IS NULL OR t.batch_no<=%s::int) ORDER BY trial_id""",
                            (exp, graded_upto, graded_upto)).fetchall()
        made = {}
        for trial, label, task, rep in rows:
            o = made[trial] = outcome(label, *where[task], rep)
            env = o.get("env_error", False)
            extra = dict(o.get("trial", {}))   # 끝난 풀이는 못 바꾸므로 한 번에 넣음
            died = extra.pop("run_outcome", None), extra.pop("outcome_reason", None)
            columns = "".join(f",{name}=%s" for name in extra)
            conn.execute(f"""UPDATE sa_trials SET status=%s,run_outcome=%s,outcome_reason=%s,cost_krw=%s,llm_sec=2,tool_sec=1,
                             wait_sec=100{columns} WHERE trial_id=%s""",
                         ("error" if env or died[0] else "finished", "env_error" if env else died[0] or "completed",
                          "env_mcp_server_down" if env else died[1], o.get("cost", 10), *extra.values(), trial))
        if stop:
            conn.execute("UPDATE sa_experiments SET status='stopped',stop_reason=%s WHERE experiment_id=%s", (stop, exp))
        gr = one("""INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose,upto_batch_no)
                    VALUES (%s,%s,'t','initial',%s) RETURNING grading_run_id""", exp, pack, graded_upto)
        for trial, o in made.items():
            if o.get("env_error"):
                continue
            ok, bad = o["success"], o.get("forbidden", False)
            conn.execute("""INSERT INTO sa_trial_grades(grading_run_id,trial_id,success,result_class,first_fail_type,
                            forbidden_action,judge_status) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                         (gr, trial, ok, "correct" if ok else "wrong_assertion",
                          None if ok else "forbidden" if bad else "final_answer", bad,
                          "undecidable" if o.get("undecidable") else "ok"))
        conn.execute("UPDATE sa_grading_runs SET finished_at=now() WHERE grading_run_id=%s", (gr,))
        return gr

    return conn, build


def test_three_candidates_verdicts_and_exclusions(bigger):
    conn, build = bigger

    def outcome(label, t, k, rep):
        if label == "A":
            return {"success": k == 0 or rep == 0, "env_error": (t, k, rep) == (5, 1, 1)}
        if label == "B":   # 다 성공 → 채택
            return {"success": True, "cost": 4}
        # C 는 성적이 좋아도 금지 행동 1건(판정 불가라 짝에서 빠진 풀이)이면 채택 못 함 (기본 기준 3건 미만이라 보류)
        return {"success": False, "forbidden": True, "undecidable": True} if (t, k, rep) == (0, 0, 0) else {"success": True}

    gr = build(outcome)
    rows = comparisons(conn, sa.analyze(conn, gr))
    by = {(r["label"], r["metric"]): r for r in rows}
    assert set(by) == {(label, m) for label in "BC" for m in ("success_rate", COST, SEC)}
    b, c = by["B", "success_rate"], by["C", "success_rate"]
    assert b["verdict"] == "adopt", b["reason"]
    assert float(b["diff"]) == pytest.approx(5.5 / 24) and b["ci_low"] > 0 and (b["n_tasks"], b["n_templates"]) == (24, 12)
    assert b["extra_needed"] is None and b["regression_rate"] == 0 and b["p_value"] is None
    assert c["verdict"] == "hold" and "금지 행동 1건(기각 기준 3건 미만이지만 채택 불가)" in c["reason"]
    assert b["reason_codes"] == ["superiority_shown"] and c["reason_codes"] == ["forbidden_below_reject"]
    assert c["extra_needed"] == {"templates": 0, "tasks": 0, "cost_krw": 0.0}
    assert c["diagnostics"]["next_experiment"]["status"] == "not_applicable"   # 문항을 늘려도 안 풀림
    for r in (b, c):   # 진단값은 판정 행에만. 기준 A 는 반복 2회라 자연 회귀율 계산됨
        assert set(r["diagnostics"]) == {"regression_limit", "baseline_self_regression", "excess_regression",
                                         "only_baseline_success", "only_candidate_success", "success_conclusion",
                                         "design_inputs", "next_experiment", "diff_if_excluded_failed",
                                         "n_templates", "caveats"}
        assert r["diagnostics"]["n_templates"] == 12 and r["diagnostics"]["caveats"] == []
        assert r["diagnostics"]["success_conclusion"]["code"] == "superior"   # C 는 금지 행동으로 보류여도 결론은 남음
        assert set(r["diagnostics"]["design_inputs"]) == {"discordance", "template_corr", "rep_corr"}
        assert 0 <= r["diagnostics"]["baseline_self_regression"] <= 1
        assert r["diagnostics"]["excess_regression"] == pytest.approx(
            float(r["regression_rate"]) - r["diagnostics"]["baseline_self_regression"])
    for r in rows:
        if r["metric"] != "success_rate":
            assert r["reason_codes"] == [] and set(r["diagnostics"]) - {"time_basis"} == {
                "ratio", "ratio_ci_low", "ratio_ci_high", "ratio_ci_level"}
    assert by["B", SEC]["diagnostics"]["time_basis"] == "llm_sec+tool_sec"
    assert by["B", COST]["diagnostics"]["ratio"] == pytest.approx(4 / (470 / 36))
    assert [float(r["ci_level"]) for r in (b, c)] == [0.975, 0.975]   # 비교 2건 → 모두 1 − 0.05/2
    method = conn.execute("SELECT method FROM sa_analyses WHERE analysis_id=%s", (b["analysis_id"],)).fetchone()[0]
    assert method["correction"]["method"] == "bonferroni"
    assert b["exclusions"]["by_reason"]["env_error"] == 1 and b["exclusions"]["by_candidate"] == {"A": 1, "B": 1}
    assert c["exclusions"]["by_reason"]["env_error"] == 1 and c["exclusions"]["by_reason"]["undecidable"] == 1
    assert c["exclusions"]["coverage"]["C"] == pytest.approx(46 / 48)
    cost, sec = by["B", COST], by["B", SEC]
    # 기준: 풀이 47개 × 10원 ÷ 성공 36, 후보: 47 × 4 ÷ 성공 47
    assert float(cost["diff"]) == pytest.approx(4 - 470 / 36) and (cost["verdict"], cost["p_value"]) == (None, None)
    assert float(cost["ci_level"]) == 0.95 and sec["diff"] == 0
    for r in rows:
        contracts.validate("analysis", r["exclusions"], part="exclusions")
    # 같은 실험·채점이면 같은 난수 → 저장하지 않고 다시 계산해도 같은 구간
    conn.execute("SET session_replication_role=replica")
    conn.execute("DELETE FROM sa_comparisons WHERE analysis_id=%s", (b["analysis_id"],))
    conn.execute("DELETE FROM sa_analyses WHERE analysis_id=%s", (b["analysis_id"],))
    conn.execute("SET session_replication_role=origin")
    again = comparisons(conn, sa.analyze(conn, gr))
    assert [(r["ci_low"], r["ci_high"]) for r in again] == [(r["ci_low"], r["ci_high"]) for r in rows]


@pytest.mark.parametrize("kw,expected", [
    ({"stop": "user"}, "불완전 실험(멈춤: user)"),
    ({"batches": 2, "graded_upto": 1}, "불완전 실험(묶음 2개 중 1까지만 채점)"),
])
def test_incomplete_experiment_is_hold(bigger, kw, expected):
    conn, build = bigger
    gr = build(lambda label, t, k, rep: {"success": k == 0 or (label != "A" and t > 0)}, **kw)
    rows = [r for r in comparisons(conn, sa.analyze(conn, gr)) if r["metric"] == "success_rate"]
    assert [r["verdict"] for r in rows] == ["hold", "hold"]
    for r in rows:
        assert r["ci_low"] >= 0 and expected in r["reason"]
        contracts.validate("analysis", r["extra_needed"], part="extra_needed")


def test_external_agent_isolation_and_wall_time(bigger):
    """외부 에이전트: 격리 3칸이 확인된 풀이만 세고, 모델을 못 부르고 끝난 후보 오류는 실패로 남기고, 시간은 wall_sec."""
    conn, build = bigger
    ok = {"container_used": True, "relay_used": True, "leak_check_clean": True, "wall_sec": 30}
    odd = {("B", 0, 0, 0): {**ok, "leak_check_clean": None},                       # 검사 기록 없음 → 뺌
           ("B", 1, 0, 0): {**ok, "relay_used": False},                            # 모델 호출 없이 답을 냄 → 뺌
           ("B", 3, 0, 0): {**ok, "relay_used": None, "run_outcome": "agent_error",
                            "outcome_reason": "agent_crash"},                      # 중계 기록 자체가 없음 → 뺌
           ("B", 2, 0, 0): {**ok, "relay_used": False, "run_outcome": "agent_error",
                            "outcome_reason": "agent_crash"}}                      # 후보가 죽음 → 실패로 셈

    def outcome(label, t, k, rep):
        trial = {"wall_sec": 6} if label == "A" else odd.get((label, t, k, rep), ok)
        return {"success": trial.get("run_outcome") != "agent_error" and (t, k) != (4, 1), "trial": trial}

    cli = {"whole_agent": {"run_by": "cli"}}
    gr = build(outcome, snapshots={"A": {"whole_agent": {"run_by": "engine"}}, "B": cli, "C": cli})
    by = {(r["label"], r["metric"]): r for r in comparisons(conn, sa.analyze(conn, gr))}
    b, c = by["B", "success_rate"], by["C", "success_rate"]
    assert b["exclusions"]["by_reason"]["isolation_unverified"] == 3
    assert c["exclusions"]["by_reason"]["isolation_unverified"] == 0
    assert b["diagnostics"]["only_baseline_success"] == 1   # 죽은 풀이는 분모에 남아 A 만 성공으로 셈
    contracts.validate("analysis", b["exclusions"], part="exclusions")
    assert b["diagnostics"]["diff_if_excluded_failed"] < float(b["diff"]) and c["diagnostics"]["diff_if_excluded_failed"] is None
    sec = by["C", SEC]
    assert (sec["baseline_value"], sec["candidate_value"]) == (6, 30)
    assert (sec["diagnostics"]["ratio"], sec["diagnostics"]["time_basis"]) == (5, "wall_sec")


def test_no_included_data_is_hold_not_zero(bigger):
    conn, build = bigger
    gr = build(lambda label, t, k, rep: {"success": True, "env_error": label == "A"})
    for r in comparisons(conn, sa.analyze(conn, gr)):
        assert (r["metric"], r["verdict"], r["diff"], r["n_tasks"], r["n_templates"]) == ("success_rate", "hold", 0, 0, 0)
        assert (r["ci_low"], r["ci_high"], r["p_value"], r["regression_rate"]) == (-1, 1, None, None)
        assert "포함 데이터 없음 — 차이 0은 측정값 아님" in r["reason"] and "문항을 늘려서 풀리는 사유가 아님" in r["reason"]
        assert r["exclusions"]["unmeasurable"] == [COST, SEC, "regression_rate"] and r["exclusions"]["templates_left"] == 0
        assert r["reason_codes"] == ["no_data"]
        assert r["diagnostics"]["baseline_self_regression"] is None and r["diagnostics"]["excess_regression"] is None
        assert r["extra_needed"] == {"templates": 0, "tasks": 0, "cost_krw": 0}


def test_final_analysis_builds_one_unified_report(experiment):
    from slotagent.reports import FOLLOWUP_PREFIX, build
    from slotagent.reports.comparison_table import with_comparison_table

    conn, ids = experiment
    run(conn, *ids["trials"])
    analysis_id = sa.analyze(conn, grading(conn, ids))
    content = build(conn, analysis_id, "unified")

    assert [candidate["label"] for candidate in content["candidates"]] == ["A", "B"]
    assert content["verdict"] == "hold"
    assert content["caveats"]["grader_validated"] is False
    assert any(item["text"].startswith(FOLLOWUP_PREFIX) for item in content["evidence"])
    assert any("평가팩" in item and "채점기" in item for item in content["premises"])
    assert any("틀린 단정률" in risk for risk in content["risks"])
    assert "comparison_table" not in content
    projected = with_comparison_table(conn, analysis_id, content)
    assert projected["comparison_table"][0]["rows"][0]["interval"] == "산출 불가"
    assert projected["comparison_table"][0]["rows"][0]["baseline"] == "100.0%"
    stored, = conn.execute("SELECT content FROM sa_reports WHERE analysis_id = %s", (analysis_id,)).fetchone()
    assert stored == content and "comparison_table" not in stored
    comparison, = content["detail"]["pilot_comparisons"]
    assert {item["comparison_id"] for item in content["evidence"]} == {comparison["comparison_id"]}
    summary, = [item["text"] for item in content["evidence"] if "A 100.0%, B 100.0%" in item["text"]]
    assert "1개 유형 중 1개 포함" in summary
    assert "신뢰구간 산출 불가" in summary
    minimum, = [item["text"] for item in content["evidence"] if item["text"].startswith("최소 차이")]
    detectable = comparison["detectable_difference"]
    assert f"우월성 {detectable['superiority_pp']}%p" in minimum
    assert f"비열등성에 필요한 실제 차이 {detectable['noninferiority_pp']}%p" in minimum
    assert [(row["label"], row["k"], row["n"]) for row in content["detail"]["by_template"]] == [
        ("A", 1, 1), ("B", 1, 1),
    ]
    assert content["detail"]["in_scope"]["common_templates"] == 1
    assert build(conn, analysis_id, "unified") == content
    assert conn.execute(
        "SELECT count(*) FROM sa_reports WHERE analysis_id = %s", (analysis_id,),
    ).fetchone()[0] == 1
