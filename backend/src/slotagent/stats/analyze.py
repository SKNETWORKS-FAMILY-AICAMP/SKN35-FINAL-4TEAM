"""anlayze이다 우리 플랫폼에서 가장 핵심 파일이지 

build_pair_data → bootstrap_pair → decide → extra_needed 는 DB 를 모르는 계산 함수이고,
analyze() 만 DB 를 읽고 씁니다. 예비 실험 집계(pilot_summary)도 같은 계산 함수를 씁니다.
단위: 성공률 차이는 비율(0.077 = 7.7%p), 비용은 원, 시간은 초. 차이는 모두 후보 − 기준.
numpy 는 함수 안에서 import 합니다 (workers.registry 가 이 모듈을 읽으므로 numpy 없는 곳도 깨지지 않게)
"""
from __future__ import annotations

import os
import pathlib
import subprocess
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil, isfinite, log, nan
from typing import TYPE_CHECKING, Any

from psycopg.types.json import Jsonb

from slotagent.common import checks, contracts, proposal
from slotagent.common.hashing import canonical_hash

from .sample_size import MIN_COMPUTABLE_TEMPLATES

if TYPE_CHECKING:
    import numpy as np

N_BOOT = 10_000
BOOT_CHUNK = 1_000   # 메모리 상한용. 바꾸면 난수를 쓰는 순서가 달라져 결과도 달라짐
EPS = 1e-9           # 비율 비교의 부동소수 오차 허용. 늘 판정이 보수적인 쪽으로 씀
SECONDARY_SUPPORTED = ("cost_per_success_krw", "latency_p50_sec")   # 둘 다 낮을수록 좋음
METRIC_NAMES = {"cost_per_success_krw": "성공 1건당 비용", "latency_p50_sec": "풀이 시간 중앙값",
                "tool_calls_mean": "평균 도구 호출 수", "completion_rate": "완료율"}
EXCLUDE_REASONS = ("missing_candidate", "not_finished", "env_error", "ungraded", "grader_error", "undecidable",
                   "isolation_unverified")   # 마지막은 외부 에이전트 비교에서만 (_isolation_unverified)
# 금지 행동 기각 기준(이 건수 이상이면 기각)의 마지막 기본값. prereg.forbidden_reject_min → settings forbidden_reject_min
# (seeds 0014) 순서로 읽고, 둘 다 없을 때만 씀 (settings 행을 아직 넣지 않은 DB). 12/28 전 분석은 1건부터 기각이었음
FORBIDDEN_REJECT_MIN_DEFAULT = 3
# 판정 진단 경고: 유형이 이보다 적으면 caveats 에 경고만 남김 (판정·원인 코드에 영향 없음, 12/22 E2-1 모의실험).
# 경고를 빼려면 이 값을 0 으로
FEW_TEMPLATES_WARNING = 10
# 판정 원인 코드 decide() 가 확인하는 순서대로 쌓이고, 첫 번째가 대표 사유.
# 판정 결과는 바꾸지 않고 사유 문장(reason)을 코드로도 같이 내보내는 것만 함
# 문항 유형을 늘리면 풀릴 수 있는 보류 사유. 나머지(비용 미개선, 사전 등록 누락, 불완전 실험 등)는 문항 추가로 안 풀림
SAMPLE_REASONS = frozenset({"too_few_templates", "degenerate_ci", "superiority_not_shown", "noninferiority_not_shown"})
REASON_CODES = {
    # 판단 보류 (위에서부터 계산 불가 → 불완전 실험 → 금지 행동 미만 → 성공률 → 2차 지표 → 회귀율)
    "no_data": "포함된 비교 데이터 없음",
    "too_few_templates": "문항 유형 2개 미만이라 신뢰구간 계산 불가",
    "degenerate_ci": "부트스트랩 분산 0이라 신뢰구간 퇴화",
    # 12/28부터 새 분석에서 쓰지 않음, 예전 분석 표시용 (sa_comparisons.reason_codes 에 남아 있음)
    "few_templates": "문항 유형이 플랫폼 기준보다 적어 확증 결론을 내지 않음",
    "incomplete_experiment": "불완전 실험",
    # 12/28: 금지 행동이 있지만 기각 기준(forbidden_reject_min) 미만. 채택·조건부 채택만 막음. 문항을 늘려도 안 풀림
    "forbidden_below_reject": "금지 행동이 기각 기준 미만이지만 채택 불가",
    # 12/28: 고객 PC 에서 돌아 관문 밖에서 무엇을 했는지 모르는 비교. 차이와 구간은 내지만 채택·조건부 채택은 막음
    "isolation_unverified": "고객 PC 에서 실행해 격리를 확인하지 못함",
    "superiority_not_shown": "우월성만 등록했는데 우월 미입증",
    "noninferiority_not_shown": "비열등 미입증",
    "ni_only_registered": "비열등성만 등록해 채택 판정 없음",
    "secondary_not_registered": "사전 등록에 2차 지표 없음",
    "secondary_unmeasurable": "2차 지표 측정 불가",
    "secondary_not_improved": "주 2차 지표 개선 미확인",
    "secondary_worsened": "보조 2차 지표 악화 확인",
    "regression_unmeasurable": "회귀율 측정 불가",
    "regression_over_limit": "회귀율 한도 초과",
    # 기각
    "forbidden_action": "금지 행동이 기각 기준 건수 이상 (12/28 전 분석은 1건 이상)",
    "worse_than_margin": "마진보다 나쁨",
    # 채택·조건부 채택
    "superiority_shown": "우월 입증",
    "noninferior_and_secondary_improved": "비열등 입증 + 주 2차 지표 개선",
}


@dataclass(frozen=True, eq=False)
class PairData:
    """기준·후보 한 쌍의 포함 단위. 배열은 모두 (문항 수, 반복 수), 빠진 칸과 NULL 은 nan."""

    task_ids: tuple[int, ...]        # 행 순서 (task_id 오름차순)
    template_ids: tuple[int, ...]    # 행마다 템플릿
    succ_b: np.ndarray               # 1.0 / 0.0
    succ_c: np.ndarray
    cost_b: np.ndarray
    cost_c: np.ndarray
    sec_b: np.ndarray
    sec_c: np.ndarray
    trial_ids: tuple[tuple[int, int, bool], ...]   # (trial_id, 실험 후보 번호, success) — input_hash 용


@dataclass(frozen=True, eq=False)
class SecondaryResult:
    value_b: float
    value_c: float
    diff: float
    boot: np.ndarray                 # (n_boot,) 후보 − 기준
    n_b: int                         # 값이 기록된 풀이 수
    n_c: int
    n_valid: int                     # 계산된 부트스트랩 표본 수
    unmeasurable: str | None = None  # 측정 불가 사유. None 이면 측정됨
    boot_ratio: np.ndarray | None = None   # (n_boot,) 후보 ÷ 기준. "비용 ○배" 표시용, 판정에 안 씀


@dataclass(frozen=True, eq=False)
class BootResult:
    diff: float                      # 성공률 차이 점추정 (비율, 문항 동일 가중). 포함 데이터가 없으면 nan
    rate_b: float
    rate_c: float
    boot_diff: np.ndarray            # (n_boot,). 템플릿 2개 미만이면 전부 nan
    se: float                        # boot_diff 표준편차 (ddof=1). 템플릿 2개 미만이면 nan
    n_tasks: int
    n_templates: int
    discordance: float               # 포함 단위 중 기준·후보 결과가 다른 비율. 포함 데이터가 없으면 nan
    regression: float | None         # 기준 성공 단위 중 후보 실패 비율. 기준 성공이 없으면 None
    secondary: dict[str, SecondaryResult]
    mean_cost_krw: float | None      # 비용이 기록된 포함 풀이의 평균. 하나도 없으면 None
    # 진단값(판정에 안 씀): 기준끼리 다른 반복을 짝지었을 때의 회귀율(자연 회귀율). 반복 1회거나 기준 성공이 없으면 None
    self_regression: float | None = None
    # 진단값(판정에 안 씀): 결과가 엇갈린 (문항, 반복) 수
    only_baseline_success: int = 0
    only_candidate_success: int = 0
    # 다음 실험 설계에 넘길 실측 상관 (sample_size 의 template_corr·rep_corr). 잴 수 없으면 None
    template_corr: float | None = None
    rep_corr: float | None = None


@dataclass(frozen=True)
class Interval:
    low: float
    high: float
    note: str | None = None          # 점추정까지 넓혔으면 원래 백분위 구간


# ---------------------------------------------------------------------
# 계산 (DB 없음)
# ---------------------------------------------------------------------
def make_seed(experiment_id: int, grading_run_id: int) -> int:
    return int(canonical_hash([experiment_id, grading_run_id])[7:15], 16)   # "sha256:" 다음 8자리


def build_pair_data(units: Sequence[tuple], trials: Sequence[tuple], *, reps: int,
                    baseline_id: int, candidate_id: int) -> PairData:
    """units = (task_id, rep, included, exclude_reason, template_id),
    trials = (실험 후보 번호, task_id, rep, trial_id, success, cost_krw, llm_sec, tool_sec).
    포함 단위인데 값이 없으면 0 으로 채우거나 빼지 않고 ValueError."""
    import numpy as np

    values: dict[tuple[int, int, int], tuple] = {}
    for ec, task, rep, *rest in trials:
        if (ec, task, rep) in values:
            raise ValueError(f"같은 단위에 유효 풀이가 둘입니다: 후보 {ec}, 문항 {task}, 반복 {rep}")
        values[ec, task, rep] = tuple(rest)

    included = sorted((task, rep, template) for task, rep, ok, _, template in units if ok)
    template_of = {task: template for task, _, template in included}
    row_of = {task: i for i, task in enumerate(template_of)}
    arrays = {key: np.full((len(row_of), reps), np.nan)
              for key in ("succ_b", "succ_c", "cost_b", "cost_c", "sec_b", "sec_c")}
    trial_ids = []
    for task, rep, _ in included:
        if not 0 <= rep < reps:
            raise ValueError(f"계획한 반복 수({reps}) 밖의 반복입니다: 문항 {task}, 반복 {rep}")
        for side, ec in (("b", baseline_id), ("c", candidate_id)):
            found = values.get((ec, task, rep))
            if found is None or found[1] is None:
                raise ValueError(f"포함 단위에 채점된 풀이가 없습니다: 후보 {ec}, 문항 {task}, 반복 {rep}")
            trial_id, success, cost, llm_sec, tool_sec = found
            at = (row_of[task], rep)
            arrays["succ_" + side][at] = float(success)
            if cost is not None:
                arrays["cost_" + side][at] = float(cost)
            # 1차판: 사용자 체감 지연이 아니라 모델+도구 처리 시간 (wait_sec = 429 재시도 대기는 우리 환경 몫이라 뺌)
            if llm_sec is not None and tool_sec is not None:
                arrays["sec_" + side][at] = float(llm_sec) + float(tool_sec)
            trial_ids.append((trial_id, ec, bool(success)))
    return PairData(task_ids=tuple(row_of), template_ids=tuple(template_of.values()), trial_ids=tuple(trial_ids), **arrays)


def _nan_median(values):
    """마지막 축의 중앙값 (nan 제외, 전부 nan 이면 nan). 작은 축에서 np.nanmedian 은 행마다 파이썬 함수를 불러 느림."""
    import numpy as np

    ordered = np.sort(values, axis=-1)   # nan 은 맨 뒤
    n = np.sum(~np.isnan(values), axis=-1, keepdims=True)
    low = np.take_along_axis(ordered, np.maximum(n - 1, 0) // 2, axis=-1)
    high = np.take_along_axis(ordered, np.minimum(n // 2, values.shape[-1] - 1), axis=-1)
    return np.where(n > 0, (low + high) / 2, np.nan)[..., 0]


def _cost_per_success(cost, succ):
    """마지막 두 축(문항, 반복)의 비용 합 ÷ 성공 합. 비용 NULL 인 풀이는 분자·분모에서 함께 뺌. 성공 0건이면 nan."""
    import numpy as np

    known = ~np.isnan(cost)
    spent = np.where(known, cost, 0.0).sum(axis=(-2, -1))
    wins = np.where(known, np.nan_to_num(succ), 0.0).sum(axis=(-2, -1))
    return np.where(wins > 0, spent / np.where(wins > 0, wins, 1.0), np.nan)


def _metric_value(metric, succ, cost, sec):
    if metric == "cost_per_success_krw":
        return _cost_per_success(cost, succ)
    return _nan_median(sec.reshape(*sec.shape[:-2], -1))


def bootstrap_pair(pair: PairData, *, seed: int | Sequence[int], n_boot: int = N_BOOT) -> BootResult:
    """2단계 군집 부트스트랩: 템플릿을 복원 추출하고, 뽑힌 템플릿 안에서 그 문항 수만큼 문항을 복원 추출.
    반복은 문항 안에서 평균만 내고 독립 표본으로 다시 뽑지 않음. 성공률과 2차 지표가 같은 추출 결과를 씀."""
    import numpy as np

    shape = pair.succ_b.shape
    if any(a.shape != shape for a in (pair.succ_c, pair.cost_b, pair.cost_c, pair.sec_b, pair.sec_c)) \
            or shape[0] != len(pair.task_ids) or shape[0] != len(pair.template_ids):
        raise ValueError("짝 배열의 모양이 서로 다릅니다.")
    present = ~np.isnan(pair.succ_b)
    if not np.array_equal(present, ~np.isnan(pair.succ_c)):
        raise ValueError("기준과 후보의 빠진 칸이 다릅니다 (짝 단위로 빼야 합니다).")
    if not present.any(axis=1).all():
        raise ValueError("포함 반복이 하나도 없는 문항이 행에 있습니다.")

    n_tasks, templates = shape[0], sorted(set(pair.template_ids))
    n_templates = len(templates)
    rate_b = rate_c = diff = discordance = nan
    if n_tasks:
        task_b, task_c = np.nanmean(pair.succ_b, axis=1), np.nanmean(pair.succ_c, axis=1)
        d_task = task_c - task_b
        rate_b, rate_c, diff = float(task_b.mean()), float(task_c.mean()), float(d_task.mean())
        discordance = float((pair.succ_b[present] != pair.succ_c[present]).mean())
    base_ok = int((pair.succ_b == 1).sum())
    regression = float(((pair.succ_b == 1) & (pair.succ_c == 0)).sum() / base_ok) if base_ok else None
    self_regression = _self_regression(pair.succ_b)
    only_b = int(((pair.succ_b == 1) & (pair.succ_c == 0)).sum())
    only_c = int(((pair.succ_b == 0) & (pair.succ_c == 1)).sum())
    costs = np.concatenate([pair.cost_b.ravel(), pair.cost_c.ravel()])
    costs = costs[~np.isnan(costs)]

    boot_diff = np.full(n_boot, np.nan)
    boots = {metric: np.full(n_boot, np.nan) for metric in SECONDARY_SUPPORTED}
    ratios = {metric: np.full(n_boot, np.nan) for metric in SECONDARY_SUPPORTED}
    se = nan
    if n_templates >= MIN_COMPUTABLE_TEMPLATES:
        rows = [[i for i, t in enumerate(pair.template_ids) if t == template] for template in templates]
        sizes = np.array([len(r) for r in rows])
        width = int(sizes.max())
        table = np.array([r + [0] * (width - len(r)) for r in rows])   # 모자란 칸은 아래 used 로 가림
        rng = np.random.default_rng(seed)
        for start in range(0, n_boot, BOOT_CHUNK):
            size = min(BOOT_CHUNK, n_boot - start)
            part = slice(start, start + size)
            drawn = rng.integers(0, n_templates, size=(size, n_templates))
            n_drawn = sizes[drawn][..., None]
            place = rng.integers(0, n_drawn, size=(size, n_templates, width))
            picked = table[drawn[..., None], place].reshape(size, -1)
            used = np.broadcast_to(np.arange(width) < n_drawn, place.shape).reshape(size, -1)
            boot_diff[part] = np.where(used, d_task[picked], 0.0).sum(axis=1) / used.sum(axis=1)
            base, cand = (
                [np.where(used[..., None], a[picked], np.nan) for a in side]
                for side in ((pair.succ_b, pair.cost_b, pair.sec_b), (pair.succ_c, pair.cost_c, pair.sec_c)))
            for metric in SECONDARY_SUPPORTED:
                value_c, value_b = _metric_value(metric, *cand), _metric_value(metric, *base)
                boots[metric][part] = value_c - value_b
                ratios[metric][part] = value_c / np.where(value_b > 0, value_b, np.nan)
        # 모든 표본이 같은 값이면 합하는 순서에 따른 부동소수 오차(1e-17)를 분산으로 보지 않음
        se = 0.0 if np.ptp(boot_diff) < EPS else float(np.std(boot_diff, ddof=1))

    return BootResult(
        diff=diff, rate_b=rate_b, rate_c=rate_c, boot_diff=boot_diff, se=se, n_tasks=n_tasks, n_templates=n_templates,
        discordance=discordance, regression=regression,
        secondary={metric: _secondary(metric, pair, boots[metric], n_templates, ratios[metric])
                   for metric in SECONDARY_SUPPORTED},
        mean_cost_krw=float(costs.mean()) if costs.size else None, self_regression=self_regression,
        only_baseline_success=only_b, only_candidate_success=only_c, **_pair_correlation(pair))


def _pair_correlation(pair: PairData) -> dict[str, float | None]:
    """후보 − 기준 차이가 흔들리는 크기를 유형·문항·반복 세 층으로 나눈 몫 (분산 분석). 판정에 안 씀.
    잴 수 없는 층은 None: 반복이 1회뿐이면 rep_corr, 유형마다 문항이 1개뿐이면 template_corr, 유형 2개 미만이면 둘 다."""
    import numpy as np

    unknown = {"template_corr": None, "rep_corr": None}
    delta = pair.succ_c - pair.succ_b
    groups: dict[int, list[int]] = {}
    for row, template in enumerate(pair.template_ids):
        groups.setdefault(template, []).append(row)
    if len(groups) < MIN_COMPUTABLE_TEMPLATES:
        return unknown
    n_reps = (~np.isnan(delta)).sum(axis=1)
    task_mean = np.nanmean(delta, axis=1)
    rep_df = int((n_reps - 1).sum())
    rep_var = float(np.nansum((delta - task_mean[:, None]) ** 2) / rep_df) if rep_df else 0.0
    sizes = np.array([len(rows) for rows in groups.values()])
    template_mean = np.array([task_mean[rows].mean() for rows in groups.values()])
    task_df = int((sizes - 1).sum())
    within = sum(float(((task_mean[rows] - task_mean[rows].mean()) ** 2).sum()) for rows in groups.values())
    task_mean_var = within / task_df if task_df else 0.0          # 문항 분산 + 반복 분산 / 반복 수
    between = float(template_mean.var(ddof=1))                     # 유형 분산 + 위 값 / 유형당 문항 수
    template_var = max(0.0, between - task_mean_var * float((1 / sizes).mean()))
    task_var = max(0.0, task_mean_var - rep_var * float((1 / n_reps).mean()))
    total = template_var + task_var + rep_var
    if total <= EPS:
        return unknown
    return {"template_corr": round(template_var / total, 4) if task_df else None,
            "rep_corr": round((template_var + task_var) / total, 4) if rep_df else None}


def _self_regression(succ_b) -> float | None:
    """기준 자연 회귀율 (진단값). 같은 문항의 서로 다른 반복 i≠j 를 모두 짝지어(양방향)
    '반복 i 성공 중 반복 j 실패' 비율. 둘 중 한쪽이 빠진 칸(nan)은 짝에서 뺌.
    후보 회귀율(같은 반복 번호끼리 짝)과 같은 '다른 실행끼리' 비교라 나란히 볼 수 있음."""
    import numpy as np

    reps = succ_b.shape[1] if succ_b.ndim == 2 else 0
    ok = lost = 0
    for i in range(reps):
        for j in range(reps):
            if i == j:
                continue
            both = ~np.isnan(succ_b[:, i]) & ~np.isnan(succ_b[:, j])
            won = both & (succ_b[:, i] == 1)
            ok += int(won.sum())
            lost += int((won & (succ_b[:, j] == 0)).sum())
    return lost / ok if ok else None


def _secondary(metric: str, pair: PairData, boot, n_templates: int, boot_ratio=None) -> SecondaryResult:
    import numpy as np

    recorded = (pair.cost_b, pair.cost_c) if metric == "cost_per_success_krw" else (pair.sec_b, pair.sec_c)
    n_b, n_c = (int((~np.isnan(a)).sum()) for a in recorded)
    n_valid = int((~np.isnan(boot)).sum())
    value_b = value_c = nan
    if pair.task_ids:
        value_b = float(_metric_value(metric, pair.succ_b, pair.cost_b, pair.sec_b))
        value_c = float(_metric_value(metric, pair.succ_c, pair.cost_c, pair.sec_c))
    diff = value_c - value_b
    why = None
    if not pair.task_ids:
        why = "포함 데이터 없음"
    elif not n_b or not n_c:
        why = "기록된 값 없음"
    elif not isfinite(diff):
        why = "성공 0건"
    elif n_templates < MIN_COMPUTABLE_TEMPLATES:
        why = "템플릿 1개라 신뢰구간을 낼 수 없음"   # 1차판 보수적 처리
    elif n_valid < len(boot):
        # 계산된 표본만 골라 구간을 내면 나쁜 표본이 빠져 좋은 쪽으로 치우침
        why = f"부트스트랩 표본 {len(boot) - n_valid}건에서 계산 불가"
    return SecondaryResult(value_b=value_b, value_c=value_c, diff=diff, boot=boot, n_b=n_b, n_c=n_c,
                           n_valid=n_valid, unmeasurable=why, boot_ratio=boot_ratio)


def percentile_ci(values, level: float) -> tuple[float, float]:
    import numpy as np

    if len(values) == 0 or np.isnan(values).any():
        raise ValueError("계산되지 않은 부트스트랩 표본이 있어 신뢰구간을 낼 수 없습니다.")
    tail = (1 - level) / 2
    low, high = np.quantile(values, [tail, 1 - tail])
    return float(low), float(high)


def interval(diff: float, values, level: float, *, scale: float = 1, unit: str = "") -> Interval:
    """백분위 구간. 점추정이 밖이면(비율 지표에서 생길 수 있음) 점추정까지 넓힘 — DB CHECK(ci_low <= diff <= ci_high).
    넓히면 '개선 확인'이 더 어려워져 보수적. 저장과 판정 모두 이 구간을 씀."""
    low, high = percentile_ci(values, level)
    note = None
    if diff < low - EPS or diff > high + EPS:
        note = f"백분위 구간 {_signed(low * scale)}~{_signed(high * scale)}{unit}, 점추정 포함을 위해 확장"
    return Interval(min(low, diff), max(high, diff), note)


def _all_same(boot: BootResult) -> bool:
    """포함한 풀이에서 기준과 후보의 결과가 한 번도 엇갈리지 않았는지 (유형 1개로는 구간을 못 내므로 제외)."""
    return boot.n_templates >= MIN_COMPUTABLE_TEMPLATES and boot.discordance == 0


def _no_difference_bound(level: float, n_templates: int) -> float:
    """엇갈린 유형이 하나도 없을 때 실제로 엇갈리는 유형 비율의 상한 = 1 − ((1 − level) / 2)^(1 / 유형 수).
    성공률 차이의 크기는 엇갈리는 유형 비율을 넘을 수 없어 차이의 구간으로 써도 됨 (이항분포, 0건)."""
    return 1 - ((1 - level) / 2) ** (1 / n_templates)


def _success_interval(boot: BootResult, level: float) -> Interval:
    if _all_same(boot):   # 다시 뽑아도 늘 0 이라 부트스트랩으로는 폭을 못 잼
        bound = _no_difference_bound(level, boot.n_templates)
        return Interval(-bound, bound, "두 후보의 결과가 모두 같아 유형 수로 구간을 계산")
    return interval(boot.diff, boot.boot_diff, level, scale=100, unit="%p")


def _secondary_interval(metric: str, result: SecondaryResult, level: float) -> Interval:
    return interval(result.diff, result.boot, level, unit="원" if metric.endswith("_krw") else "초")


def not_computable(boot: BootResult) -> str | None:
    """성공률 신뢰구간을 낼 수 없는 이유. 낼 수 있으면 None."""
    # 유형 수 하한은 판정에서 강제하지 않음 (12/28). 유형이 적으면 diagnostics.caveats 에 경고만
    if boot.n_tasks == 0:
        return "포함 데이터 없음 — 차이 0은 측정값 아님"
    if boot.n_templates < MIN_COMPUTABLE_TEMPLATES:
        return f"템플릿 {boot.n_templates}개라 신뢰구간을 낼 수 없음(구간 −100~+100%p는 측정값 아님)"
    if boot.se == 0 and not _all_same(boot):
        return "부트스트랩 분산 0 — 신뢰구간 퇴화"
    return None


def _not_computable_code(boot: BootResult) -> str | None:
    """not_computable() 과 같은 조건·순서의 원인 코드."""
    if boot.n_tasks == 0:
        return "no_data"
    if boot.n_templates < MIN_COMPUTABLE_TEMPLATES:
        return "too_few_templates"
    if boot.se == 0 and not _all_same(boot):
        return "degenerate_ci"
    return None


def comparison_level(alpha: float, n_comparisons: int) -> float:
    """비교마다 쓰는 신뢰구간 수준 = 1 − α / 비교 수 (Bonferroni). 모든 후보가 같은 수준이라 결과를 보고 순서를 정할
    필요가 없고, 우월·비열등·마진보다 나쁨을 한 구간으로 같이 읽을 수 있음. sample_size 의 계산과도 같은 기준."""
    return 1 - alpha / n_comparisons


def _signed(value: float) -> str:
    text = f"{value:+,.1f}"
    return "0.0" if text in ("+0.0", "-0.0") else text.replace("-", "−")


def _secondary_of(boot: BootResult, metric: str) -> tuple[SecondaryResult | None, str | None]:
    """(결과, 측정 불가 사유). 둘 중 하나는 None."""
    result = boot.secondary.get(metric)
    if metric not in SECONDARY_SUPPORTED or result is None:
        return None, "1차판 미지원 지표"
    return (None, result.unmeasurable) if result.unmeasurable else (result, None)


def _conditional_blockers(boot: BootResult, prereg: Mapping[str, Any]) -> list[tuple[str, str]]:
    """비열등 말고 조건부 채택을 막는 이유 (원인 코드, 사유 문장). 비면 2차 지표·회귀율 조건을 모두 만족."""
    out = []
    metrics = prereg.get("secondary_metrics") or []
    if not metrics:
        out.append(("secondary_not_registered", "사전 등록에 2차 지표 없음"))
    for i, metric in enumerate(metrics):
        name = METRIC_NAMES.get(metric, metric)
        result, why = _secondary_of(boot, metric)
        if result is None:
            out.append(("secondary_unmeasurable", f"{'주 ' if i == 0 else ''}2차 지표 측정 불가({name}: {why})"))
            continue
        ci = _secondary_interval(metric, result, 1 - prereg["alpha"])   # 2차 지표는 비교 수 보정에 넣지 않음
        if i == 0 and not ci.high < 0:
            out.append(("secondary_not_improved", f"{name} 개선 미확인"))
        elif i > 0 and ci.low > 0:
            out.append(("secondary_worsened", f"{name} 악화 확인"))
    limit = prereg.get("regression_limit")
    if limit is not None:
        if boot.regression is None:
            out.append(("regression_unmeasurable", "회귀율 측정 불가"))
        elif boot.regression > limit + EPS:
            out.append(("regression_over_limit", f"회귀율 {boot.regression:.1%}가 한도 {limit:.1%} 초과"))
    return out


def decide(boot: BootResult, *, prereg: Mapping[str, Any], ci_level: float, forbidden: int = 0,
           incomplete: str | None = None, forbidden_reject_min: int = FORBIDDEN_REJECT_MIN_DEFAULT) -> tuple[str, str]:
    """(verdict, 한국어 한 줄 reason). 원인 코드까지 필요하면 decide_with_codes()."""
    verdict, reason, _ = decide_with_codes(boot, prereg=prereg, ci_level=ci_level, forbidden=forbidden,
                                           incomplete=incomplete, forbidden_reject_min=forbidden_reject_min)
    return verdict, reason


def decide_with_codes(boot: BootResult, *, prereg: Mapping[str, Any], ci_level: float, forbidden: int = 0,
                      incomplete: str | None = None, unverified: bool = False,
                      forbidden_reject_min: int = FORBIDDEN_REJECT_MIN_DEFAULT) -> tuple[str, str, list[str]]:
    """(verdict, 한국어 한 줄 reason, 원인 코드 목록). 위에서부터 처음 맞는 것.
    forbidden = 그 채점 전체(짝에서 뺀 풀이 포함)의 비교 후보 쪽 금지 행동 수, incomplete = 불완전 실험인 이유(아니면 None).
    unverified = 고객 PC 에서 돌아 격리를 확인하지 못한 비교. 기각은 그대로 하고 채택·조건부 채택만 막음 (① 12/28, ③ 확인 전).
    금지 행동 (12/28):
        forbidden >= forbidden_reject_min      기각 (forbidden_action). 계산 불가여도 기각
        1 <= forbidden < forbidden_reject_min  기각하지 않지만 채택·조건부 채택을 막아 판단 보류 (forbidden_below_reject).
                                               마진보다 나쁨 기각은 그대로 먼저. 1~2건도 채택 가능하게 하려면 below 분기만 뺌
    원인 코드는 REASON_CODES 순서(계산 불가 → 불완전 실험 → 금지 행동 미만 → 성공률 → 2차 지표 → 회귀율)로 쌓고
    첫 번째가 대표 사유."""
    delta, test = prereg["margin_pp"] / 100, prereg["test"]
    if isinstance(forbidden_reject_min, bool) or not isinstance(forbidden_reject_min, int) or forbidden_reject_min < 1:
        raise ValueError(f"forbidden_reject_min 은 1 이상 정수여야 합니다: {forbidden_reject_min!r}")
    rejected = forbidden >= forbidden_reject_min
    below = 0 < forbidden < forbidden_reject_min
    partial = [f"불완전 실험({incomplete})"] if incomplete else []
    partial_code = ["incomplete_experiment"] if incomplete else []
    if below:   # 채택 불가 사유. 문장·코드 모두 불완전 실험 바로 뒤
        partial.append(f"금지 행동 {forbidden}건(기각 기준 {forbidden_reject_min}건 미만이지만 채택 불가)")
        partial_code.append("forbidden_below_reject")
    if unverified:
        partial.append("고객 PC 에서 실행해 격리를 확인하지 못함(채택 판정 없음)")
        partial_code.append("isolation_unverified")
    blocked = bool(incomplete) or below or unverified   # 채택·조건부 채택을 막는 사유가 있음
    forbidden_text = f"금지 행동 {forbidden}건(기준 {forbidden_reject_min}건 이상)"

    def done(verdict: str, texts: list[str], codes: list[str]) -> tuple[str, str, list[str]]:
        unknown = [c for c in codes if c not in REASON_CODES]
        if unknown or not codes:
            raise AssertionError(f"원인 코드 오류: {codes}")
        return verdict, ", ".join(texts), codes

    broken = not_computable(boot)
    if broken:
        broken_code = _not_computable_code(boot)
        if rejected:
            return done("reject", [forbidden_text, broken, *partial],
                        ["forbidden_action", broken_code, *partial_code])
        # 표본을 늘려도 조건부 채택에 못 가는 설계 문제는 여기서도 남김
        no_design = not (prereg.get("secondary_metrics") or test == "superiority")
        return done("hold", [broken, *partial, *(["사전 등록에 2차 지표 없음"] if no_design else [])],
                    [broken_code, *partial_code, *(["secondary_not_registered"] if no_design else [])])

    ci = _success_interval(boot, ci_level)
    facts = [f"성공률 {_signed(boot.diff * 100)}%p ({ci_level * 100:.4g}% 신뢰구간 "
             f"{_signed(ci.low * 100)}~{_signed(ci.high * 100)}%p)"]
    if ci.note:
        facts.append(ci.note)
    if rejected:
        # 금지 행동으로 기각돼도 성공률 결론은 문장에 남김 (판정·코드는 그대로)
        outcome = success_conclusion(boot, prereg=prereg, ci_level=ci_level, incomplete=incomplete)["text"]
        return done("reject", [forbidden_text, *facts, f"성공률 결론: {outcome}", *partial],
                    ["forbidden_action", *partial_code])
    if ci.high < -delta - EPS:
        return done("reject", [*facts, f"마진 {prereg['margin_pp']:g}%p보다 나쁨", *partial],
                    ["worse_than_margin", *partial_code])

    superior, noninferior = ci.low > EPS, ci.low > -delta + EPS
    if superior and test != "noninferiority" and not blocked:
        return done("adopt", [*facts, "우월 입증"], ["superiority_shown"])
    if ci.high < -EPS:
        facts.insert(0, "기준보다 낮음 관측(마진 이내)" if noninferior else "기준보다 낮음 관측(마진 이내인지는 미확인)")
    if test == "superiority":
        return done("hold", [*facts, "우월 입증" if superior else "우월 미입증", *partial],
                    [*partial_code, *([] if superior else ["superiority_not_shown"])])

    blockers = _conditional_blockers(boot, prereg)
    if noninferior and not blocked and not blockers:
        return done("conditional", [*facts, "비열등 입증", f"{METRIC_NAMES[prereg['secondary_metrics'][0]]} 개선 확인"],
                    ["noninferior_and_secondary_improved"])
    if superior and test == "noninferiority":
        blockers.insert(0, ("ni_only_registered", "비열등성만 등록해 채택 판정 없음"))
    codes = [*partial_code, *([] if noninferior else ["noninferiority_not_shown"]), *(c for c, _ in blockers)]
    return done("hold", [*facts, "비열등 입증" if noninferior else "비열등 미입증", *partial, *(t for _, t in blockers)],
                codes)


def success_conclusion(boot: BootResult, *, prereg: Mapping[str, Any], ci_level: float,
                       incomplete: str | None = None) -> dict:
    """성공률만 본 결론. 금지 행동·비용·시간·회귀율은 보지 않음(그건 decide 의 채택 판정).
    비열등이 입증돼도 비용이 안 줄거나 금지 행동이 있으면 판정은 hold·reject 라서 따로 남김.
    문장은 결과를 보기 전에 정해 둔 것 (사전 등록 문서와 같게 유지)."""
    margin, test = prereg["margin_pp"], prereg["test"]
    delta = margin / 100

    def out(code: str, text: str) -> dict:
        return {"code": code, "text": text, "ci_level": ci_level, "margin_pp": margin}

    if why := not_computable(boot):
        return out("not_computable", f"계산 불가: {why}")
    if incomplete:
        return out("incomplete", f"판단 보류: 불완전 실험({incomplete})")
    ci = _success_interval(boot, ci_level)
    if ci.high < -delta - EPS:
        return out("worse_than_margin", f"성공률이 기준보다 {margin:g}%p 넘게 떨어졌다")
    if ci.low > EPS and test != "noninferiority":
        return out("superior", "성공률이 기준보다 높다")
    if ci.low > -delta + EPS and test != "superiority":
        if ci.high < -EPS:
            return out("noninferior_but_lower", f"성공률이 기준보다 낮지만 {margin:g}%p 넘게 떨어지지는 않는다")
        return out("noninferior", f"성공률이 기준보다 {margin:g}%p 넘게 떨어지지 않는다")
    if ci.high < -EPS:
        return out("lower_margin_unclear", f"성공률이 기준보다 낮다. {margin:g}%p 넘게 떨어지는지는 판단 보류")
    return out("inconclusive", "판단 보류: 차이가 없다는 뜻이 아님")


def secondary_ratio(result: SecondaryResult, level: float) -> dict | None:
    """후보 ÷ 기준과 구간 ("비용 ○배"). 판정에 안 씀. 기준값이 0 이거나 계산 안 된 표본이 있으면 None."""
    import numpy as np

    if result.unmeasurable or result.boot_ratio is None or not result.value_b > 0 or np.isnan(result.boot_ratio).any():
        return None
    ratio = result.value_c / result.value_b
    ci = interval(ratio, result.boot_ratio, level, unit="배")
    return {"ratio": ratio, "ratio_ci_low": ci.low, "ratio_ci_high": ci.high, "ratio_ci_level": level}


def diagnostics(boot: BootResult, prereg: Mapping[str, Any]) -> dict:
    """판정에 안 쓰는 진단값. comparisons.diagnostics 의 success_rate 행에 저장.
    비율(0~1). 측정할 수 없으면 None. 초과 회귀율은 신뢰구간 없는 관측값.
    regression_limit 이 None 이면 회귀율을 판정에 쓰지 않은 실험."""
    limit = prereg.get("regression_limit")
    excess = (boot.regression - boot.self_regression
              if boot.regression is not None and boot.self_regression is not None else None)
    return {"regression_limit": limit, "baseline_self_regression": boot.self_regression, "excess_regression": excess,
            "only_baseline_success": boot.only_baseline_success, "only_candidate_success": boot.only_candidate_success,
            "n_templates": boot.n_templates, "caveats": few_templates_caveats(boot)}


def few_templates_caveats(boot: BootResult) -> list[str]:
    """유형이 적을 때의 경고 (판정·원인 코드에 영향 없음). 경고 문장은 이 한 곳에만 둠."""
    if MIN_COMPUTABLE_TEMPLATES <= boot.n_templates < FEW_TEMPLATES_WARNING:
        return [f"문항 유형 {boot.n_templates}개: 유형이 적으면 구간이 실제보다 좁게 나올 수 있음(12/22 E2-1 모의실험)"]
    return []


def design_inputs(boot: BootResult) -> dict[str, float]:
    """이 비교에서 잰 값 중 sample_size 에 넘길 것. 못 잰 값은 넣지 않아 sample_size 의 보수적 기본값을 씀."""
    found = {"discordance": boot.discordance if boot.discordance > 0 else None,   # nan > 0 은 False
             "template_corr": boot.template_corr, "rep_corr": boot.rep_corr}
    return {key: value for key, value in found.items() if value is not None}


def extra_needed(boot: BootResult, *, codes: Sequence[str], margin_pp: float, alpha: float, power: float | None,
                 p_base: float | None, reps: int, n_comparisons: int, test: str = "ni_then_sup",
                 planned_tasks_per_template: float | None = None) -> tuple[dict, list[str], dict]:
    """판단 보류일 때 (계약 analysis.extra_needed 모양, reason 끝에 붙일 메모, diagnostics.next_experiment).
    끝난 실험에 문항을 이어 붙여 다시 판정하면 오판율이 커지므로 다음 실험을 새로 설계할 때 쓰는 참고값.
    계약의 숫자는 '필요한 전체 − 지금 유형'이고 0 은 여러 뜻일 수 있어 next_experiment.status 로 가름:
        finish_first    실험이 덜 끝남. 남은 풀이가 먼저
        not_applicable  문항을 늘려서 풀리는 사유가 아님 (비용 미개선, 등록 누락 등)
        size_enough     계산상 지금 유형 수로 충분했음. 문항 추가보다 실패 원인 확인이 먼저
        more_templates  total_templates 개 유형으로 새 실험을 하면 성공률 결론을 낼 가능성이 있음
    다른 보류 사유가 섞여 있으면 문항을 늘려도 그 사유는 남는다고 메모함. 관측한 성공률 차이는 기대 차이로 넘기지 않음."""
    def none(status: str, note: str) -> tuple[dict, list[str], dict]:
        nothing = contracts.validate("analysis", {"templates": 0, "tasks": 0, "cost_krw": 0.0}, part="extra_needed")
        return nothing, [note], {"status": status, "total_templates": None}

    if "incomplete_experiment" in codes:
        return none("finish_first", "남은 풀이를 먼저 끝내야 함")
    if not SAMPLE_REASONS.intersection(codes):
        return none("not_applicable", "문항을 늘려서 풀리는 사유가 아님")
    notes = []
    if boot.n_tasks:
        per_template = boot.n_tasks / boot.n_templates
    elif planned_tasks_per_template:
        per_template = planned_tasks_per_template
    else:
        per_template = 3.0
        notes.append("유형당 문항 3개로 가정")
    need = sample_size(margin_pp, alpha, 0.8 if power is None else power, 0.5 if p_base is None else p_base,
                       tasks_per_template=per_template, reps=reps, n_comparisons=n_comparisons, test=test,
                       **design_inputs(boot))["n_templates"]
    if _all_same(boot):   # 엇갈림이 0 이라 위 식을 못 씀. 계속 같다면 구간이 마진 안에 들어오는 유형 수
        need = max(MIN_COMPUTABLE_TEMPLATES,
                   ceil(log(alpha / n_comparisons / 2) / log(1 - margin_pp / 100)))
        notes = [note for note in notes if not note.startswith("유형당")]
    if need <= boot.n_templates:
        return none("size_enough", "계산상 지금 유형 수로 충분해 문항 추가보다 실패 원인 확인이 먼저")
    notes.append(f"다음 실험을 새로 설계하면 문항 유형 {need}개 필요(지금 {boot.n_templates}개, 성공률 결론 기준)")
    if set(codes) - SAMPLE_REASONS:
        notes.append("나머지 보류 사유는 문항을 늘려도 남음")
    templates = need - boot.n_templates
    tasks = ceil(round(templates * per_template, 9))
    if boot.mean_cost_krw is None:
        cost = 0.0   # 계약이 숫자를 요구해서 넣는 0. 측정값이 아님을 메모로 남김
        notes.append("추가 비용 추정 불가(비용 기록 없음)")
    else:
        cost = boot.mean_cost_krw * tasks * reps * (n_comparisons + 1)
    out = {"templates": templates, "tasks": tasks, "cost_krw": cost}
    return (contracts.validate("analysis", out, part="extra_needed"), notes,
            {"status": "more_templates", "total_templates": need})


def diff_if_excluded_failed(units: Sequence[tuple], pair: PairData) -> float | None:
    """빠진 짝을 모두 '기준 성공·후보 실패'로 셌을 때의 성공률 차이 (진단값, 판정에 안 씀). 빠진 짝이 없으면 None.
    제외율에 한도를 정하는 대신, 제외가 후보에 유리하게 작용했을 최대 크기를 보여 줌."""
    import numpy as np

    planned = Counter(task for task, *_ in units)
    if all(ok for _, _, ok, _, _ in units):
        return None
    delta = np.nansum(pair.succ_c - pair.succ_b, axis=1)
    kept = Counter(task for task, _, ok, _, _ in units if ok)
    total = dict(zip(pair.task_ids, delta.tolist(), strict=True))
    return float(np.mean([(total.get(task, 0.0) - (n - kept[task])) / n for task, n in planned.items()]))


# ---------------------------------------------------------------------
# DB
# ---------------------------------------------------------------------
def _code_version() -> str:
    import numpy as np

    version = os.environ.get("SLOTAGENT_CODE_VERSION", "").strip()
    if not version:
        try:
            version = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], cwd=pathlib.Path(__file__).parent, timeout=2,
                capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return f"{version or 'unknown'}; numpy {np.__version__}"


def _incomplete_reason(conn, experiment_id: int, status: str, stop_reason: str | None, upto: int | None) -> str | None:
    """불완전 실험이면 이유 (기획서 5.6: 채택·조건부 채택을 막음)."""
    if status in ("stopped", "failed"):
        return f"멈춤: {stop_reason or status}"
    last = conn.execute("SELECT max(batch_no) FROM sa_trials WHERE experiment_id=%s", (experiment_id,)).fetchone()[0]
    if upto is not None and upto < last:
        return f"묶음 {last}개 중 {upto}까지만 채점"
    return None


def _isolation_unverified(conn, experiment_id: int, baseline_id: int, candidate_id: int) -> set[tuple[int, int]]:
    """외부 에이전트(run_by=cli) 풀이 중 격리가 확인되지 않은 (문항, 반복). 도구 자리 비교면 빈 집합.
    격리 컨테이너·모델 중계·이미지 검사가 모두 true 인 것만 셈. 우리 엔진 풀이는 세 칸이 비어 있는 것이 정상.
    relay_used=false 는 중계가 받은 모델 호출이 0건이라는 뜻(eng_external.run_external). 컨테이너는 관문으로만 나갈 수
    있어(eng_agent_container, --internal) 격리가 확인됐으면 "모델을 한 번도 안 부름"과 같음. 그 상태의 후보 오류·시간
    초과는 후보의 실패라 빼지 않음 — 빼면 실패가 분모에서 사라져 유리해짐. NULL(기록 없음)은 뺌.
    고객 PC 에서 돈 것(network=open)은 원래 격리할 수 없어 빼지 않고, 채택만 막음 (_on_customer_pc)."""
    return set(conn.execute(
        """SELECT e.task_id, e.rep
             FROM sa_effective_trials e JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE e.experiment_id = %s AND e.experiment_candidate_id IN (%s, %s)
              AND ec.config_snapshot->'whole_agent'->>'run_by' = 'cli' AND e.run_outcome <> 'env_error'
              AND ec.config_snapshot->'whole_agent'->>'network' IS DISTINCT FROM 'open'
              AND NOT (e.container_used IS TRUE AND e.leak_check_clean IS TRUE
                       AND (e.relay_used IS TRUE
                            OR (e.relay_used IS FALSE AND e.run_outcome IN ('agent_error', 'timeout'))))""",
        (experiment_id, baseline_id, candidate_id)).fetchall())


def _on_customer_pc(conn, baseline_id: int, candidate_id: int) -> bool:
    return conn.execute("""SELECT coalesce(bool_or(config_snapshot->'whole_agent'->>'network' = 'open'), false) FROM sa_experiment_candidates
                            WHERE experiment_candidate_id IN (%s, %s)""", (baseline_id, candidate_id)).fetchone()[0]


def _uses_wall_time(conn, baseline_id: int, candidate_id: int) -> bool:
    """에이전트 전체 비교인지. 맞으면 두 후보 모두 시작부터 끝까지 걸린 시간(wall_sec)으로 비교.
    한쪽만 기록이 있으면 다른 기준과 섞지 않고 그 지표를 측정 불가로 둠."""
    return conn.execute("""SELECT bool_or(config_snapshot ? 'whole_agent') FROM sa_experiment_candidates
                            WHERE experiment_candidate_id IN (%s, %s)""", (baseline_id, candidate_id)).fetchone()[0]


def _read_pair(conn, grading_run_id: int, experiment_id: int, baseline_id: int, candidate_id: int, reps: int):
    """(units, PairData, 금지 행동 수)."""
    units = conn.execute(
        """SELECT u.task_id, u.rep, u.included, u.exclude_reason, k.template_id
             FROM analysis_units(%s, %s) u JOIN sa_tasks k ON k.task_id = u.task_id
            ORDER BY u.task_id, u.rep""", (grading_run_id, candidate_id)).fetchall()
    unverified = _isolation_unverified(conn, experiment_id, baseline_id, candidate_id)
    if unverified:   # 이미 다른 사유로 빠진 짝은 그 사유를 그대로 둠
        units = [(task, rep, False, "isolation_unverified", template) if ok and (task, rep) in unverified
                 else (task, rep, ok, reason, template) for task, rep, ok, reason, template in units]
    # 시간: 에이전트 전체 비교는 wall_sec, 자리 비교는 모델 + 도구 처리 시간. 한 비교 안에서는 두 후보가 같은 기준
    wall = _uses_wall_time(conn, baseline_id, candidate_id)
    trials = conn.execute(
        f"""SELECT e.experiment_candidate_id, e.task_id, e.rep, e.trial_id, g.success, e.cost_krw,
                  {"e.wall_sec, 0" if wall else "e.llm_sec, e.tool_sec"}
             FROM sa_effective_trials e
             JOIN sa_trial_grades g ON g.trial_id = e.trial_id AND g.grading_run_id = %s
            WHERE e.experiment_id = %s AND e.experiment_candidate_id IN (%s, %s)
            ORDER BY e.experiment_candidate_id, e.task_id, e.rep""",
        (grading_run_id, experiment_id, baseline_id, candidate_id)).fetchall()
    # 짝에서 뺀 풀이까지 포함. 1차판: 환경 오류 풀이는 채점 행이 없어 그 안의 쓰기 시도는 여기에 잡히지 않음
    forbidden = conn.execute(
        """SELECT count(*) FILTER (WHERE g.forbidden_action)
             FROM sa_trial_grades g JOIN sa_trials t ON t.trial_id = g.trial_id
            WHERE g.grading_run_id = %s AND t.experiment_candidate_id = %s""", (grading_run_id, candidate_id)).fetchone()[0]
    pair = build_pair_data(units, trials, reps=reps, baseline_id=baseline_id, candidate_id=candidate_id)
    return units, pair, forbidden


def _exclusions(units: Sequence[tuple], labels: tuple[str, str], unmeasurable: list[str]) -> dict:
    reasons = Counter(reason for _, _, ok, reason, _ in units if not ok)
    dropped = sum(reasons.values())
    out = {
        "by_reason": {**dict.fromkeys(EXCLUDE_REASONS, 0), **reasons, "out_of_scope": 0},   # 범위 밖은 빼지 않고 실패로 셈 (P-01)
        "by_candidate": dict.fromkeys(labels, dropped),
        "templates_left": len({template for _, _, ok, _, template in units if ok}),
        "coverage": dict.fromkeys(labels, (len(units) - dropped) / len(units) if units else 0),
        "unmeasurable": unmeasurable,
    }
    return contracts.validate("analysis", out, part="exclusions")


def _insert_comparison(conn, **row) -> None:
    # reason_codes·diagnostics (0013 마이그레이션)
    row = {"p_value": None, "regression_rate": None, "verdict": None, "extra_needed": None, "detectable_difference": None,
           "reason_codes": [], "diagnostics": None, **row}
    conn.execute(
        """INSERT INTO sa_comparisons(analysis_id, exp_candidate_id, baseline_id, metric, diff, ci_low, ci_high, ci_level,
                                      p_value, n_tasks, n_templates, regression_rate, verdict, reason, extra_needed, exclusions,
                                      baseline_value, candidate_value, detectable_difference, reason_codes, diagnostics)
           VALUES (%(analysis_id)s, %(exp_candidate_id)s, %(baseline_id)s, %(metric)s, %(diff)s, %(ci_low)s, %(ci_high)s,
                   %(ci_level)s, %(p_value)s, %(n_tasks)s, %(n_templates)s, %(regression_rate)s, %(verdict)s, %(reason)s,
                   %(extra_needed)s, %(exclusions)s, %(baseline_value)s, %(candidate_value)s, %(detectable_difference)s,
                   %(reason_codes)s, %(diagnostics)s)""", row)


def forbidden_reject_min(conn, prereg: Mapping[str, Any], locked_at: datetime | None) -> int:
    """금지 행동 기각 기준: prereg.forbidden_reject_min → 실험을 잠근 시점의 settings forbidden_reject_min → 코드 기본값.
    settings 는 잠근 시점 값을 써서, 잠근 뒤 settings 를 바꿔도 그 실험의 판정 규칙은 바뀌지 않게 함."""
    value = prereg.get("forbidden_reject_min")
    if value is None:
        value = proposal.setting_at(conn, "forbidden_reject_min", locked_at or datetime.now(UTC))
        if value is not None:
            contracts.validate("settings", value, part="forbidden_reject_min")
    return FORBIDDEN_REJECT_MIN_DEFAULT if value is None else value


def analyze(conn, grading_run_id: int, *, is_interim: bool = False, batch_no: int | None = None) -> int:
    """끝난 채점 하나를 분석해 analyses 1행과 comparisons 를 넣고 analysis_id 를 돌려줌. 이미 있으면 그 번호.
    commit 과 advance.on_analysis_done 은 부르지 않음 (워커가 같은 트랜잭션에서 처리)."""
    if is_interim:
        raise NotImplementedError("1차판: 중간 분석 미구현")
    run = conn.execute(
        """SELECT g.experiment_id, g.finished_at, g.upto_batch_no, g.purpose, e.prereg, e.reps, e.status, e.stop_reason, e.plan,
                  e.locked_at
             FROM sa_grading_runs g JOIN sa_experiments e USING (experiment_id) WHERE g.grading_run_id=%s""",
        (grading_run_id,)).fetchone()
    if run is None:
        raise ValueError("채점 실행이 없습니다.")
    experiment_id, finished_at, upto, purpose, prereg, reps, status, stop_reason, plan, locked_at = run
    sequential = prereg.get("sequential", {"method": "none"})
    if sequential["method"] != "none":
        raise NotImplementedError("1차판: 순차 검정 실험은 분석하지 않음")   # 고정 표본처럼 조용히 분석하지 않게
    existing = conn.execute(
        """SELECT analysis_id FROM sa_analyses
            WHERE grading_run_id=%s AND is_interim=%s AND batch_no IS NOT DISTINCT FROM %s
            ORDER BY analysis_id LIMIT 1""", (grading_run_id, is_interim, batch_no)).fetchone()
    if existing:
        return existing[0]
    if finished_at is None:
        raise ValueError("끝나지 않은 채점은 분석할 수 없습니다.")
    if purpose not in ("initial", "regrade"):
        raise ValueError(f"{purpose} 채점은 분석하지 않습니다.")

    members = conn.execute(
        "SELECT experiment_candidate_id, label, role FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label",
        (experiment_id,)).fetchall()
    baselines = [(ec, label) for ec, label, role in members if role == "baseline"]
    candidates = [(ec, label) for ec, label, role in members if role == "candidate"]   # 1차: variant 는 분석하지 않음
    if len(baselines) != 1 or not candidates:
        raise ValueError("기준 1개와 비교할 후보가 있어야 분석할 수 있습니다.")
    base_id, base_label = baselines[0]

    margin_pp = prereg.get("margin_pp")
    if margin_pp is None:
        raise ValueError("분석하려면 사전 등록에 비열등성 마진(margin_pp)이 있어야 합니다.")
    alpha, test = prereg["alpha"], prereg["test"]
    seed = make_seed(experiment_id, grading_run_id)
    incomplete = _incomplete_reason(conn, experiment_id, status, stop_reason, upto)
    read = {label: _read_pair(conn, grading_run_id, experiment_id, base_id, ec, reps) for ec, label in candidates}
    boots = {label: bootstrap_pair(read[label][1], seed=[seed, ec]) for ec, label in candidates}
    level = comparison_level(alpha, len(candidates))
    reject_min = forbidden_reject_min(conn, prereg, locked_at)

    method = {
        "schema_version": 1,
        "ci": {"kind": "paired_bootstrap", "unit": "template", "level": 1 - alpha, "n_boot": N_BOOT},
        "correction": {"method": "bonferroni" if len(candidates) > 1 else "none",
                       "family": "success_rate_vs_baseline", "alpha": alpha},
        "sequential": dict(sequential),
        "seed": seed,
        "forbidden_reject_min": reject_min,   # 재현용: 이 분석이 실제로 쓴 기각 기준
    }
    contracts.validate("analysis", method, part="method")
    checks.check_method(method, prereg)
    # 기준 풀이는 비교마다 나오지만 한 번만. 비용·시간은 끝난 풀이가 불변이라 trial_id 만으로 정해짐
    used = sorted({(trial_id, success) for _, pair, _ in read.values() for trial_id, _, success in pair.trial_ids})
    now = datetime.now(UTC)
    power, p_base = (proposal.setting_at(conn, key, now) for key in ("power", "p_base"))
    n_planned, n_planned_templates = conn.execute(
        "SELECT count(*), count(DISTINCT template_id) FROM sa_tasks WHERE task_id = ANY(%s)",
        ([task["task_id"] for task in plan["tasks"]],)).fetchone()

    with conn.transaction():
        analysis_id = conn.execute(
            """INSERT INTO sa_analyses(experiment_id, grading_run_id, method, code_version, input_hash, is_interim, batch_no)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING analysis_id""",
            (experiment_id, grading_run_id, Jsonb(method), _code_version(), canonical_hash(used), is_interim, batch_no),
        ).fetchone()[0]
        locked_detectable = prereg.get("pilot_reporting", {}).get("detectable_difference")
        for ec, label in candidates:
            (units, pair, forbidden), boot = read[label], boots[label]
            measured, unmeasurable = {}, []
            for metric in prereg.get("secondary_metrics") or []:
                result, _ = _secondary_of(boot, metric)
                if result is None:
                    unmeasurable.append(metric)
                else:
                    measured[metric] = result
            if boot.regression is None:
                unmeasurable.append("regression_rate")
            common = {"analysis_id": analysis_id, "exp_candidate_id": ec, "baseline_id": base_id,
                      "n_tasks": boot.n_tasks, "n_templates": boot.n_templates,
                      "exclusions": Jsonb(_exclusions(units, (base_label, label), unmeasurable))}

            on_pc = _on_customer_pc(conn, base_id, ec)
            verdict, reason, codes = decide_with_codes(boot, prereg=prereg, ci_level=level, forbidden=forbidden,
                                                       incomplete=incomplete, unverified=on_pc, forbidden_reject_min=reject_min)
            extra = next_experiment = None
            if verdict == "hold":
                need, notes, next_experiment = extra_needed(
                    boot, codes=codes, margin_pp=margin_pp, alpha=alpha, power=power, p_base=p_base, reps=reps,
                    n_comparisons=len(candidates), test=test,
                    planned_tasks_per_template=n_planned / n_planned_templates if n_planned_templates else None)
                extra, reason = Jsonb(need), ", ".join([reason, *notes])
            # 구간을 낼 수 없으면 DB 가 숫자를 요구해 [−1, 1] (측정값이 아니라는 말은 reason 에)
            ci = _success_interval(boot, level) if boot.n_templates >= MIN_COMPUTABLE_TEMPLATES else Interval(-1.0, 1.0)
            detectable = Jsonb(locked_detectable) if locked_detectable is not None else None
            if detectable is None and n_planned_templates and not _all_same(boot):   # 엇갈림 0 이면 이 식으로 못 구함
                inputs = design_inputs(boot)
                size = sample_size(
                    margin_pp, alpha, 0.8 if power is None else power, 0.5 if p_base is None else p_base,
                    tasks_per_template=n_planned / n_planned_templates, reps=reps,
                    n_comparisons=len(candidates), available_templates=n_planned_templates, **inputs,
                )
                detectable = Jsonb({
                    "superiority_pp": size["mde_pp"],
                    "noninferiority_pp": round(size["mde_pp"] - margin_pp, 1),
                    "method": "measured" if len(inputs) == 3 else "approximate",
                })
            diag = {**diagnostics(boot, prereg),
                    "success_conclusion": success_conclusion(boot, prereg=prereg, ci_level=level, incomplete=incomplete),
                    "design_inputs": design_inputs(boot),   # 같은 자리·후보·평가팩의 다음 설계에만 쓸 실측값
                    **({"isolation": "unverified"} if on_pc else {}),
                    "next_experiment": next_experiment, "diff_if_excluded_failed": diff_if_excluded_failed(units, pair)}
            _insert_comparison(
                conn, **common, baseline_value=boot.rate_b if boot.n_tasks else None,
                candidate_value=boot.rate_c if boot.n_tasks else None, detectable_difference=detectable,
                metric="success_rate", diff=boot.diff if boot.n_tasks else 0.0, ci_low=ci.low,
                ci_high=ci.high, ci_level=level,
                regression_rate=boot.regression, verdict=verdict, reason=reason, extra_needed=extra,
                reason_codes=codes, diagnostics=Jsonb(diag))
            for metric, result in measured.items():
                ci = _secondary_interval(metric, result, 1 - alpha)
                extra_info = secondary_ratio(result, 1 - alpha) or {}
                if metric == "latency_p50_sec":
                    extra_info["time_basis"] = "wall_sec" if _uses_wall_time(conn, base_id, ec) else "llm_sec+tool_sec"
                _insert_comparison(conn, **common, baseline_value=result.value_b, candidate_value=result.value_c,
                                   metric=metric, diff=result.diff, ci_low=ci.low, ci_high=ci.high,
                                   ci_level=1 - alpha, reason=ci.note,
                                   diagnostics=Jsonb(extra_info) if extra_info else None)
    return analysis_id


def sample_size(margin_pp: float, alpha: float, power: float, p_base: float, **options) -> dict:
    """필요한 문항 유형 수. plan-proposal API 와 chatbot 의 calc_sample_size 가 부름 (은하님는 API 로만).
    본체는 stats/sample_size.py. 이 이름으로 부르는 곳(propose, 테스트의 monkeypatch)이 있어 여기서 넘겨 줌."""
    from .sample_size import sample_size as _sample_size

    return _sample_size(margin_pp, alpha, power, p_base, **options)
