"""stats.sample_size — 짝 비교 기준 필요한 문항 유형 수와 구별 가능한 최소 차이 (DB 없이)."""

from math import ceil, sqrt
from statistics import NormalDist

import pytest

from slotagent.stats import analyze
from slotagent.stats.sample_size import MIN_COMPUTABLE_TEMPLATES, sample_size, template_variance

Z = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)   # 1.96 + 0.84 ≈ 2.80
CORR = {"template_corr": 0.2, "rep_corr": 0.5}


def test_hand_calculation():
    """d 0.15, 유형당 3문항 × 3회, 상관 0.2·0.5 → v = 0.15 × (0.2 + (2 − 1/3) × (0.3 + 0.5/3) / 3)."""
    out = sample_size(5, 0.05, 0.8, 0.7, discordance=0.15, **CORR)
    v = 0.15 * (0.2 + (2 - 1 / 3) * (0.3 + 0.5 / 3) / 3)
    assert out["n_templates"] == ceil(Z * Z * v / 0.05**2)
    assert out["assumptions"]["source"] == {"discordance": "given", "template_corr": "given", "rep_corr": "given",
                                            "expected_diff_pp": "default"}
    assert "mde_pp" not in out


def test_conservative_defaults():
    """아무것도 안 넘기면 유형 하나 = 표본 하나 → 문항·반복을 늘려도 필요 유형 수가 그대로."""
    out = sample_size(5, 0.05, 0.8, 0.5)
    a = out["assumptions"]
    assert (a["discordance"], a["template_corr"], a["rep_corr"], a["expected_diff_pp"]) == (0.5, 1, 1, 0)
    assert set(a["source"].values()) == {"default"}
    assert out["n_templates"] == ceil(Z * Z * 0.5 / 0.05**2)
    assert sample_size(5, 0.05, 0.8, 0.5, tasks_per_template=10, reps=5)["n_templates"] == out["n_templates"]
    # 어떤 상관을 넘겨도 기본값보다 많이 필요해지지 않음
    for t in (0, 0.3, 1):
        for r in (t, 1):
            assert sample_size(5, 0.05, 0.8, 0.5, template_corr=t, rep_corr=r)["n_templates"] <= out["n_templates"]


def test_default_discordance_follows_expected_difference():
    """성공률이 다르다고 예상하면 엇갈림은 최소 그 차이만큼."""
    a = sample_size(5, 0.05, 0.8, 0.6, test="superiority", expected_diff_pp=30)["assumptions"]
    assert a["discordance"] == pytest.approx(0.6 * 0.1 + 0.9 * 0.4) and a["discordance"] >= 0.3


def test_one_task_per_template_has_no_extra_factor():
    assert template_variance(0.2, 0.3, 0.3, 1, 1) == pytest.approx(0.2)
    assert template_variance(0.2, 0.0, 0.0, 1, 4) == pytest.approx(0.05)


def test_old_positional_call_still_works():
    """propose·예전 호출처럼 순서 인자 4개만 줘도 동작."""
    assert analyze.sample_size(5, 0.05, 0.8, 0.7) == sample_size(5, 0.05, 0.8, 0.7)


@pytest.mark.parametrize("change,bigger", [
    ({"discordance": 0.3}, True),          # 더 자주 엇갈리면 더 많이
    ({"template_corr": 0.4}, True),        # 유형끼리 차이가 크면 더 많이
    ({"rep_corr": 0.9}, True),             # 반복끼리 비슷하면 더 많이
    ({"expected_diff_pp": 3.0}, False),    # 후보가 낫다고 예상하면 덜
    ({"reps": 6}, False),                  # 반복을 늘리면 덜
    ({"tasks_per_template": 6}, False),    # 유형당 문항을 늘리면 덜
    ({"n_comparisons": 2}, True),          # 후보 3개(비교 2건)면 더 많이
])
def test_direction(change, bigger):
    base = dict(discordance=0.15, **CORR)
    a = sample_size(5, 0.05, 0.8, 0.7, **base)["n_templates"]
    b = sample_size(5, 0.05, 0.8, 0.7, **{**base, **change})["n_templates"]
    assert (b > a) if bigger else (b < a)


def test_superiority_uses_target_difference_not_margin():
    """우월성은 찾으려는 개선 폭으로, 비열등성은 마진 + 예상 차이로 계산."""
    kw = dict(discordance=0.15, **CORR)
    sup = sample_size(5, 0.05, 0.8, 0.7, test="superiority", expected_diff_pp=10, **kw)["n_templates"]
    assert sup == sample_size(10, 0.05, 0.8, 0.7, **kw)["n_templates"]
    assert sup > sample_size(5, 0.05, 0.8, 0.7, expected_diff_pp=10, **kw)["n_templates"]   # 비열등성은 15%p 간격
    # 목표 개선 폭을 안 주면 마진만큼의 개선을 찾는 것으로 계산
    assert (sample_size(5, 0.05, 0.8, 0.7, test="superiority", **kw)["n_templates"]
            == sample_size(5, 0.05, 0.8, 0.7, **kw)["n_templates"])
    out = sample_size(5, 0.05, 0.8, 0.7, test="superiority", available_templates=40, **kw)
    assert out["power_if_equal"] is None


def test_mde_and_power_for_available_templates():
    kw = dict(discordance=0.15, tasks_per_template=4, reps=2, n_comparisons=2, **CORR)
    out = sample_size(5, 0.05, 0.8, 0.7, available_templates=40, **kw)
    z_alpha = NormalDist().inv_cdf(1 - 0.0125)
    se = 100 * sqrt(template_variance(0.15, 0.2, 0.5, 4, 2) / 40)
    assert out["mde_pp"] == round((z_alpha + NormalDist().inv_cdf(0.8)) * se, 1)
    assert out["mde_range_pp"] == [out["mde_pp"]] * 2   # 상관을 다 넘겼으면 범위가 아님
    assert out["power_if_equal"] == [round(NormalDist().cdf(5 / se - z_alpha), 2)] * 2
    more = sample_size(5, 0.05, 0.8, 0.7, available_templates=80, **kw)
    assert more["mde_pp"] < out["mde_pp"] and more["power_if_equal"][0] > out["power_if_equal"][0]


def test_unknown_correlation_gives_a_range():
    out = sample_size(5, 0.05, 0.8, 0.7, tasks_per_template=5, reps=2, available_templates=40)
    low, high = out["mde_range_pp"]
    assert low < high == out["mde_pp"]
    bad, good = out["power_if_equal"]
    assert bad < good
    half = sample_size(5, 0.05, 0.8, 0.7, tasks_per_template=5, reps=2, available_templates=40, rep_corr=0.5)
    assert low < half["mde_range_pp"][0] < half["mde_range_pp"][1] < high   # 하나만 알아도 범위가 줄어듦


def test_no_upper_cap():
    """상한을 두지 않음 — 잘라서 쓰는 것은 propose 의 일."""
    assert sample_size(1, 0.05, 0.9, 0.5, available_templates=40)["n_templates"] > 40


def test_minimum_templates():
    """계산상 몇 개면 된다고 나와도 구간을 계산할 수 있는 최소 유형 수 아래로는 제안하지 않음 (12/28: 10개 하한 없음)."""
    assert sample_size(50, 0.2, 0.5, 0.99, discordance=0.001)["n_templates"] == MIN_COMPUTABLE_TEMPLATES
    assert not hasattr(analyze, "MIN_CONFIRMATORY_TEMPLATES")


@pytest.mark.parametrize("args,kwargs", [
    ((0, 0.05, 0.8, 0.7), {}),
    ((5, 0, 0.8, 0.7), {}),
    ((5, 0.3, 0.8, 0.7), {}),
    ((5, 0.05, 1.0, 0.7), {}),
    ((5, 0.05, 0.8, 1.0), {}),
    ((5, 0.05, 0.8, True), {}),
    (("5", 0.05, 0.8, 0.7), {}),
    ((5, 0.05, 0.8, 0.7), {"discordance": 0}),
    ((5, 0.05, 0.8, 0.7), {"discordance": 1.2}),
    ((5, 0.05, 0.8, 0.7), {"template_corr": -0.1}),
    ((5, 0.05, 0.8, 0.7), {"rep_corr": 1.1}),
    ((5, 0.05, 0.8, 0.7), {"template_corr": 0.6, "rep_corr": 0.5}),
    ((5, 0.05, 0.8, 0.7), {"expected_diff_pp": -5}),
    ((5, 0.05, 0.8, 0.7), {"test": "superiority", "expected_diff_pp": 0}),
    ((5, 0.05, 0.8, 0.7), {"test": "equivalence"}),
    ((5, 0.05, 0.8, 0.7), {"reps": 0}),
    ((5, 0.05, 0.8, 0.7), {"tasks_per_template": 0.5}),
    ((5, 0.05, 0.8, 0.7), {"n_comparisons": 0}),
    ((5, 0.05, 0.8, 0.7), {"available_templates": 0}),
])
def test_bad_input_is_value_error(args, kwargs):
    """NotImplementedError 가 아니라 ValueError — propose 가 파일럿 계획으로 바꾸지 않게."""
    with pytest.raises(ValueError):
        sample_size(*args, **kwargs)
