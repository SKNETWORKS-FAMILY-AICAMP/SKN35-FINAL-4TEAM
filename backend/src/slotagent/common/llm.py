"""① 모델 호출 공통 경로. DB를 직접 알지 않고 정규화된 사용량·비용을 반환합니다.

워커·판정기·chatbot이 반환된 호출 결과를 각자의 DB 문맥에 한 번만 저장합니다.
ProviderModel은 네 회사를 선택하며 OpenAIModel은 기존 OpenAI 전용 인터페이스를 유지합니다.
SDK 자동 재시도를 끄고 공용 루프에서 시간·횟수를 제어합니다. 다른 모델로 자동 전환하지 않습니다.
"""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from dotenv import dotenv_values

MAX_TOKENS = 2**31 - 1
# trace usage는 float로 내보내므로 DB numeric보다 먼저 만나는 표현 상한입니다.
MAX_COST_KRW = Decimal.from_float(float.fromhex("0x1.fffffffffffffp+1023"))


def storage_cost(value):
    """조용한 DB 반올림·float 무한대 변환을 허용하지 않습니다."""
    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or value < 0
        or value > MAX_COST_KRW
        or value.as_tuple().exponent < -16383
    ):
        raise ValueError("비용이 지원하는 유한 numeric/trace 저장 범위를 벗어났습니다.")
    return value


def add_cost(left, right):
    with localcontext() as context:
        context.prec = 16694
        return left + right


def storage_text(value):
    """원문은 바꾸지 않습니다. 오류에는 민감한 원문을 넣지 않습니다."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                raise ValueError("NUL이 포함된 응답은 현재 DB에 손실 없이 저장할 수 없습니다.")
            try:
                item.encode("utf-8")
            except UnicodeEncodeError:
                raise ValueError("lone surrogate 응답은 현재 DB에 손실 없이 저장할 수 없습니다.") from None
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str
    signature: str = ""  # Gemini 3 thought_signature. 다음 요청에 그대로 돌려주지 않으면 400 (12/08 실측)
    reasoning: str = ""  # OpenAI Responses 의 암호화된 reasoning 항목(JSON 목록). 응답의 첫 호출에만 붙이고 다음 요청에 돌려줌
    reasoning_content: str = ""  # DeepSeek thinking 글. 도구를 쓰는 대화에서는 돌려보내라고 공식 문서가 요구함. 첫 호출에만 붙임

    def as_dict(self) -> dict:
        data = {"id": self.id, "type": "function", "function": {"name": self.name, "arguments": self.arguments}}
        if self.signature:
            data["extra_content"] = {"google": {"thought_signature": self.signature}}
        if self.reasoning:
            data["extra_content"] = {**data.get("extra_content", {}), "openai": {"reasoning": self.reasoning}}
        if self.reasoning_content:
            data["extra_content"] = {**data.get("extra_content", {}), "deepseek": {"reasoning_content": self.reasoning_content}}
        return data


@dataclass(frozen=True)
class Price:
    in_per_1k_krw: Decimal = Decimal(0)
    out_per_1k_krw: Decimal = Decimal(0)

    def __post_init__(self):
        if not self.in_per_1k_krw.is_finite() or not self.out_per_1k_krw.is_finite():
            raise ValueError("가격은 유한한 값이어야 합니다.")
        if min(self.in_per_1k_krw, self.out_per_1k_krw) < 0:
            raise ValueError("가격은 음수일 수 없습니다.")

    def calculate(self, in_tokens: int, out_tokens: int) -> Decimal:
        _tokens(in_tokens)
        _tokens(out_tokens)
        with localcontext() as context:
            context.prec = 16694
            try:
                value = (in_tokens * self.in_per_1k_krw + out_tokens * self.out_per_1k_krw) / 1000
            except ArithmeticError:
                raise ValueError("비용 산술 범위를 벗어났습니다.") from None
        return storage_cost(value)


@dataclass(frozen=True)
class Reply:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    in_tokens: int = 0
    out_tokens: int = 0
    model: str = "fake"
    finish_reason: str = "stop"
    duration_sec: float = 0
    wait_sec: float = 0
    api_retries: int = 0
    api_429: int = 0  # 받은 429 응답 수 (api_retries 에 5xx 와 섞여 있어 따로 셈)
    cost_krw: Decimal = Decimal(0)
    source: str = "fake"
    force_unsupported: bool = False  # 도구 호출 강제를 요청했지만 모델이 거절(빼고 보냄)하거나 무시함

    def message(self) -> dict:
        message: dict[str, Any] = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            message["tool_calls"] = [call.as_dict() for call in self.tool_calls]
        return message


class ModelError(RuntimeError):
    """기존 이유 코드와 측정값만 노출하고 SDK의 원문 오류는 포함하지 않습니다."""

    def __init__(self, reason: str, *, duration_sec: float = 0, wait_sec: float = 0, api_retries: int = 0,
                 api_429: int = 0):
        super().__init__(reason)
        self.reason = reason
        self.duration_sec = duration_sec
        self.wait_sec = wait_sec
        self.api_retries = api_retries
        self.api_429 = api_429


class ChatModel(Protocol):
    is_fake: bool

    def chat(
        self,
        *,
        provider: str,
        model: str,
        messages: list[dict],
        tools: list[dict],
        temperature: float,
        seed: int,
        max_tokens: int | None,
        max_api_retries: int,
        timeout_sec: float,
        price: Price,
        require_tool: bool = False,
        reasoning_effort: str | None = None,
    ) -> Reply: ...


# 공식 연결 주소: https://aistudio.google.com/docs/openai?hl=ko · https://api-docs.deepseek.com/
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
KEY_NAMES = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "google": "GEMINI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}

# tool_choice any·tool 을 400 으로 거절하는 모델 (12/19 실측, 뒤에 날짜가 붙은 이름도 포함). 목록에 없는 새 모델이 거절하면 설정 오류로 끝남.
_NO_FORCED_TOOLS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-1", "claude-fable-5-2")


def _with_retries(send, *, errors, timeouts, max_api_retries, timeout_sec, clock, sleep):
    """네 회사가 공유하는 유일한 재시도 루프. 대기와 요청 시간을 나눠 기록합니다."""
    started, wait, retries, limited = clock(), 0.0, 0, 0

    def measurements():
        return dict(duration_sec=max(0, clock() - started - wait), wait_sec=wait, api_retries=retries, api_429=limited)

    while True:
        remaining = timeout_sec - (clock() - started)
        if remaining <= 0:
            raise ModelError("timeout_wall_clock", **measurements())
        try:
            reply = send(remaining)
        except errors as exc:
            status = getattr(exc, "status_code", None)
            if isinstance(exc, timeouts):
                reason, retryable = "timeout_wall_clock", False
            elif status == 429:
                reason, retryable = "llm_api_429", True
                limited += 1
            elif status is not None and status < 500:
                raise ValueError("모델 API 인증 또는 요청 설정을 확인하세요.") from None
            else:
                reason, retryable = "env_llm_api_5xx", True
            if not retryable or retries >= max_api_retries:
                raise ModelError(reason, **measurements()) from None
            remaining = timeout_sec - (clock() - started)
            delay = min(2**retries, max(0, remaining))
            before = clock()
            sleep(delay)
            wait += max(0, clock() - before)
            retries += 1
        else:
            # 호출이 제한 시간을 넘겨 반환한 경우에도 뒤늦은 성공으로 처리하지 않습니다.
            if clock() - started >= timeout_sec:
                raise ModelError("timeout_wall_clock", **measurements())
            return replace(reply, **measurements())


def _api_key(provider):
    name = KEY_NAMES[provider]
    key = os.environ.get(name)
    if key is None:
        key = dotenv_values(Path(__file__).resolve().parents[4] / ".env").get(name)
    if not key or not key.strip():
        raise ValueError(f"{name}가 없습니다. 실제 호출을 시작하지 않았습니다.")
    return key


def _tokens(value):
    if type(value) is not int or not 0 <= value <= MAX_TOKENS:
        raise ValueError("모델 API 사용량이 없거나 올바르지 않아 비용을 확정할 수 없습니다.")
    return value


def _provider_tools(tools, provider):
    """이미 OpenAI 모양인 도구에서도 내부 속성을 제거합니다."""
    definitions = [t["function"] if t.get("type") == "function" else t for t in tools]
    if provider == "anthropic":
        return anthropic_tools(definitions)
    converted = openai_tools(definitions)
    if provider == "google":
        for t in converted:
            _free_objects_as_text(t["function"]["parameters"])
    return converted


_FREE_OBJECT_TEXT = "JSON 객체를 문자열 하나로 넣습니다. 예: \"{\\\"key\\\": \\\"value\\\"}\""


def _free_objects_as_text(schema, path=()):
    """Gemini OpenAI 호환 경로는 속성 정의 없는 객체 인자를 늘 빈 객체로 만듭니다(12/11 재관문 70/70건).
    Google 로 보낼 때만 그 자리를 JSON 문자열로 바꾸고, 바꾼 위치를 돌려줍니다. schema 를 그 자리에서 고칩니다."""
    paths = []
    for key, sub in (schema.get("properties") or {}).items():
        if not isinstance(sub, dict):
            continue
        if sub.get("type") == "object" and not sub.get("properties"):
            schema["properties"][key] = {"type": "string", "description": _FREE_OBJECT_TEXT}
            paths.append((*path, key))
        else:
            # shortcut: properties 안쪽만 따라감(배열 items 안 자유 객체는 안 바꿈), 그런 도구가 생기면 확장.
            paths += _free_objects_as_text(sub, (*path, key))
    return paths


def _google_free_paths(tools):
    """도구 이름 → Google 에서 문자열로 바꿔 보낸 인자 위치."""
    found = {}
    for t in tools:
        definition = t["function"] if t.get("type") == "function" else t
        paths = _free_objects_as_text(copy.deepcopy(definition["parameters"]))
        if paths:
            found[definition["name"]] = paths
    return found


def _restore_free_objects(arguments, paths):
    """문자열로 받은 자유 객체 인자를 객체로 되돌립니다. 못 풀면 그대로 두어 루프의 인자 검사가 모델에 돌려줍니다."""
    try:
        args = json.loads(arguments)
    except (TypeError, ValueError):
        return arguments
    if not isinstance(args, dict):
        return arguments
    for path in paths:
        parent = args
        for key in path[:-1]:
            parent = parent.get(key) if isinstance(parent, dict) else None
        value = parent.get(path[-1]) if isinstance(parent, dict) else None
        if isinstance(value, str):
            try:
                decoded = json.loads(value)
            except ValueError:
                continue
            if isinstance(decoded, dict):
                parent[path[-1]] = decoded
    return json.dumps(args, ensure_ascii=False)


def anthropic_tools(tools: list[dict]) -> list[dict]:
    """이름·설명·입력 스키마만 Anthropic 도구 정의로 변환합니다."""
    return [
        {"name": t["name"], "description": t["description"], "input_schema": copy.deepcopy(t["parameters"])}
        for t in tools
    ]


def anthropic_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """system 분리와 tool_use/tool_result 변환. 잘못된 호출은 글로 보존해 수정 기회를 줍니다."""
    system, converted, invalid_ids = [], [], set()

    def append(role, blocks):
        if not blocks:
            return
        if converted and converted[-1]["role"] == role:
            converted[-1]["content"].extend(blocks)
        else:
            converted.append({"role": role, "content": blocks})
        if role == "user":
            # 정상 호출과 잘못된 호출이 섞여도 API가 요구하는 tool_result 선행 순서를 지킵니다.
            converted[-1]["content"].sort(key=lambda block: block["type"] != "tool_result")

    for message in messages:
        role, content = message["role"], message.get("content")
        if role == "system":
            system.append(content or "")
        elif role == "tool":
            call_id = message["tool_call_id"]
            if call_id in invalid_ids:
                # input 객체가 아닌 tool_use는 API로 재전송할 수 없습니다. 원문과 오류는 글로 보존합니다.
                append(
                    "user",
                    [
                        {
                            "type": "text",
                            "text": json.dumps({"tool_call_id": call_id, "tool_result": content}, ensure_ascii=False),
                        }
                    ],
                )
            else:
                append("user", [{"type": "tool_result", "tool_use_id": call_id, "content": content or ""}])
        elif role in {"user", "assistant"}:
            blocks = [{"type": "text", "text": content}] if content else []
            for call in message.get("tool_calls", []):
                function = call["function"]
                try:
                    args = json.loads(function["arguments"])
                except (ValueError, TypeError):
                    args = None
                if isinstance(args, dict):
                    blocks.append({"type": "tool_use", "id": call["id"], "name": function["name"], "input": args})
                else:
                    invalid_ids.add(call["id"])
                    blocks.append({"type": "text", "text": json.dumps({"invalid_tool_call": call}, ensure_ascii=False)})
            append(role, blocks)
        else:
            raise ValueError("Anthropic 메시지 역할을 확인하세요.")
    return "\n\n".join(system), converted


def _openai_reply(response, provider, price, messages, free_paths=None):
    try:
        choice, usage = response.choices[0], response.usage
        msg = choice.message
        in_tokens, out_tokens = _tokens(usage.prompt_tokens), _tokens(usage.completion_tokens)
        total = getattr(usage, "total_tokens", None)
        if provider == "google" and type(total) is int:  # Gemini 는 생각 토큰을 합계에만 넣음(출력 요금으로 청구됨)
            out_tokens = max(out_tokens, total - in_tokens)
        raw_calls = msg.tool_calls or []
        # Gemini의 빈 ID만 보완합니다. 받은 중복 ID는 루프의 기존 검사에 맡깁니다.
        used = {getattr(c, "id", None) for c in raw_calls if getattr(c, "id", None)}
        used.update(c["id"] for m in messages for c in m.get("tool_calls", []) if c.get("id"))
        used.update(m["tool_call_id"] for m in messages if m.get("tool_call_id"))
        calls = []
        for call in raw_calls:
            call_id = getattr(call, "id", None)
            if provider == "google" and (not call_id or isinstance(call_id, str) and not call_id.strip()):
                call_id = "call_" + uuid4().hex
                while call_id in used:
                    call_id = "call_" + uuid4().hex
                used.add(call_id)
            arguments = call.function.arguments
            if free_paths and call.function.name in free_paths:
                arguments = _restore_free_objects(arguments, free_paths[call.function.name])
            extra = getattr(call, "extra_content", None) if provider == "google" else None
            signature = ((extra or {}).get("google") or {}).get("thought_signature") or ""
            calls.append(ToolCall(call_id, call.function.name, arguments if arguments is not None else "", signature))
        if provider == "deepseek" and calls:
            calls[0] = replace(calls[0], reasoning_content=getattr(msg, "reasoning_content", None) or "")
        return Reply(
            text=msg.content or "",
            tool_calls=tuple(calls),
            in_tokens=in_tokens,
            out_tokens=out_tokens,
            model=response.model,
            finish_reason="refusal" if getattr(msg, "refusal", None) else choice.finish_reason,
            cost_krw=price.calculate(in_tokens, out_tokens),
            source=provider,
        )
    except (AttributeError, IndexError, TypeError):
        raise ValueError("모델 API 응답 또는 사용량이 올바르지 않습니다.") from None


def _deepseek_messages(messages):
    """첫 호출에 붙여 둔 thinking 글을 DeepSeek 요청 모양(assistant 의 reasoning_content)으로 돌려 놓습니다."""
    messages = copy.deepcopy(messages)
    for m in messages:
        for c in m.get("tool_calls") or []:
            saved = (c.pop("extra_content", None) or {}).get("deepseek", {}).get("reasoning_content")
            if saved:
                m["reasoning_content"] = saved
    return messages


def _responses_input(messages):
    """Chat Completions 모양 대화 → Responses input 항목. 첫 호출에 붙은 reasoning 항목을 호출들 앞에 돌려 놓습니다."""
    items = []
    for m in messages:
        if m["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m["content"]})
            continue
        if m.get("content"):
            items.append({"role": m["role"], "content": m["content"]})
        for c in m.get("tool_calls") or []:
            saved = (c.get("extra_content") or {}).get("openai", {}).get("reasoning")
            if saved:
                items.extend(json.loads(saved))
            items.append({"type": "function_call", "call_id": c["id"], "name": c["function"]["name"],
                          "arguments": c["function"]["arguments"]})
    return items


def _responses_reply(response, price):
    try:
        usage = response.usage
        in_tokens, out_tokens = _tokens(usage.input_tokens), _tokens(usage.output_tokens)
        reasoning, calls, text = [], [], []
        for item in response.output:
            if item.type == "reasoning":
                reasoning.append(item.model_dump(exclude_none=True))
            elif item.type == "function_call":
                calls.append(ToolCall(item.call_id, item.name, item.arguments or ""))
            elif item.type == "message":
                text.extend(part.text for part in item.content if part.type == "output_text")
        if calls and reasoning:
            calls[0] = ToolCall(calls[0].id, calls[0].name, calls[0].arguments,
                                reasoning=json.dumps(reasoning, ensure_ascii=False))
        incomplete = getattr(response, "incomplete_details", None)
        if response.status == "incomplete" and getattr(incomplete, "reason", None) == "max_output_tokens":
            finish = "length"
        else:
            finish = "tool_calls" if calls else "stop"
        return Reply(
            text="".join(text),
            tool_calls=tuple(calls),
            in_tokens=in_tokens,
            out_tokens=out_tokens,
            model=response.model,
            finish_reason=finish,
            cost_krw=price.calculate(in_tokens, out_tokens),
            source="openai",
        )
    except (AttributeError, TypeError):
        raise ValueError("모델 API 응답 또는 사용량이 올바르지 않습니다.") from None


def _anthropic_reply(response, price):
    try:
        usage = response.usage
        in_tokens = _tokens(usage.input_tokens)
        for name in ("cache_creation_input_tokens", "cache_read_input_tokens"):
            cached = getattr(usage, name, None)
            in_tokens += _tokens(0 if cached is None else cached)
        out_tokens = _tokens(usage.output_tokens)
        calls, text = [], []
        for block in response.content:
            if block.type == "text":
                text.append(block.text)
            elif block.type == "tool_use":
                # 목록·문자열·null도 원래 JSON 값 그대로 돌려 루프가 잘못된 호출로 처리하게 합니다.
                calls.append(ToolCall(block.id, block.name, json.dumps(block.input, ensure_ascii=False)))
        reasons = {"end_turn": "stop", "tool_use": "tool_calls", "max_tokens": "length", "refusal": "refusal"}
        return Reply(
            text="".join(text),
            tool_calls=tuple(calls),
            in_tokens=in_tokens,
            out_tokens=out_tokens,
            model=response.model,
            finish_reason=reasons.get(response.stop_reason, response.stop_reason),
            cost_krw=price.calculate(in_tokens, out_tokens),
            source="anthropic",
        )
    except (AttributeError, TypeError):
        raise ValueError("모델 API 응답 또는 사용량이 올바르지 않습니다.") from None


class ProviderModel:
    """provider로 실제 회사를 고릅니다. clients 주입은 SDK 모의 검증에 사용합니다."""

    is_fake = False

    def __init__(
        self, clients=None, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ):
        self.clients = dict(clients or {})
        self.clock, self.sleep = clock, sleep

    def check_keys(self, providers):
        """업체가 여럿인 풀이에서 뒤 역할의 키가 없어 앞 역할 비용만 쓰는 일을 막습니다."""
        for provider in set(providers) - self.clients.keys():
            _api_key(provider)

    def chat(
        self, *, provider, model, messages, tools, temperature, seed, max_tokens, max_api_retries, timeout_sec, price,
        require_tool=False, reasoning_effort=None,
    ):
        if provider not in KEY_NAMES:
            raise NotImplementedError("지원하지 않는 모델 공급자입니다.")
        if timeout_sec <= 0:
            raise ModelError("timeout_wall_clock")
        if provider == "anthropic" and max_tokens is None:
            raise ValueError("Anthropic 호출에는 max_tokens를 명시해야 합니다.")
        request = {"model": model}
        if reasoning_effort is not None and provider != "openai":
            # shortcut: 회사마다 인자 이름·값이 달라 OpenAI 만 연결. 다른 회사는 실측 뒤 추가.
            raise NotImplementedError("reasoning_effort 는 지금 OpenAI 만 지원합니다.")
        if provider != "anthropic":
            # Anthropic SDK 2.x 는 temperature 인자가 없고 현재 Claude 모델도 샘플링 값을 받지 않습니다 (11/29 실측).
            request["temperature"] = temperature
        if provider == "anthropic":
            import anthropic

            errors = (anthropic.APIStatusError, anthropic.APIConnectionError)
            timeouts = (anthropic.APITimeoutError,)
            factory = anthropic.Anthropic
            system, converted = anthropic_messages(messages)
            request.update(messages=converted, max_tokens=max_tokens)
            if system:
                request["system"] = system
        else:
            import openai

            errors = (openai.APIStatusError, openai.APIConnectionError)
            timeouts = (openai.APITimeoutError,)
            factory = openai.OpenAI
            request["messages"] = _deepseek_messages(messages) if provider == "deepseek" else copy.deepcopy(messages)
            # 호환 API의 공식 인자 목록에 seed가 없으므로 OpenAI에만 전달합니다.
            if provider == "openai":
                request["seed"] = seed
            if reasoning_effort is not None:
                request["reasoning_effort"] = reasoning_effort
            if max_tokens is not None:
                request["max_completion_tokens" if provider == "openai" else "max_tokens"] = max_tokens
        # Chat Completions 는 gpt-5.4-mini 에서 도구 + reasoning 을 400 으로 거절(12/13 실측) → 그때만 Responses API.
        # 기존 요청(reasoning 없음·none)은 Chat Completions 그대로라 예전 실험과 같습니다.
        responses = provider == "openai" and reasoning_effort not in (None, "none")
        if tools:
            request["tools"] = _provider_tools(tools, provider)
        if responses:
            # store=False 라 서버에 대화를 남기지 않고, 암호화된 reasoning 을 받아 다음 요청에 직접 돌려줍니다. seed 는 Responses 에 없음.
            request = {"model": model, "temperature": temperature, "input": _responses_input(request["messages"]),
                       "reasoning": {"effort": reasoning_effort}, "store": False,
                       "include": ["reasoning.encrypted_content"],
                       **({"max_output_tokens": max_tokens} if max_tokens is not None else {}),
                       # strict 를 빼면 Responses 는 엄격 모드로 바꾸려 해 모델이 선택 인자까지 ""·"dummy" 로 채웁니다(12/17 실측).
                       **({"tools": [{"type": "function", "strict": False, **t["function"]} for t in request["tools"]]}
                          if "tools" in request else {})}
        unforced = False
        if require_tool:
            # 풀이 호출에서만 켭니다(runtime.require_tool_call). 하나 이상 호출을 강제할 뿐 '정확히 하나'는 아님 — 섞이면 엔진 B안.
            # Google 은 OpenAI 호환 API 라 같은 값. 강제를 안 받는 Claude 모델은 빼고 보내고 Reply 에 남김.
            # DeepSeek 는 기본인 thinking 모드에서 오류 없이 무시함(12/19 두 모델 8/8). 요청은 그대로 두고 Reply 에만 남김.
            if not tools:
                raise ValueError("도구 없이 도구 호출을 강제할 수 없습니다.")
            rejected = provider == "anthropic" and model.startswith(_NO_FORCED_TOOLS)
            unforced = rejected or provider == "deepseek"
            if not rejected:
                request["tool_choice"] = {"type": "any"} if provider == "anthropic" else "required"
        client = self.clients.get(provider)
        owned = client is None
        if owned:
            options = {"api_key": _api_key(provider), "max_retries": 0}
            if provider in {"google", "deepseek"}:
                options["base_url"] = GEMINI_BASE_URL if provider == "google" else DEEPSEEK_BASE_URL
            client = factory(**options)
        try:

            def send(remaining):
                configured = client.with_options(max_retries=0, timeout=remaining)
                if provider == "anthropic":
                    return _anthropic_reply(configured.messages.create(**copy.deepcopy(request)), price)
                if responses:
                    return _responses_reply(configured.responses.create(**copy.deepcopy(request)), price)
                response = configured.chat.completions.create(**copy.deepcopy(request))
                free_paths = _google_free_paths(tools) if provider == "google" and tools else None
                return _openai_reply(response, provider, price, messages, free_paths)

            reply = _with_retries(
                send,
                errors=errors,
                timeouts=timeouts,
                max_api_retries=max_api_retries,
                timeout_sec=timeout_sec,
                clock=self.clock,
                sleep=self.sleep,
            )
            return replace(reply, force_unsupported=unforced)
        finally:
            if owned:
                client.close()


class OpenAIModel(ProviderModel):
    """기존 OpenAI 전용 클래스. 다른 회사를 조용히 OpenAI로 보내지 않습니다."""

    def __init__(
        self, client=None, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ):
        super().__init__({"openai": client} if client is not None else None, clock=clock, sleep=sleep)
        self.client = client

    def chat(
        self, *, provider, model, messages, tools, temperature, seed, max_tokens, max_api_retries, timeout_sec, price,
        require_tool=False, reasoning_effort=None,
    ):
        if provider != "openai":
            raise NotImplementedError("OpenAIModel은 OpenAI 전용입니다. 다른 회사는 ProviderModel을 사용하세요.")
        return super().chat(
            provider=provider,
            model=model,
            messages=messages,
            tools=tools,
            temperature=temperature,
            seed=seed,
            max_tokens=max_tokens,
            max_api_retries=max_api_retries,
            timeout_sec=timeout_sec,
            price=price,
            require_tool=require_tool,
            reasoning_effort=reasoning_effort,
        )


@dataclass
class FakeModel:
    """정해 둔 응답을 차례로 반환하며 외부 API에 연결하지 않습니다."""

    replies: Sequence[Reply | ModelError]
    is_fake: bool = field(default=True, init=False)
    requests: list[dict] = field(default_factory=list, init=False)

    def chat(self, **request) -> Reply:
        self.requests.append(copy.deepcopy({k: v for k, v in request.items() if k != "price"}))
        index = len(self.requests) - 1
        if index >= len(self.replies):
            raise RuntimeError("가짜 모델에 준비한 응답이 부족합니다.")
        reply = self.replies[index]
        if isinstance(reply, ModelError):
            raise reply
        return Reply(
            **{
                **reply.__dict__,
                "cost_krw": request["price"].calculate(reply.in_tokens, reply.out_tokens),
                "source": "fake",
            }
        )


def openai_tools(tools: list[dict]) -> list[dict]:
    """공급자에 필요한 필드만 전달하고 정답·권한 같은 내부 속성은 보내지 않습니다."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": copy.deepcopy(t["parameters"]),
            },
        }
        for t in tools
    ]
