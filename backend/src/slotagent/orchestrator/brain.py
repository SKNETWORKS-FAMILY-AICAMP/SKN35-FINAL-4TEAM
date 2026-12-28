"""오케스트레이터의 LLM 부분: 목표 정리·후보 고른 이유·결과 설명. common/llm.py 의 ChatModel 로만 부릅니다.

숫자는 만들지 않습니다. 후보 ID 는 그래프가 거른 목록 안에서만 쓰고, 설명의 숫자는 모델이 {자리} 로만 쓰고 코드가 DB 값으로 채웁니다.
"""

from __future__ import annotations

import datetime
import decimal
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field

from slotagent.common.llm import ChatModel, ModelError, Price
from slotagent.grading.eng_rules import single_fence

FOCUS = ("cost", "accuracy", "latency")
# 모델 글에는 "숫자 값을 가진 글자"(아라비아·전각·분수·첨자·원 문자·로마·한자 수)와 퍼센트 표기를 직접 두지 않음.
# 수치가 필요하면 {자리} 로 쓰고 코드가 facts 값으로 채움 (fill_placeholders). 말로 쓴 수량("절반", "두 배", "twice")은
# 글자 검사로 보증할 수 없어 막지 않음 — 수치·판정의 원본은 facts (설계 3절). 단어 목록은 정상 용어(프로세스·CLI 등)까지 막아 쓰지 않음.
_PERCENT = re.compile(r"[%％]|퍼센트|percent", re.IGNORECASE)
_SLOT = re.compile(r"\{([^{}]*)\}")


def prose_problems(text: str) -> list[str]:
    """모델 설명 글을 저장해도 되는지. 비면 통과."""
    hits = sorted({c for c in text if unicodedata.numeric(c, None) is not None}
                  | {m.group(0) for m in _PERCENT.finditer(text)})
    return [f"설명 글에 숫자·수치 표현: {', '.join(hits)}"] if hits else []


def _is_id(key) -> bool:
    return isinstance(key, str) and (key.endswith("_id") or key.endswith("_ids"))


def without_ids(value):
    """ID 칸(*_id·*_ids)을 모든 깊이에서 뺍니다. ID 는 화면이 facts 로 보여 주고 모델에는 주지 않습니다."""
    if isinstance(value, dict):
        return {k: without_ids(v) for k, v in value.items() if not _is_id(k)}
    if isinstance(value, list):
        return [without_ids(v) for v in value]
    return value


MAX_FACTS_DEPTH = 32
# 칸 이름에 경로·행 구분자가 있으면 자리 이름이 겹치거나 다른 칸처럼 보임 (Codex 11/30 F2·F3).
_KEY = re.compile(r"[^\s.{}=,()\"]+")
_VALUE_TYPES = (str, bool, int, float, decimal.Decimal, datetime.date, type(None))


def facts_problems(result) -> list[str]:
    """설명용으로 facts 를 쓸 수 있는지. 문제가 있으면 모델을 부르지 않고 blocked 로 멈춥니다 (Codex 11/30 F2·F5)."""
    problems = []

    def walk(value, path, depth):
        if depth > MAX_FACTS_DEPTH:  # 순환 값도 여기서 멈춤
            problems.append(f"결과가 너무 깊음: {path}")
        elif isinstance(value, dict):
            for k, v in value.items():
                if isinstance(k, str) and _KEY.fullmatch(k):
                    walk(v, f"{path}.{k}" if path else k, depth + 1)
                else:
                    problems.append(f"자리로 쓸 수 없는 칸 이름: {path} {k!r}")
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{path}.{i}" if path else str(i), depth + 1)
        elif not isinstance(value, _VALUE_TYPES):
            problems.append(f"설명에 쓸 수 없는 값 종류: {path} ({type(value).__name__})")

    walk(result, "", 0)
    return problems[:20]


def _scalar(value) -> str | None:
    """행 안에 보여 줄 끝값 글. 문자열(따옴표로 감쌈)·유한한 숫자·날짜·참거짓만, 그 밖(null·NaN·객체·목록)은 None."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)  # 값 속 ", delta=-99" 가 다른 칸처럼 보이지 않게 (F3)
    if isinstance(value, int):
        return str(value)  # 큰 정수에 isfinite 를 쓰면 OverflowError (F5)
    if isinstance(value, decimal.Decimal):
        return str(value) if value.is_finite() else None  # DB numeric. str 로 정밀도 그대로 (F1)
    if isinstance(value, float):
        return str(value) if math.isfinite(value) else None
    if isinstance(value, datetime.date):
        return value.isoformat()
    return None


# 비교 행(sa_comparisons) 화면 글. 지표 → (이름, 배수, 단위, diff>0 말, diff<0 말). diff = 후보 − 기준.
# shortcut: success_rate diff 를 비율(0.1=10%p)로 봄 — ③ 저장 단위가 정해지면 확인. 표에 없는 지표는 날것 행 글로.
METRICS = {
    "success_rate": ("성공률", 100, "%p", "상승", "하락"),
    "cost_per_success_krw": ("성공 1건당 비용", 1, "원", "증가", "감소"),
    "latency_p50_sec": ("응답 시간(중앙값)", 1, "초", "증가", "단축"),
}
VERDICTS = {"adopt": "채택", "conditional": "조건부 채택", "hold": "판단 보류", "reject": "기각"}


def _float(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, decimal.Decimal)):
        return None
    try:
        x = float(value)
    except OverflowError:
        return None
    return x if math.isfinite(x) else None


def _number(x: float) -> str:
    return f"{x:,.1f}".removesuffix(".0")


def _friendly_row(row: dict) -> str | None:
    """아는 지표의 비교 행이면 '후보 B, 기준 A 대비 성공률 10%p 상승 (신뢰구간 2~18%p) · 채택'. 아니면 None."""
    spec = METRICS.get(row.get("metric"))
    diff = _float(row.get("diff"))
    if spec is None or diff is None:
        return None
    name, scale, unit, up, down = spec
    d = diff * scale
    text = f"{name} {_number(abs(d))}{unit} {up if d > 0 else down}" if d else f"{name} 변화 없음"
    lo, hi = _float(row.get("ci_low")), _float(row.get("ci_high"))
    if lo is not None and hi is not None:
        text += f" (신뢰구간 {_number(lo * scale)}~{_number(hi * scale)}{unit})"
    who = [f"후보 {row['label']}"] if isinstance(row.get("label"), str) else []
    if isinstance(row.get("baseline_label"), str):
        who.append(f"기준 {row['baseline_label']} 대비")
    if who:
        text = ", ".join(who) + " " + text
    if verdict := VERDICTS.get(row.get("verdict")):
        text += f" · {verdict}"
    return text


def placeholder_values(result: dict) -> dict[str, str]:
    """모델이 쓸 수 있는 자리 이름 → 채울 글. 이름은 칸 경로(목록은 번호).

    숫자는 홀로 자리가 되지 않습니다. 숫자가 든 **행**(객체)을 가리키면 코드가 그 행을 채웁니다. 아는 지표의 비교 행은
    '성공률 10%p 상승 · 채택' 처럼 사람이 읽는 글로(METRICS), 그 밖은 '(metric="cost", delta=-12.5)' 처럼 칸 이름과 함께.
    facts_problems 를 통과한 결과만 넣습니다. 어느 쪽이든 지표 이름이 값과 같이 나와서, 모델이 비용을 말하며
    정확도 행을 가리켜도 채운 부분은 스스로 무엇인지 드러냅니다. 홀로 쓸 수 있는 끝값은 문자열(판정 이름 등)뿐입니다.
    """
    out = {}

    def walk(value, path):
        if isinstance(value, dict):
            parts = [f"{k}={text}" for k, v in value.items() if (text := _scalar(v)) is not None]
            if path and parts:
                out[path] = _friendly_row(value) or "(" + ", ".join(parts) + ")"
            for k, v in value.items():
                walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{path}.{i}" if path else str(i))
        elif isinstance(value, str):
            out[path] = VERDICTS.get(value, value) if path.rsplit(".", 1)[-1] == "verdict" else value

    walk(without_ids(result), "")
    return out


def fill_placeholders(text: str, result: dict) -> tuple[str, list[str]]:
    """(채운 글, 문제). {자리} 는 facts 에 있는 이름만, 자리 밖 글에는 숫자·남은 중괄호 금지. 문제가 있으면 저장하지 않습니다."""
    values = placeholder_values(result)
    unknown = sorted({name for name in _SLOT.findall(text) if name not in values})
    problems = [f"결과에 없는 자리: {', '.join('{' + n + '}' for n in unknown)}"] if unknown else []
    rest = _SLOT.sub("", text)  # 자리 이름 속 목록 번호는 숫자로 치지 않음
    if "{" in rest or "}" in rest:  # {{x}}·{x 같은 깨진 자리를 반쯤 채워 통과시키지 않음 (F4)
        problems.append("짝이 맞지 않거나 겹친 중괄호")
    problems += prose_problems(rest)
    return _SLOT.sub(lambda m: values.get(m.group(1), m.group(0)), text), problems


NUMBERS = ("숫자·퍼센트를 글자로 직접 쓰지 마세요. 수치가 필요하면 placeholders 에 있는 이름을 {이름} 으로 쓰세요. "
           "숫자는 그 숫자가 든 결과 한 줄 단위로만 가리킬 수 있고, 코드가 칸 이름과 저장된 값을 함께 채웁니다. "
           "목록에 없는 이름은 쓰지 마세요. 판정 이름(verdict)으로 설명하세요.")


@dataclass
class LLMBrain:
    model: ChatModel
    provider: str
    model_name: str
    price: Price = field(default_factory=Price)

    def _ask(self, system: str, payload: dict) -> str:
        try:
            reply = self.model.chat(
                provider=self.provider, model=self.model_name,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)}],
                # Anthropic 은 max_tokens 가 필수입니다 (없으면 어댑터가 ValueError). 짧은 JSON·설명이라 4000 이면 충분.
                tools=[], temperature=0, seed=0, max_tokens=4000, max_api_retries=2, timeout_sec=60, price=self.price,
            )
        except ValueError as exc:
            # 어댑터가 응답을 못 읽음(빈 choices 등). 노드마다 다르게 새지 않고 모두 blocked 로 (Codex 11/29 오케스트레이터 F1).
            raise ModelError("bad_response") from exc
        # 생각 블록만 온 응답처럼 글이 비면 실패로 봐 그래프가 blocked 로 멈추게 합니다 (Codex 11/29 F2).
        if not isinstance(reply.text, str) or not reply.text.strip():
            raise ModelError("bad_reply")
        # 토큰 상한으로 잘렸거나 거절한 글은 잘린 JSON·설명을 저장하지 않게 멈춥니다.
        if reply.finish_reason in {"length", "refusal"}:
            raise ModelError(f"reply_{reply.finish_reason}")
        return reply.text

    def _json(self, system: str, payload: dict) -> dict:
        text = self._ask(system + " JSON 객체 하나만 답하세요.", payload)
        # 채점 답이 아니라 오케스트레이터의 구조화 출력이라 코드 블록 하나는 받아 줍니다 (블록 둘은 안 받음).
        count, inner = single_fence(text)
        if count and inner is None:
            return {}
        try:
            out = json.loads(inner if inner is not None else text)
        except ValueError:
            return {}
        return out if isinstance(out, dict) else {}

    def goal(self, text: str) -> dict:
        out = self._json('사용자의 비교 목표에서 관심 축을 고르세요. {"focus": ["cost"|"accuracy"|"latency", ...]}',
                         {"text": text})
        focus = out.get("focus") if isinstance(out.get("focus"), list) else []
        return {"focus": [f for f in FOCUS if f in focus], "text": text}

    def pick(self, goal: dict, candidates: list[dict]) -> dict:
        out = self._json('기준 후보(is_baseline=true)는 시스템이 항상 포함하므로 추가 후보로 고르지 마세요. 기준 후보와 비교할 후보(is_baseline=false)를 최대 2개 고르고 이유를 쓰세요. '
                           'priority가 있으면 그 비교 기준을 우선하고 reference_candidates는 참고만 하세요. '
                           '반드시 현재 후보 목록의 비기준 후보에서 선택하세요. {"candidate_ids": [...], "reason": "..."}',
                         {"goal": goal, "candidates": candidates})
        ids = out.get("candidate_ids")
        return {"candidate_ids": [i for i in ids if type(i) is int] if isinstance(ids, list) else [],
                "reason": str(out.get("reason", ""))}

    def explain(self, goal: dict, result: dict) -> str:
        # ID 는 화면이 facts 로 보여 주므로 모델에 주지 않습니다. 주면 실제 모델이 "분석 ID: 7" 처럼 덧붙여 숫자 검사에 걸림 (11/29 실측).
        shown = without_ids(result)
        # 결과에 없는 비용 변화를 "개선됐다"고 단정한 실측(gpt-4.1-mini, 11/29)이 있어 근거 밖 단정을 막는 문장을 둡니다.
        return self._ask("저장된 통계 판정과 리포트를 근거로 목표에 맞춰 결과를 설명하세요. 결과에 없는 사실(예: 비용 변화)은 "
                         "단정하지 말고 결과에 없다고 쓰세요. ID·번호도 쓰지 마세요. " + NUMBERS,
                         {"goal": goal, "result": shown, "placeholders": sorted(placeholder_values(result))})

