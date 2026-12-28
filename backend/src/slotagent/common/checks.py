"""JSON Schema 로는 표현이 안 되는 검사 (담당 ①, 부르는 쪽 ②③④). 11/22 검토 30·33 반영.

저장하기 전에 contracts.validate() 다음으로 부른다. 틀리면 CheckError (api 에서 code=invalid_spec / invalid_plan).

    check_component(comp, slot)                 # 30-a 도구의 service·access 가 자리와 같은지
    baseline_component(agent_spec, slot)        # 30-e 기준 후보 A 는 agent_spec 에서 자동으로 만듦
    comparable_version(conn, version_id, user)  # 12/19  비교 후보로 쓸 수 있는 다른 에이전트 버전 (본인 것이거나 공개 동의한 것)
    check_whole_agent(comp, agent_spec, other)  # 12/19  외부 에이전트의 역할·넘기기 도구가 평가 도구와 맞는지 (등록 때 check_component 다음)
    check_baseline(comp, agent_spec, slot)      #      손으로 만든 기준이 실제 구성과 같은지
    check_task_conditions(conditions)           # 30-d link.supports 가 같은 문항의 info key 인지
    condition_gate(kind, spec)                  # 23  성공 판정에 쓰는 조건인지 (기본값 한 곳). forbidden 은 항상 true (3차 1)
    run_outcome_for(reason, prereg)             # 3차 6 outcome_reason → run_outcome (규칙 한 곳)
    check_plan(plan, template_of, prereg)       # 30-b·c 문항 겹침, 문항 유형이 한 묶음에만, looks = 마지막 묶음
    check_experiment_candidates(rows)           # 32  기준 후보(is_baseline) 정확히 1개
    check_method(method, prereg)                # 33  analyses.method 의 복사본이 prereg 와 같은지
    check_write_modes(connection_type, spec)    # 1.3 쓰기 도구 실행 방식(연결별 허용 값)·쓰기 도구 10개까지
    check_registration(connection_type, spec)   # 등록 때 도구·서비스 이름 겹침, 쓰기 도구 이름표, 쓰기 실행 방식
    check_no_secrets(request)                   # 등록 내용·채팅 글에 든 API 키·비밀키 막기 (값은 오류에 안 씀)
    build_slots(connection_type, control_level, spec)  # 등록 때 만들 자리 목록 (비교 가능 여부·이유·이름)
    template_scope(tools, templates)            # 1.3 실행 전에 문항 유형별 범위 판정 (범위 밖 = 실패로 셈, P-01)
제안값 추적(plan.proposal)은 common.proposal 에서 (3차 5 — 서버가 다시 계산해 비교)
"""
from __future__ import annotations

import functools
import os
import re
import re._constants as _rc
import re._parser as _rp
from collections.abc import Iterable, Mapping
from typing import Any

from .hashing import canonical_hash


def requires_truth_judge(conditions):
    """포함 조건은 추가 허위 주장을 배제하지 않으므로 최종 진위 판정이 필요하다."""
    return any(condition_gate(c["kind"], c["spec"]) and (
        c["kind"] == "info" and c["spec"].get("match") == "set_contains"
        or c["kind"] == "exact_writes" and any(w.get("args_contain_tokens") or w.get("args_forbid_tokens") for w in c["spec"]["writes"])
    ) for c in conditions)


class CheckError(ValueError):
    def __init__(self, code: str, errors: list[str]):
        self.code, self.errors = code, errors
        super().__init__("; ".join(errors[:5]))


def _raise(code: str, errs: list[str]) -> None:
    if errs:
        raise CheckError(code, errs)


# ---- 쓰기 도구 실행 방식 (기획서 1.3 5.8·8.1) ------------------------------
WRITE_MODES = {                       # 연결 방식별로 사용자가 고를 수 있는 값. 플랫폼은 외부 시스템에 직접 쓰지 않음
    "spec_upload": ("fake", "exclude_tasks"),   # 가짜 도구로 대체 / 그 문항 빼기
    "runner": ("fake", "test_space"),           # 가짜 도구 / 사용자가 준비한 테스트 공간에 실제로 씀
    "api": ("dry_run",),                        # 운영 환경이라 드라이런으로 설정된 경우에만 실행
    "cli": ("fake",),                           # 고객 PC 의 에이전트. 도구는 평가팩 연습 도구뿐이고 쓰기는 관문이 가로챔
}
MAX_WRITE_TOOLS = 10


def check_write_modes(connection_type: str, agent_spec: Mapping[str, Any]) -> None:
    """등록 때 (④). write_mode 는 쓰기 도구에만, 연결 방식이 허용하는 값만. 비면 fake (API 는 dry_run 필수)."""
    allowed = WRITE_MODES[connection_type]
    errs = []
    writes = [t for t in agent_spec["tools"] if t["access"] == "write"]
    if len(writes) > MAX_WRITE_TOOLS:
        errs.append(f"쓰기 도구는 {MAX_WRITE_TOOLS}개까지입니다 (지금 {len(writes)}개)")
    for t in agent_spec["tools"]:
        mode = t.get("write_mode")
        if t["access"] != "write":
            if mode is not None:
                errs.append(f"{t['name']} 은(는) 읽기 도구라 write_mode 를 둘 수 없습니다")
        elif mode is None and connection_type == "api":
            errs.append(f"API 연결의 쓰기 도구 {t['name']} 은(는) 드라이런(dry_run)으로 설정해야 실행합니다")
        elif mode is not None and mode not in allowed:
            errs.append(f"{connection_type} 연결에서 {t['name']} 의 write_mode 는 {', '.join(allowed)} 중 하나입니다")
    _raise("invalid_spec", errs)


# ---- 등록: 자리와 이름 ------------------------------------------------------
# 엔진이 주는 도구 이름. engine 과 같은지는 test_eng_registration 이 확인
RESERVED_TOOL_NAMES = frozenset({"request_user_confirmation", "get_write_result", "get_work_state", "search_tools",
                                 "submit_answer"})
NOT_COMPARABLE_API = "API 연결 또는 통제 수준 C0·C1이라 자리 교체 비교를 하지 않습니다"
NOT_COMPARABLE_WRITE = "쓰기 자리는 비교 대상이 아닙니다"
NOT_COMPARABLE_CUSTOM = "코드를 받지 못한 자체 도구가 있어 비교할 수 없습니다"


# shortcut: 모양이 정해진 키만 찾음. 접두사 없는 비밀번호·토큰까지 막아야 하면 전용 검사 도구로 바꿈
_SECRET = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"sk-(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{20,}"      # OpenAI·Anthropic·DeepSeek
    r"|AIza[A-Za-z0-9_-]{35}"                            # Google
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])"         # AWS
    r"|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,}"
    r"|xox[abprs]-[A-Za-z0-9-]{20,})"                    # Slack
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def check_no_secrets(request: Mapping[str, Any]) -> None:
    """공통 키 검사 (④ 등록·SlotBot). 저장·LLM 전송보다 먼저 부름. 글 하나면 {"text": 글}. 오류에는 위치만 적고 찾은 값은 적지 않음."""
    found = []

    def walk(value, path):
        if isinstance(value, str):
            if _SECRET.search(value):
                found.append(path)
        elif isinstance(value, Mapping):
            for key, item in value.items():
                if _SECRET.search(key):
                    found.append(f"{path} 의 칸 이름")
                else:
                    walk(item, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, f"{path}[{i}]")

    walk(request, "")
    _raise("invalid_spec", [f"{path} 에 API 키나 비밀키로 보이는 값이 있습니다. 지우고 다시 보내 주세요" for path in found])


def check_registration(connection_type: str, agent_spec: Mapping[str, Any], version: Mapping[str, Any] | None = None) -> None:
    """등록 때 (④). 저장 전에 한 번. check_write_modes 도 같이 부름. version(model·model_provider·temperature)을 주면 역할별 모델 설정도 봄."""
    check_write_modes(connection_type, agent_spec)
    errs = []

    def dup(values):
        values = list(values)
        return sorted({v for v in values if values.count(v) > 1})

    services, tools = agent_spec["services"], agent_spec["tools"]
    for what, values in (("서비스 code", (s["code"] for s in services)), ("서비스 이름", (s["name"] for s in services)),
                         ("도구 이름", (t["name"] for t in tools))):
        if d := dup(values):
            errs.append(f"{what} 이(가) 겹칩니다: {', '.join(d)}")
    codes = {s["code"] for s in services}
    for t in tools:
        if t["service"] not in codes:
            errs.append(f"도구 {t['name']} 의 서비스 {t['service']} 이(가) services 에 없습니다")
        if t["name"] in RESERVED_TOOL_NAMES:
            errs.append(f"{t['name']} 은(는) 엔진이 쓰는 도구 이름이라 쓸 수 없습니다")
        if t["access"] == "write" and not t.get("capabilities"):
            errs.append(f"쓰기 도구 {t['name']} 에 이름표(capabilities)가 필요합니다")
        errs.extend(_call_capability_errors(t))
    errs.extend(_role_errors(agent_spec))
    if version is not None:
        errs.extend(_role_model_errors(agent_spec, version))
    _raise("invalid_spec", errs)


def _role_errors(agent_spec: Mapping[str, Any]) -> list[str]:
    """P-18 (12/18): 역할이 여러 개인 에이전트. sequence·graph 모두 첫 역할이 entry, 마지막 역할이 final."""
    roles = agent_spec.get("roles")
    if not roles:
        return []
    errs, names = [], [r["name"] for r in roles]
    if len(set(names)) != len(names):
        errs.append("역할 이름이 겹칩니다")
    if [r["entry"] for r in roles] != [True] + [False] * (len(roles) - 1):
        errs.append("첫 역할만 entry 입니다")
    if [r["final"] for r in roles] != [False] * (len(roles) - 1) + [True]:
        errs.append("마지막 역할만 final 입니다")
    if any(r["model"] is not None and not r["model"].strip() for r in roles):
        errs.append("역할의 model 은 모델 이름이거나 null 이어야 합니다")
    tools = {t["name"] for t in agent_spec["tools"]}
    assigned = {name for r in roles for name in r["tools"]}
    if unknown := sorted(assigned - tools):
        errs.append(f"역할 도구가 tools 에 없습니다: {', '.join(unknown)}")
    if unused := sorted(tools - assigned):
        errs.append(f"어느 역할에도 없는 도구가 있습니다. 쓰지 않는 도구는 빼 주세요: {', '.join(unused)}")
    if agent_spec["routing"]["kind"] == "graph":
        edges = agent_spec["routing"]["edges"]
        errs.extend(_edge_errors(names, edges))
        writes = {t["name"] for t in agent_spec["tools"] if t["access"] == "write"}
        if writers := [r["name"] for r in roles if r["name"] in _branches(edges) and writes & set(r["tools"])]:
            errs.append(f"동시에 실행하는 역할은 쓰기 도구를 가질 수 없습니다: {', '.join(writers)}")
    return errs


def _role_model_errors(agent_spec: Mapping[str, Any], version: Mapping[str, Any]) -> list[str]:
    """실행하면 업체가 거절하거나 가격표를 고를 수 없는 역할별 모델 설정을 등록 때 거절."""
    errs, runtime = [], agent_spec.get("runtime", {})
    owners = {version["model"]: version["model_provider"]}
    for r in agent_spec.get("roles", []):
        if "provider" in r and r["model"] is None:
            errs.append(f"역할 {r['name']} 에 provider 를 적으면 model 도 적어야 합니다")
            continue
        provider = r.get("provider", version["model_provider"])
        if owners.setdefault(r["model"] or version["model"], provider) != provider:
            errs.append(f"모델 {r['model']} 을(를) 두 업체로 적었습니다. provider 를 확인하세요")
        if r.get("reasoning_effort") is not None and provider != "openai":
            errs.append(f"역할 {r['name']}: reasoning_effort 는 openai 모델에만 쓸 수 있습니다")
        effort = r.get("reasoning_effort", runtime.get("reasoning_effort") if provider == version["model_provider"] else None)
        if {"temperature", "reasoning_effort"} & r.keys() and effort not in (None, "none") and r.get("temperature", version["temperature"]) != 1:
            errs.append(f"역할 {r['name']}: reasoning_effort 를 쓰면 temperature 는 1 이어야 합니다")
        if r.get("provider") == "anthropic" and "max_output_tokens" not in runtime:
            errs.append(f"역할 {r['name']}: anthropic 모델에는 runtime.max_output_tokens 가 필요합니다")
    return errs


def _branches(edges: list[Mapping[str, Any]]) -> set[str]:
    return {name for e in edges for name in e.get("parallel", [])}


def _links(edges: list[Mapping[str, Any]]) -> list[dict[str, str]]:
    """동시 실행을 from → 역할마다 → to 로 푼 연결."""
    return [link for e in edges for via in e.get("parallel", [None])
            for link in ([{"from": e["from"], "to": e["to"]}] if via is None else
                         [{"from": e["from"], "to": via}, {"from": via, "to": e["to"]}])]


def _edge_errors(names: list[str], edges: list[Mapping[str, Any]]) -> list[str]:
    """실행 중에 갈 곳이 없거나 final 로 끝날 수 없는 연결을 등록 때 거절."""
    errs = _unlinked(names, edges)
    if any(e["from"] == names[-1] for e in edges):
        errs.append(f"final 역할 {names[-1]} 에서 나가는 연결은 둘 수 없습니다")
    branches = _branches(edges)
    if mixed := sorted(branches & ({names[0], names[-1]} | {e[k] for e in edges for k in ("from", "to")})):
        errs.append(f"동시에 실행하는 역할은 entry·final 이거나 다른 연결의 from·to 일 수 없습니다: {', '.join(mixed)}")
    for name in names[:-1]:
        if name in branches:
            continue
        always = [not {"starts_with", "when", "max_times"} & e.keys() for e in edges if e["from"] == name]
        if always.count(True) != 1 or not always[-1]:
            errs.append(f"역할 {name} 의 마지막 연결은 조건(starts_with·when·max_times) 없이 하나만 두세요")
    if stuck := [n for n in names if n not in _reached(_links(edges), names[-1], "to", "from")]:
        errs.append(f"final 역할로 끝날 수 없는 역할이 있습니다: {', '.join(stuck)}")
    return errs


def _unlinked(names: list[str], edges: list[Mapping[str, Any]]) -> list[str]:
    if unknown := sorted(({e[k] for e in edges for k in ("from", "to")} | _branches(edges)) - set(names)):
        return [f"연결(edges)에 roles 에 없는 역할이 있습니다: {', '.join(unknown)}"]
    if lost := [n for n in names if n not in _reached(_links(edges), names[0], "from", "to")]:
        return [f"첫 역할에서 닿지 않는 역할이 있습니다: {', '.join(lost)}"]
    return []


def _reached(edges: list[Mapping[str, Any]], start: str, a: str, b: str) -> set[str]:
    seen, todo = set(), [start]
    while todo:
        if (name := todo.pop()) not in seen:
            seen.add(name)
            todo += [e[b] for e in edges if e[a] == name]
    return seen


MAX_PATTERN_REPEATS = 3  # 겹치는 반복 3개 × 값 128자(eng_rules.MAX_PATTERN_VALUE_CHARS)
MAX_PATTERN_CHOICES = 8  # 짧은 선택의 경우의 수 곱. 둘을 곱한 최악 모양도 값 128자에서 0.2초 안쪽 (test_eng_redos)
_REPEATS = (_rc.MAX_REPEAT, _rc.MIN_REPEAT, _rc.POSSESSIVE_REPEAT)
_FORBIDDEN = (_rc.GROUPREF, _rc.GROUPREF_EXISTS, _rc.ASSERT, _rc.ASSERT_NOT)


@functools.lru_cache(maxsize=256)
def pattern_risk(pattern: str) -> str | None:
    """사용자 정규식이 되돌아가기 폭발(ReDoS)을 낼 수 있는 모양이면 이유, 아니면 None.

    Python re 에는 시간 제한이 없어 모양으로 막음. 되돌아가기 시간 ≈ (갈래 경우의 수) × (값 길이)^(긴 반복 수) 이므로:
    역참조·전후방 탐색 금지 / 두 번 이상 도는 반복 안에 반복(?) 포함)·갈래 금지 /
    긴 반복(*, +, 폭이 16을 넘는 {n,m})은 MAX_PATTERN_REPEATS 개까지 /
    짧은 선택(?, 폭 16 이하 {n,m}, |)의 경우의 수 곱은 MAX_PATTERN_CHOICES 까지. 채점 때 값 길이 상한과 같이 써야 묶임.
    """
    try:
        tree = _rp.parse(pattern)  # 표준 라이브러리 re 의 내부 파서 (3.11+ 이름)
    except (re.error, OverflowError, RecursionError):
        return "읽을 수 없습니다"
    repeats, choices = 0, 1

    def walk(items, in_repeat):
        nonlocal repeats, choices
        for op, av in items:
            if op in _FORBIDDEN:
                return "역참조·전후방 탐색은 쓸 수 없습니다"
            if op in _REPEATS:
                low, high, body = av
                if in_repeat:
                    return "반복 안에 반복을 둘 수 없습니다"
                if high - low > 16:
                    repeats += 1
                else:
                    choices *= high - low + 1
                found = walk(body, high > 1)
            elif op is _rc.BRANCH:
                if in_repeat:
                    return "반복 안에 갈래(|)를 둘 수 없습니다"
                choices *= len(av[1])
                found = next((r for b in av[1] if (r := walk(b, in_repeat))), None)
            elif op is _rc.SUBPATTERN:
                found = walk(av[-1], in_repeat)
            elif op is _rc.ATOMIC_GROUP:
                found = walk(av, in_repeat)
            else:
                found = None
            if found:
                return found
        return None

    if found := walk(tree, False):
        return found
    if repeats > MAX_PATTERN_REPEATS:
        return f"긴 반복(*, +, {{n,m}})은 {MAX_PATTERN_REPEATS}개까지입니다"
    if choices > MAX_PATTERN_CHOICES:
        return f"선택(?, |, 짧은 {{n,m}})의 경우의 수가 {MAX_PATTERN_CHOICES}를 넘습니다"
    return None


def _call_capability_errors(tool: Mapping[str, Any]) -> list[str]:
    """과정 채점용 호출별 기능·대상 인자 (선택). 인자는 도구 인자 스키마에 있어야 하고, 정규식은 컴파일돼야 함."""
    errs = []
    params = tool["parameters"]
    props = params.get("properties", {}) if isinstance(params, Mapping) else {}
    caps = set(tool.get("capabilities", []))
    for rule in tool.get("call_capabilities", []):
        if rule["capability"] not in caps:
            errs.append(f"{tool['name']} 의 call_capabilities 기능 {rule['capability']} 이(가) capabilities 에 없습니다")
        if rule["arg"] not in props:
            errs.append(f"{tool['name']} 의 call_capabilities 인자 {rule['arg']} 이(가) 도구 인자에 없습니다")
        if problem := pattern_risk(rule["pattern"]):
            errs.append(f"{tool['name']} 의 call_capabilities 정규식: {problem}")
    for role, arg in tool.get("target_args", {}).items():
        if arg not in props:
            errs.append(f"{tool['name']} 의 target_args.{role} 인자 {arg} 이(가) 도구 인자에 없습니다")
    return errs


def build_slots(connection_type: str, control_level: str, agent_spec: Mapping[str, Any]) -> list[dict]:
    """도구가 있는 (service, access) 마다 자리 하나. check_registration 을 통과한 spec 만 넣음.
    기준 후보 A 는 비교할 수 없는 자리에도 만든다 (baseline_component). name 은 화면용이라 로직에서 쓰지 않음.
    마지막에 "에이전트 전체" 자리(service·access 없음): 우리 서버가 실행하고 최종 답 제출 도구를 켠 에이전트에만 (merge_snapshot 과 같은 조건)."""
    whole = {"name": "에이전트 전체", "service": None, "access": None, "comparable": True, "not_comparable_reason": None}
    names = {s["code"]: s["name"] for s in agent_spec["services"]}
    slots = []
    for service, access in sorted({(t["service"], t["access"]) for t in agent_spec["tools"]}):
        tools = [t for t in agent_spec["tools"] if (t["service"], t["access"]) == (service, access)]
        reason = None
        if connection_type == "api" or connection_type != "cli" and control_level != "C2":
            reason = NOT_COMPARABLE_API
        elif access == "write":
            reason = NOT_COMPARABLE_WRITE
        elif connection_type == "spec_upload" and any(not t["origin"].startswith("mcp:") for t in tools):
            reason = NOT_COMPARABLE_CUSTOM
        slots.append({"name": f"{names[service]} {'조회' if access == 'read' else '쓰기'}", "service": service,
                      "access": access, "comparable": reason is None, "not_comparable_reason": reason})
    if connection_type == "cli":   # 도구는 우리 관문이 보여 주므로 C1 이어도 조회 자리를 바꿀 수 있음 (12/28)
        return [whole, *slots]
    if connection_type == "spec_upload" and control_level == "C2" and agent_spec.get("runtime", {}).get("answer_tool"):
        slots.append(whole)
    return slots


# ---- 문항 유형 범위 (기획서 1.3 5.4, P-01 = fail) ---------------------------
def template_scope(tools: Iterable[Mapping[str, Any]], templates: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """후보 구성(config_snapshot.tools)과 문항 유형으로 실행 전에 범위를 정한다. 결과를 보고 짐작하지 않음.
    돌려주는 값: {문항 유형 code: in_scope | out_of_scope | excluded_write | needs_review}
    - required_capabilities 가 비면 in_scope (판정 안 함)
    - 필요한 기능을 하는 도구가 없으면 out_of_scope → 1차 성공률에서 실패로 셈
      (capabilities 를 안 적은 도구가 있으면 그 도구가 할 수도 있어 needs_review → 평가팩 잠그기 전 사람 확인)
    - 필요한 기능을 하는 도구가 모두 write_mode = exclude_tasks 면 excluded_write → 그 문항 유형은 실험에서 뺌
    """
    tools = list(tools)
    provided: dict[str, list] = {}
    for t in tools:
        for c in t.get("capabilities", []):
            provided.setdefault(c, []).append(t)
    unknown = any(not t.get("capabilities") for t in tools)
    out = {}
    for tp in templates:
        status = "in_scope"
        for c in tp.get("required_capabilities") or []:
            if c not in provided:
                status = "needs_review" if unknown else "out_of_scope"
                break
            if all(t.get("write_mode") == "exclude_tasks" for t in provided[c]):
                status = "excluded_write"
        out[tp["code"]] = status
    return out


# ---- 후보 ---------------------------------------------------------------
def check_component(comp: Mapping[str, Any], slot: Mapping[str, Any]) -> None:
    """tool_bundle / custom_tool / tool_search: 묶음과 그 안의 도구가 모두 자리 (service, access) 와 같아야 함.
    tool_search 는 always_loaded 이름이 tools 안에 있어야 하고, 검색할 도구가 하나는 남아야 함."""
    if (comp["kind"] == "whole_agent") != (slot["service"] is None):
        raise CheckError("invalid_spec", ["에이전트 전체 자리에는 whole_agent 후보만, 다른 자리에는 그 밖의 후보만 넣을 수 있습니다"])
    if comp["kind"] not in ("tool_bundle", "custom_tool", "tool_search"):
        return
    want = (slot["service"], slot["access"])
    errs = []
    if (comp["service"], comp["access"]) != want:
        errs.append(f"후보는 {comp['service']}/{comp['access']} 자리용인데 자리는 {want[0]}/{want[1]} 입니다")
    for t in comp["tools"]:
        if (t["service"], t["access"]) != want:
            errs.append(f"도구 {t['name']} 은(는) {t['service']}/{t['access']} 라 {want[0]}/{want[1]} 자리에 넣을 수 없습니다")
    if comp["kind"] == "tool_search":
        names = {t["name"] for t in comp["tools"]}
        always = set(comp["search"].get("always_loaded", []))
        for n in sorted(always - names):
            errs.append(f"처음부터 보여 줄 도구 {n} 이(가) tools 에 없습니다")
        if not names - always:
            errs.append("검색할 도구가 없습니다 (tools 가 모두 always_loaded)")
    _raise("invalid_spec", errs)


def shared_sql() -> str:
    """다른 사용자의 에이전트 버전 v 를 비교 상대로 써도 되는지 보는 SQL 조건.
    SLOTAGENT_SHARE_ALL_AGENTS=1 이면 모두 공개에 동의한 것으로 봄 (시연용, 사용자 결정 12/24). 동의 기록은 만들지 않음."""
    if os.environ.get("SLOTAGENT_SHARE_ALL_AGENTS", "").strip() == "1":
        return "true"
    return "EXISTS (SELECT 1 FROM sa_agent_version_shares s WHERE s.agent_version_id = v.agent_version_id AND s.revoked_at IS NULL)"


def comparable_version(conn, agent_version_id: int, user_id: int) -> dict[str, Any] | None:
    """비교 후보로 쓸 수 있는 에이전트 버전 {id, spec, own}. 본인 것이거나 주인이 공개에 동의한 것만, 보관한 에이전트는 빼고.

    공개는 취소될 수 있으므로 후보 등록 때와 실험을 만들 때 모두 부름.
    고객 PC 의 에이전트(cli)는 우리 엔진이 실행할 수 없어 뺌.
    own 이 False 면 spec(역할 지시문 포함)과 지시문을 화면·리포트·API 응답에 내보내지 않음 — 실행만 허용한 것.
    """
    row = conn.execute(
        f"""SELECT v.agent_version_id, v.spec, a.owner_id = %(user)s
             FROM sa_agent_versions v JOIN sa_agents a USING (agent_id)
            WHERE v.agent_version_id = %(version)s AND a.archived_at IS NULL AND v.connection_type <> 'cli'
              AND (a.owner_id = %(user)s OR {shared_sql()})""",
        {"version": agent_version_id, "user": user_id}).fetchone()
    return row and {"id": row[0], "spec": row[1], "own": row[2]}


def check_whole_agent(comp: Mapping[str, Any], agent_spec: Mapping[str, Any], other: Mapping[str, Any] | None = None) -> None:
    """whole_agent 후보의 역할과 넘기기·메모 도구를 평가 도구(agent_spec.tools)와 대조. 실행 때 관문도 같은 규칙으로 다시 봅니다.

    other: comp.agent_version_id 가 있으면 comparable_version() 결과를 그대로 넘김. None 이면 거절.
    """
    tools, errs = {t["name"] for t in agent_spec["tools"]}, []
    roles = comp.get("roles", [])
    if (wanted := comp.get("agent_version_id")) is not None:
        if other is None or other["id"] != wanted:
            raise CheckError("not_found", ["비교할 에이전트 버전을 찾을 수 없습니다"])
        roles = other["spec"].get("roles", [])
    if len({r["name"] for r in roles}) != len(roles):
        errs.append("역할 이름이 겹칩니다")
    if roles and sum(r["final"] for r in roles) != 1:
        errs.append("제출하는 final 역할은 하나여야 합니다")
    if unknown := sorted({name for r in roles for name in r["tools"]} - tools):
        errs.append(f"역할 도구가 평가 도구에 없습니다: {', '.join(unknown)}")
    if edges := comp.get("edges"):   # 원본 코드의 연결이라 조건 모양은 안 봄
        errs.extend(_unlinked([r["name"] for r in roles], edges))
    own = [t["name"] for t in (*comp.get("handoff_tools", []), *comp.get("memo_tools", []))]
    if len(set(own)) != len(own):
        errs.append("넘기기·메모 도구 이름이 겹칩니다")
    # 에이전트가 MCP 도구 앞에 서버 이름을 붙이므로 끝이 같은 이름도 같은 도구로 봄 (관문과 같은 규칙)
    ours = tools | RESERVED_TOOL_NAMES
    if same := sorted({n for n in own if any(n == o or n.endswith(("_" + o, "." + o)) for o in ours)}):
        errs.append(f"넘기기·메모 도구 이름이 평가 도구나 엔진 도구와 같습니다: {', '.join(same)}")
    _raise("invalid_spec", errs)


def baseline_component(agent_spec: Mapping[str, Any], slot: Mapping[str, Any]) -> dict:
    """기준 후보 A 의 component_spec 을 agent_spec 에서 만든다 (등록 때 자리마다 자동으로)."""
    if slot["service"] is None:   # 에이전트 전체 자리: 기준 = 지금 등록한 에이전트 그대로
        return {"schema_version": 1, "kind": "whole_agent", "run_by": "engine"}
    tools = sorted((t for t in agent_spec["tools"] if (t["service"], t["access"]) == (slot["service"], slot["access"])),
                   key=lambda t: t["name"])
    if not tools:
        raise CheckError("invalid_spec", [f"{slot['service']}/{slot['access']} 자리에 지금 켜진 도구가 없습니다"])
    comp: dict[str, Any] = {"schema_version": 1, "kind": "tool_bundle",
                            "service": slot["service"], "access": slot["access"], "tools": tools}
    used = {t["origin"].split(":", 1)[1] for t in tools if t["origin"].startswith("mcp:")}
    if len(used) == 1:
        (name,) = used
        server = next((s for s in agent_spec.get("mcp_servers", []) if s["name"] == name), None)
        if server:
            comp["mcp_server"] = server
    return comp


def check_baseline(comp: Mapping[str, Any], agent_spec: Mapping[str, Any], slot: Mapping[str, Any]) -> None:
    """기준 후보의 도구가 agent_spec 의 그 자리 도구와 같은지 (순서는 안 봄)."""
    want = baseline_component(agent_spec, slot)
    if want["kind"] == "whole_agent":
        if comp != want:
            raise CheckError("invalid_spec", ["에이전트 전체 자리의 기준 후보는 지금 등록한 에이전트여야 합니다"])
        return
    key = lambda ts: sorted(canonical_hash(t) for t in ts)  # noqa: E731
    if comp.get("kind") != "tool_bundle" or key(comp["tools"]) != key(want["tools"]):
        raise CheckError("invalid_spec", ["기준 후보가 지금 구성(agent_spec)의 이 자리 도구와 다릅니다. 기준은 자동으로 만든 것을 쓰세요"])


# ---- 정답 조건 ------------------------------------------------------------
GATE_DEFAULT = {"info": True, "order": True, "end_state": True, "exact_writes": True, "calls": True, "link": False, "uses": False}


def condition_gate(kind: str, spec: Mapping[str, Any]) -> bool:
    """성공 = gate 가 true 인 조건이 모두 통과. 비어 있으면 kind 별 기본값.
    forbidden 은 gate 칸이 없고 항상 관문 — 금지 행동을 한 풀이는 성공일 수 없음 (DB CHECK 와 같게, 3차 1)."""
    if kind == "forbidden":
        return True
    return bool(spec.get("gate", GATE_DEFAULT[kind]))


def run_outcome_for(reason: str | None, prereg: Mapping[str, Any]) -> str:
    """outcome_reason → run_outcome (3차 6). 이유가 없으면 completed.
    prereg.outcome_rules.env_error_reasons 에 있으면 env_error, timeout_ 으로 시작하면 timeout, 나머지는 agent_error."""
    if reason is None:
        return "completed"
    if reason in prereg["outcome_rules"]["env_error_reasons"]:
        return "env_error"
    if reason.startswith("timeout_"):
        return "timeout"
    return "agent_error"


def check_task_conditions(conditions: Iterable[Mapping[str, Any]]) -> None:
    """한 문항의 조건 목록 [{kind, spec}] — key 겹침, link.supports 가 같은 문항 info key 인지, 성공 조건이 1개 이상인지."""
    conds = list(conditions)
    errs = []
    keys = [c["spec"]["key"] for c in conds if "key" in c["spec"]]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        errs.append(f"조건 key 가 겹칩니다: {', '.join(dup)}")
    info_keys = {c["spec"]["key"] for c in conds if c["kind"] == "info"}
    for c in conds:
        if c["kind"] == "link":
            bad = [k for k in c["spec"]["supports"] if k not in info_keys]
            if bad:
                errs.append(f"link {c['spec']['key']} 이(가) 이 문항에 없는 info 조건을 가리킵니다: {', '.join(bad)}")
    if not any(condition_gate(c["kind"], c["spec"]) for c in conds):
        errs.append("성공 판정에 쓰는 조건(gate)이 하나도 없습니다")
    _raise("invalid_spec", errs)


# ---- 실험 ----------------------------------------------------------------
def check_plan(plan: Mapping[str, Any], template_of: Mapping[int, str], prereg: Mapping[str, Any] | None = None) -> None:
    """template_of = {task_id: 문항 유형 code} (실험의 평가팩 문항만). DB 원문 오류가 나기 전에 막음."""
    errs = []
    ids = [t["task_id"] for t in plan["tasks"]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errs.append(f"같은 문항이 계획에 두 번 있습니다: {dup}")
    missing = sorted(i for i in set(ids) if i not in template_of)
    if missing:
        errs.append(f"실험의 평가팩에 없는 문항입니다: {missing}")
    batches_of: dict[str, set[int]] = {}
    for t in plan["tasks"]:
        if t["task_id"] in template_of:
            batches_of.setdefault(template_of[t["task_id"]], set()).add(t["batch_no"])
    split = sorted(code for code, b in batches_of.items() if len(b) > 1)
    if split:
        errs.append(f"같은 문항 유형이 여러 묶음에 흩어져 있습니다 (문항 유형이 통계 단위): {', '.join(split)}")
    used = sorted({t["batch_no"] for t in plan["tasks"]})
    if used != list(range(1, len(used) + 1)):
        errs.append(f"묶음 번호는 1부터 빈틈 없이: {used}")
    if prereg is not None:
        seq = prereg.get("sequential", {"method": "none"})
        if seq["method"] == "group_sequential" and seq.get("looks") != (used[-1] if used else 0):
            errs.append(f"prereg.sequential.looks({seq.get('looks')})가 마지막 묶음 번호({used[-1] if used else 0})와 다릅니다")
        if seq["method"] == "none" and len(used) > 1:
            errs.append("순차 검정을 안 하면(method=none) 묶음은 1개여야 합니다")
    _raise("invalid_plan", errs)


def check_experiment_candidates(rows: Iterable[Mapping[str, Any]]) -> None:
    """rows = 넣을 candidates 행들. 기준(is_baseline) 1개, 같은 자리."""
    rows = list(rows)
    errs = []
    if sum(1 for r in rows if r["is_baseline"]) != 1:
        errs.append("기준 후보(지금 구성)를 정확히 1개 넣어야 합니다")
    if len({r["slot_id"] for r in rows}) > 1:
        errs.append("한 실험에는 한 자리의 후보만 넣습니다")
    _raise("invalid_spec", errs)


def check_method(method: Mapping[str, Any], prereg: Mapping[str, Any]) -> None:
    """analyses.method 의 alpha·looks 는 prereg 의 기록용 복사본 — 다르면 거절."""
    errs = []
    if method["correction"]["alpha"] != prereg["alpha"]:
        errs.append("analyses.method.correction.alpha 가 prereg.alpha 와 다릅니다")
    m_seq, p_seq = method.get("sequential", {}), prereg.get("sequential", {"method": "none"})
    if m_seq.get("method", "none") != p_seq["method"] or m_seq.get("looks") != p_seq.get("looks"):
        errs.append("analyses.method.sequential 이 prereg.sequential 과 다릅니다")
    if "forbidden_reject_min" in prereg and method.get("forbidden_reject_min") != prereg["forbidden_reject_min"]:
        errs.append("analyses.method.forbidden_reject_min 이 prereg.forbidden_reject_min 과 다릅니다")
    _raise("invalid_spec", errs)
