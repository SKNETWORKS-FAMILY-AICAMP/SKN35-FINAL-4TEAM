"""필요한 문항 유형 수와 구별 가능한 최소 차이

부르는 곳: common.proposal.propose (plan-proposal API · chatbot calc_sample_size).
결과는 저장하지 않음.

짝 비교 설계 기준. 같은 문항을 기준·후보가 함께 풀기 때문에
차이를 만드는 것은 결과가 엇갈린 풀이뿐이다.

    엇갈림 비율        d = p10 + p01 (A만 성공 + B만 성공)
    풀이 1개당 분산    ≈ d (정확히는 d − (p01 − p10)²)
    필요 풀이 단위 수  n_units = (z_{1−α/2} + z_power)² × d / (margin + expected_diff)²
    필요 문항 유형 수  n_templates = n_units × design_effect / (유형당 문항 수 × 반복 수)

- z는 양측 α/2를 사용한다.
  후보가 여럿이면 α/n_comparisons를 사용한다
  (Holm의 첫 단계와 같음).

- design_effect는 같은 문항 유형 내 결과의 상관 등으로 인해
  성공률 차이 추정량의 분산이 커지는 배수이다.
  (군집 구조를 반영한 추정량의 분산 ÷ 같은 수의 풀이를
  독립으로 가정했을 때의 추정량의 분산).

- 실측값이 없으면 다음 계획용 가정값을 사용한다.
  모든 실험 조건에서 보수적이라고 보장하지는 않는다.

    discordance → 2 × p_base × (1 − p_base)
        A·B의 성공률이 같고 결과가 서로 독립이라고 가정.

    design_effect → 3.2
        11/18 연습 실험에서 얻은 신뢰구간 너비 비율 기반 임시 근사값.
        모든 모델·자리에서 보수적이라고 보장할 수 없음.

    expected_diff_pp → 0
        후보가 더 나을 것이라는 기대를 넣지 않음.

- 현재 1차판은 반복을 독립 풀이처럼 계산한다.
  반복 간 상관이 강하면 필요한 문항 유형 수를 과소 추정할 수 있다.
  본 실험 사전 등록 전 실측 표준편차 경로와
  반복을 1회로 세는 근사 경로를 추가할 예정이다.

- 필요한 문항 유형 수에 상한을 두지 않는다.
  남은 유형이 모자라면 propose가 있는 만큼 쓰고 경고한다.

- 잘못된 입력은 ValueError.
  NotImplementedError를 내면 propose가 파일럿 계획으로 바꾸므로
  사용하지 않는다.
"""

from __future__ import annotations

from math import ceil, isfinite, sqrt
from statistics import NormalDist

DEFAULT_DESIGN_EFFECT = 3.2
DEFAULT_TASKS_PER_TEMPLATE = 3.0
DEFAULT_REPS = 3
MIN_TEMPLATES = 2   # 유형 단위 부트스트랩이 의미를 가지려면 최소 2개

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


def z_total(alpha: float, power: float, n_comparisons: int = 1) -> float:
    """z_{1−α'/2} + z_power, α' = α / n_comparisons."""
    return _Z.inv_cdf(1 - alpha / n_comparisons / 2) + _Z.inv_cdf(power)


def sample_size(margin_pp: float, alpha: float, power: float, p_base: float, *,
                discordance: float | None = None, design_effect: float | None = None,
                expected_diff_pp: float | None = None, tasks_per_template: float = DEFAULT_TASKS_PER_TEMPLATE,
                reps: int = DEFAULT_REPS, n_comparisons: int = 1,
                available_templates: int | None = None) -> dict:
    """필요한 문항 유형 수.

    순서 인자 4개(margin_pp, alpha, power, p_base)는 기존 계약 그대로 (settings 기본값).
    나머지는 키워드 인자이며 넘기지 않으면 보수적 기본값을 쓴다.

    돌려주는 값:
        n_templates   필요한 문항 유형 수 (상한 없음)
        mde_pp        available_templates 를 넘겼을 때만. 그 유형 수로 검정력 power 로 입증할 수 있는
                      최소 간격 %p (비열등성이면 '마진 + 실제 차이', 우월성이면 '실제 차이')
        assumptions   계산에 쓴 값과 출처(default / given) — 리포트·사전 등록에 그대로 적는 용도
    """
    margin_pp = _number("margin_pp", margin_pp, low=0, high=50)
    alpha = _number("alpha", alpha, low=0, high=0.2)
    power = _number("power", power, low=0, high=1, high_open=True)
    p_base = _number("p_base", p_base, low=0, high=1, high_open=True)
    tasks_per_template = _number("tasks_per_template", tasks_per_template, low=1, low_open=False)
    if isinstance(reps, bool) or not isinstance(reps, int) or reps < 1:
        raise ValueError(f"reps 는 1 이상 정수여야 합니다: {reps!r}")
    if isinstance(n_comparisons, bool) or not isinstance(n_comparisons, int) or n_comparisons < 1:
        raise ValueError(f"n_comparisons 는 1 이상 정수여야 합니다: {n_comparisons!r}")

    d = 2 * p_base * (1 - p_base) if discordance is None else _number("discordance", discordance, low=0, high=1)
    de = DEFAULT_DESIGN_EFFECT if design_effect is None else _number("design_effect", design_effect, low=1, low_open=False)
    expected = 0.0 if expected_diff_pp is None else _number("expected_diff_pp", expected_diff_pp, low=-100, high=100)
    gap_pp = margin_pp + expected
    if gap_pp <= 0:
        raise ValueError(f"margin_pp + expected_diff_pp 가 0 이하입니다: {gap_pp!r}")

    z = z_total(alpha, power, n_comparisons)
    units_per_template = tasks_per_template * reps
    n_units = z * z * d / (gap_pp / 100) ** 2
    # 부동소수 오차로 126.0000001 → 127 이 되지 않게 반올림 후 올림
    n_templates = max(MIN_TEMPLATES, ceil(round(n_units * de / units_per_template, 9)))

    out = {
        "n_templates": n_templates,
        "assumptions": {
            "margin_pp": margin_pp, "alpha": alpha, "power": power, "p_base": p_base,
            "alpha_per_comparison": alpha / n_comparisons, "n_comparisons": n_comparisons,
            "z_total": round(z, 4),
            "discordance": d, "design_effect": de, "expected_diff_pp": expected,
            "tasks_per_template": tasks_per_template, "reps": reps,
            "source": {
                "discordance": "default" if discordance is None else "given",
                "design_effect": "default" if design_effect is None else "given",
                "expected_diff_pp": "default" if expected_diff_pp is None else "given",
            },
        },
    }
    if available_templates is not None:
        if isinstance(available_templates, bool) or not isinstance(available_templates, int) or available_templates < 1:
            raise ValueError(f"available_templates 는 1 이상 정수여야 합니다: {available_templates!r}")
        se = sqrt(d * de / (available_templates * units_per_template))
        out["mde_pp"] = round(z * se * 100, 1)
        out["available_templates"] = available_templates
    return out
