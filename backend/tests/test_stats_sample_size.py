"""stats.sample_size — 짝 비교 기준 필요한 문항 유형 수와 구별 가능한 최소 차이 (DB 없이)."""

from math import ceil
from statistics import NormalDist

import pytest

from slotagent.stats import analyze
from slotagent.stats.sample_size import DEFAULT_DESIGN_EFFECT, sample_size

Z = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)   # 1.96 + 0.84 ≈ 2.80


def test_hand_calculation():
    """d 0.15, 설계 효과 2.0, 마진 5%p, 유형당 3문항 × 3회 → (2.80² × 0.15 / 0.05²) × 2.0 / 9."""
    out = sample_size(5, 0.05, 0.8, 0.7, discordance=0.15, design_effect=2.0)
    expected = ceil(Z * Z * 0.15 / 0.05**2 * 2.0 / 9)
    assert out["n_templates"] == expected == 105
    assert out["assumptions"]["source"] == {"discordance": "given", "design_effect": "given", "expected_diff_pp": "default"}
    assert "mde_pp" not in out


def test_conservative_defaults():
    """넘기지 않으면 d = 2p(1−p), 설계 효과 3.2, 예상 차이 0."""
    out = sample_size(5, 0.05, 0.8, 0.5)
    a = out["assumptions"]
    assert (a["discordance"], a["design_effect"], a["expected_diff_pp"]) == (0.5, DEFAULT_DESIGN_EFFECT, 0.0)
    assert a["source"] == {"discordance": "default", "design_effect": "default", "expected_diff_pp": "default"}
    # p_base 0.5 가 가장 보수적 (2p(1−p) 최대)
    assert out["n_templates"] >= sample_size(5, 0.05, 0.8, 0.7)["n_templates"]


def test_old_positional_call_still_works():
    """① propose·예전 호출처럼 순서 인자 4개만 줘도 동작."""
    assert sample_size(5, 0.05, 0.8, 0.7)["n_templates"] >= 2
    assert analyze.sample_size(5, 0.05, 0.8, 0.7) == sample_size(5, 0.05, 0.8, 0.7)


@pytest.mark.parametrize("change,bigger", [
    ({"discordance": 0.3}, True),          # 더 자주 엇갈리면 더 많이
    ({"design_effect": 3.0}, True),        # 유형끼리 더 같이 움직이면 더 많이
    ({"expected_diff_pp": 3.0}, False),    # 후보가 낫다고 예상하면 덜
    ({"reps": 6}, False),                  # 반복을 늘리면 덜
    ({"n_comparisons": 2}, True),          # 후보 3개(비교 2건)면 더 많이
])
def test_direction(change, bigger):
    base = dict(discordance=0.15, design_effect=2.0)
    a = sample_size(5, 0.05, 0.8, 0.7, **base)["n_templates"]
    b = sample_size(5, 0.05, 0.8, 0.7, **{**base, **change})["n_templates"]
    assert (b > a) if bigger else (b < a)


def test_smaller_margin_needs_more():
    sizes = [sample_size(m, 0.05, 0.8, 0.7, discordance=0.15, design_effect=2.0)["n_templates"] for m in (10, 5, 3)]
    assert sizes == sorted(sizes) and sizes[0] < sizes[-1]


def test_mde_for_available_templates():
    """held 40유형 × 3.75문항 × 3회에서 구별 가능한 최소 차이 = z × √(d × 설계 효과 / 단위 수)."""
    out = sample_size(5, 0.05, 0.8, 0.7, discordance=0.15, design_effect=2.0,
                      tasks_per_template=3.75, available_templates=40)
    expected = round(Z * (0.15 * 2.0 / (40 * 3.75 * 3)) ** 0.5 * 100, 1)
    assert out["mde_pp"] == expected
    assert out["available_templates"] == 40
    # 유형이 많을수록 최소 차이가 작아짐
    more = sample_size(5, 0.05, 0.8, 0.7, discordance=0.15, design_effect=2.0,
                       tasks_per_template=3.75, available_templates=80)
    assert more["mde_pp"] < out["mde_pp"]


def test_no_upper_cap():
    """상한을 두지 않음 — 잘라서 쓰는 것은 propose 의 일."""
    assert sample_size(1, 0.05, 0.9, 0.5, available_templates=40)["n_templates"] > 40


def test_minimum_two_templates():
    assert sample_size(50, 0.2, 0.5, 0.99, discordance=0.001, design_effect=1.0)["n_templates"] == 2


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
    ((5, 0.05, 0.8, 0.7), {"design_effect": 0.5}),
    ((5, 0.05, 0.8, 0.7), {"expected_diff_pp": -5}),
    ((5, 0.05, 0.8, 0.7), {"reps": 0}),
    ((5, 0.05, 0.8, 0.7), {"tasks_per_template": 0.5}),
    ((5, 0.05, 0.8, 0.7), {"n_comparisons": 0}),
    ((5, 0.05, 0.8, 0.7), {"available_templates": 0}),
])
def test_bad_input_is_value_error(args, kwargs):
    """NotImplementedError 가 아니라 ValueError — propose 가 파일럿 계획으로 바꾸지 않게."""
    with pytest.raises(ValueError):
        sample_size(*args, **kwargs)
