"""필요한 문항 유형 수와 구별 가능한 최소 차이 (실험 전 계획용 근사)

부르는 곳: common.proposal.propose (plan-proposal API · chatbot calc_sample_size), stats.analyze (다음 실험 참고값).
결과는 저장하지 않음. 특정 실험의 숫자는 이 파일에 두지 않는다. 실측값은 인자로만 받는다.

같은 문항을 기준·후보가 함께 풀기 때문에 차이를 만드는 것은 결과가 엇갈린 풀이뿐이다.
풀이 하나의 차이(−1·0·1)가 흔들리는 크기를 세 층으로 나눈다.

    엇갈림 비율      d             = A만 성공 + 후보만 성공 비율
    template_corr    유형끼리의 차이가 차지하는 몫 (0~1)
    rep_corr         유형 + 문항 차이가 차지하는 몫 (0~1, template_corr 이상). 나머지는 같은 문항을 다시 풀 때의 흔들림
    m, r             유형당 문항 수, 문항당 반복 수

    유형 하나의 분산 v = d × [ template_corr + k × ((rep_corr − template_corr) + (1 − rep_corr) / r) / m ]
    표준오차         SE = √(v / 유형 수)
    필요 문항 유형 수   = (z_{1−α'/2} + z_검정력)² × v / 찾으려는 차이²,   α' = α / 비교 수

- k = 2 − 1/m. analyze 의 2단계 부트스트랩이 유형 안 흔들림을 이만큼 더 크게 잡으므로 설계도 같은 크기로 맞춘다.
- 찾으려는 차이: 비열등성은 마진 + 예상 차이, 우월성은 예상 차이(없으면 마진만큼의 개선).

근사의 한계 (판정은 이 식이 아니라 analyze 의 신뢰구간으로 한다)
- 유형마다 문항 수가 같고 빠진 풀이가 없다고 본다. 문항 수가 고르지 않으면 평균값을 쓴 결과라 실제와 다를 수 있다.
- 정규 근사라 유형이 적을수록 덜 맞는다.
- 상관과 엇갈림 비율은 같은 자리·후보·평가팩·채점 조건에서 잰 값이어야 한다. 다른 조건의 값은 참고 시나리오로만 쓴다.

실측값을 넘기지 않으면 아래 값을 쓴다. 상관 두 개는 표본이 가장 커지는 쪽이지만 discordance 는 그렇지 않다
(실제로 더 자주 엇갈리면 필요한 유형이 더 많아진다).
    discordance    → p_b(1 − p_c) + p_c(1 − p_b)   두 후보의 결과가 서로 독립일 때. p_c = p_base + 예상 차이
    template_corr  → 1                           유형 하나를 표본 하나로 셈 (문항·반복을 늘려도 이득 없음)
    rep_corr       → 1                           반복을 1회로 셈
상관을 모르면 결과가 크게 달라지므로 한 숫자 대신 범위(mde_range_pp, power_if_equal)를 함께 돌려준다.
이 범위는 상관 가정을 바꿔 본 결과이고 신뢰구간이 아니다.

- 필요한 문항 유형 수에 상한을 두지 않는다. 남은 유형이 모자라면 propose 가 있는 만큼 쓰고 경고한다.
- 잘못된 입력은 ValueError. NotImplementedError 를 내면 propose 가 파일럿 계획으로 바꾸므로 사용하지 않는다.
"""

from __future__ import annotations

from math import ceil, isfinite, sqrt
from statistics import NormalDist

DEFAULT_TASKS_PER_TEMPLATE = 3.0
DEFAULT_REPS = 3
MIN_COMPUTABLE_TEMPLATES = 2   # 유형 단위 신뢰구간을 계산할 수 있는 최소 개수
# 확증 결론을 내기 위한 플랫폼의 잠정 운영 기준. analyze 도 같은 값을 씀.
# 통계적으로 충분하다고 보장하는 수가 아님: 이보다 많아도 검정력이 모자라면 판단 보류가 나오고,
# 유형당 문항이 1개뿐이면 10개여도 오판이 목표보다 많았음 (scripts/stats_calibration.py, 정한 조건에서만 확인)
MIN_CONFIRMATORY_TEMPLATES = 10
TESTS = ("ni_then_sup", "noninferiority", "superiority")

_Z = NormalDist()


def _number(name: str, value, *, low: float | None = None, high: float | None = None,
            low_open: bool = True, high_open: bool = False) -> float:
    """숫자인지(불리언 제외)와 범위를 확인한다."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} 는 숫자여야 합니다: {value!r}")
    if low is not None and (value <= low if low_open else value < low):
        raise ValueError(f"{name} 범위 밖: {value!r}")
    if high is not None and (value >= high if high_open else value > high):
        raise ValueError(f"{name} 범위 밖: {value!r}")
    return float(value)


def _count(name: str, value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} 는 1 이상 정수여야 합니다: {value!r}")
    return value


def z_total(alpha: float, power: float, n_comparisons: int = 1) -> float:
    """z_{1−α'/2} + z_power, α' = α / n_comparisons."""
    return _Z.inv_cdf(1 - alpha / n_comparisons / 2) + _Z.inv_cdf(power)


def template_variance(discordance: float, template_corr: float, rep_corr: float, tasks_per_template: float,
                      reps: int) -> float:
    """문항 유형 하나가 차이 추정에 보태는 분산 (비율 단위)."""
    within = (rep_corr - template_corr) + (1 - rep_corr) / reps
    return discordance * (template_corr + (2 - 1 / tasks_per_template) * within / tasks_per_template)


def sample_size(margin_pp: float, alpha: float, power: float, p_base: float, *,
                discordance: float | None = None, template_corr: float | None = None, rep_corr: float | None = None,
                expected_diff_pp: float | None = None, tasks_per_template: float = DEFAULT_TASKS_PER_TEMPLATE,
                reps: int = DEFAULT_REPS, n_comparisons: int = 1, test: str = "ni_then_sup",
                available_templates: int | None = None) -> dict:
    """필요한 문항 유형 수.

    순서 인자 4개(margin_pp, alpha, power, p_base)는 기존 계약 그대로 (settings 기본값).
    나머지는 키워드 인자이며 넘기지 않으면 보수적 기본값을 쓴다.

    돌려주는 값:
        n_templates    필요한 문항 유형 수 (상한 없음)
        assumptions    계산에 쓴 값과 출처(default / given) — 리포트·사전 등록에 그대로 적는 용도
      아래는 available_templates 를 넘겼을 때만
        mde_pp         그 유형 수로 검정력 power 로 찾을 수 있는 최소 간격 %p
                       (우월성이면 실제 차이, 비열등성이면 마진 + 실제 차이)
        mde_range_pp   [가장 좋은 경우, mde_pp]. 넘기지 않은 상관이 0일 때부터 기본값일 때까지. 다 넘겼으면 두 값이 같음
                       (가정별 계산값이고 신뢰구간이 아님)
        power_if_equal [나쁜 경우, 좋은 경우] 두 후보의 실제 성공률이 같을 때 비열등성을 입증할 확률. 우월성 검정이면 None
    """
    margin_pp = _number("margin_pp", margin_pp, low=0, high=50)
    alpha = _number("alpha", alpha, low=0, high=0.2)
    power = _number("power", power, low=0, high=1, high_open=True)
    p_base = _number("p_base", p_base, low=0, high=1, high_open=True)
    tasks_per_template = _number("tasks_per_template", tasks_per_template, low=1, low_open=False)
    reps, n_comparisons = _count("reps", reps), _count("n_comparisons", n_comparisons)
    if test not in TESTS:
        raise ValueError(f"test 는 {', '.join(TESTS)} 중 하나입니다: {test!r}")

    rho_rep = 1.0 if rep_corr is None else _number("rep_corr", rep_corr, low=0, high=1, low_open=False)
    rho_template = rho_rep if template_corr is None else _number("template_corr", template_corr, low=0, high=1, low_open=False)
    if rho_template > rho_rep:
        raise ValueError(f"template_corr({rho_template}) 는 rep_corr({rho_rep}) 보다 클 수 없습니다")
    expected = 0.0 if expected_diff_pp is None else _number("expected_diff_pp", expected_diff_pp, low=-100, high=100)
    if discordance is None:
        p_cand = min(1.0, max(0.0, p_base + expected / 100))
        d = p_base * (1 - p_cand) + p_cand * (1 - p_base)
    else:
        d = _number("discordance", discordance, low=0, high=1)
    if test == "superiority":
        gap_pp = margin_pp if expected_diff_pp is None else expected
    else:
        gap_pp = margin_pp + expected
    if gap_pp <= 0:
        raise ValueError(f"찾으려는 차이가 0 이하입니다: {gap_pp!r}")

    z = z_total(alpha, power, n_comparisons)
    sd_pp = 100 * sqrt(template_variance(d, rho_template, rho_rep, tasks_per_template, reps))
    # 부동소수 오차로 126.0000001 → 127 이 되지 않게 반올림 후 올림
    n_templates = max(MIN_CONFIRMATORY_TEMPLATES, ceil(round((z * sd_pp / gap_pp) ** 2, 9)))

    def source(value):
        return "default" if value is None else "given"

    out = {
        "n_templates": n_templates,
        "assumptions": {
            "margin_pp": margin_pp, "alpha": alpha, "power": power, "p_base": p_base, "test": test,
            "alpha_per_comparison": alpha / n_comparisons, "n_comparisons": n_comparisons, "z_total": round(z, 4),
            "discordance": d, "template_corr": rho_template, "rep_corr": rho_rep, "expected_diff_pp": expected,
            "tasks_per_template": tasks_per_template, "reps": reps,
            "source": {"discordance": source(discordance), "template_corr": source(template_corr),
                       "rep_corr": source(rep_corr), "expected_diff_pp": source(expected_diff_pp)},
        },
    }
    if available_templates is not None:
        n = _count("available_templates", available_templates)
        best_rep = 0.0 if rep_corr is None else rho_rep
        best_template = 0.0 if template_corr is None else rho_template
        best_sd_pp = 100 * sqrt(template_variance(d, best_template, max(best_rep, best_template), tasks_per_template, reps))
        z_alpha = _Z.inv_cdf(1 - alpha / n_comparisons / 2)
        ses = (sd_pp / sqrt(n), min(best_sd_pp, sd_pp) / sqrt(n))   # (나쁜 경우, 좋은 경우)
        out["available_templates"] = n
        out["mde_pp"] = round(z * ses[0], 1)
        out["mde_range_pp"] = [round(z * ses[1], 1), round(z * ses[0], 1)]
        out["power_if_equal"] = (None if test == "superiority" else
                                 [round(_Z.cdf(margin_pp / se - z_alpha), 2) for se in ses])
    return out
