"""① 외부 에이전트와 모델 사이의 로컬 중계. 에이전트를 고치지 않고 모델 호출·토큰·비용·역할 사이 입력을 기록합니다.

에이전트는 모델 주소만 SLOTAGENT_MODEL_URL 로 바꾸고, 키 자리에는 시행 토큰을 씁니다. 실제 키는 이 중계만 압니다.
한 시행에 모델이 여럿이면 요청에 적힌 모델 이름으로 업체 주소·키·가격을 고릅니다.
요청·응답은 고치지 않고 그대로 전달합니다. 업체 쪽에서 실행되는 도구(웹 검색 등)와 주소로 붙인 자료는 컨테이너의 인터넷 차단을
지나쳐 공개된 정답에 닿을 수 있어 거절합니다. OpenAI Chat Completions·Responses, Anthropic Messages, Gemini generateContent 모양을 받습니다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

import httpx2
from starlette.responses import JSONResponse

from slotagent.common.llm import Price
from slotagent.engine.write_proxy import SUBMIT

PREFIX = "/model/v1"
_PATHS = {PREFIX + path: path for path in ("/chat/completions", "/responses", "/messages")}
_GEMINI = re.compile(r"/model/v1beta(/models/([\w.\-]+):(?:streamGenerateContent|generateContent))")
MODEL_KEY_HEADERS = ("x-api-key", "x-goog-api-key")   # Anthropic·Gemini 클라이언트가 키를 보내는 곳
_TEXT_BYTES = 16 * 1024
# 에이전트 쪽에서 실행되는 도구 종류만 통과. 모르는 종류는 업체가 실행하는 것으로 보고 거절합니다.
_LOCAL_TOOL = re.compile(r"function|custom|local_shell|apply_patch|(bash|text_editor|memory|computer)_\d+")
_PROVIDER_FIELDS = ("mcp_servers", "plugins")   # tools 밖에서 업체 검색·MCP 를 켜는 칸
_STORED_FIELDS = ("prompt", "cachedContent", "cached_content")   # 업체에 저장해 둔 요청. 안에 든 도구·자료를 볼 수 없음


def _clip(value) -> dict:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    raw = text.encode("utf-8", "replace")
    return {"text": raw[:_TEXT_BYTES].decode("utf-8", "ignore"), "sha256": hashlib.sha256(raw).hexdigest(),
            "truncated": len(raw) > _TEXT_BYTES}


def _request(body: dict) -> dict:
    """역할을 가를 지시문과, 마지막 모델 출력 뒤에 새로 들어온 입력(도구 응답·다른 역할의 보고)."""
    items = body.get("messages", body.get("input", body.get("contents")))
    items = items if isinstance(items, list) else [{"role": "user", "content": items}]
    system = [i for i in items if isinstance(i, dict) and i.get("role") in {"system", "developer"}]
    rest = [i for i in items if i not in system]
    last = max((n for n, i in enumerate(rest) if isinstance(i, dict)
                and (i.get("role") in {"assistant", "model"} or i.get("type") in {"function_call", "reasoning"})), default=-1)
    shown = _shown(body)
    return {"instructions": _clip([body.get("instructions") or body.get("system") or body.get("systemInstruction"), *(i.get("content") for i in system)]),
            "new_input": _clip(rest[last + 1:]), "offered_tools": [d["name"] for d in shown],
            "offered_hashes": [definition_hash(d) for d in shown]}


def _max_output(body: dict) -> int | None:
    config = body.get("generationConfig")
    found = [v for v in (*(body.get(k) for k in ("max_tokens", "max_completion_tokens", "max_output_tokens")),
                         config.get("maxOutputTokens") if isinstance(config, dict) else None) if type(v) is int and v > 0]
    return max(found, default=None)


def _definitions(tools) -> list[dict]:
    """모델에 보인 도구의 이름·설명·인자. 업체마다 다른 칸 이름만 맞추고 내용은 그대로 둡니다."""
    return [{"name": item.get("name") or item.get("type") or "?",   # 업체 내장 도구는 이름 없이 종류만 옴
             "description": item.get("description") or "",
             "parameters": next((item[k] for k in ("parameters", "input_schema", "parametersJsonSchema", "parameters_json_schema", "format") if item.get(k)), {})}
            for tool in (tools if isinstance(tools, list) else [])
            for item in tool.get("functionDeclarations") or tool.get("function_declarations") or [tool.get("function") or tool]]


def _tool_items(body: dict) -> list[dict]:
    """도구 목록을 담을 수 있는 입력 항목. Responses 는 넘겨받은 역할의 도구를 tools 대신 여기에 넣기도 합니다."""
    return [item for key in ("messages", "input", "contents") if isinstance(body.get(key), list)
            for item in body[key] if isinstance(item, dict)]


def _shown(body: dict) -> list[dict]:
    """이 요청에서 모델에 보인 도구 전부. 거절 검사(_provider_tool)와 같은 자리를 봅니다."""
    return [*_definitions(body.get("tools")), *(d for item in _tool_items(body) for d in _shown(item))]


def definition_hash(tool: dict) -> str:
    """사람이 확인한 도구와 실행 때 모델에 보인 도구가 같은지 대조하는 값(② 12/20)."""
    text = json.dumps([tool["name"], tool["description"], tool["parameters"]], ensure_ascii=False, sort_keys=True)
    return "sha256:" + hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _provider_tool(body: dict) -> bool:
    if body.get("web_search_options") is not None or any(body.get(field) for field in _PROVIDER_FIELDS):   # 검색은 {} 로도 켜짐
        return True
    tools = body.get("tools") or []
    if not isinstance(tools, list):
        return True
    for tool in tools:
        if not isinstance(tool, dict):
            return True
        if "functionDeclarations" in tool or "function_declarations" in tool:   # Gemini: 한 항목에 검색이 같이 올 수 있음
            if len(tool) > 1:
                return True
        elif not _LOCAL_TOOL.fullmatch(str(tool.get("type") or ("function" if "name" in tool or "function" in tool else ""))):
            return True
    return any(_provider_tool(item) for item in _tool_items(body))


def _unique_keys(pairs: list) -> dict:
    """원문을 그대로 보내므로, 업체가 우리와 다른 값을 읽을 수 있는 겹친 칸은 거절합니다."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate_key")
    return dict(pairs)


def _remote_content(value) -> bool:
    """업체가 대신 내려받는 주소 첨부. 도구 인자는 보지 않고 내용 블록만 따라갑니다."""
    if isinstance(value, list):
        return any(_remote_content(item) for item in value)
    if not isinstance(value, dict):
        return False
    image = value.get("image_url")
    image = image.get("url") if isinstance(image, dict) else image
    source = value.get("source")
    return bool(value.get("file_url") or value.get("fileData") or value.get("file_data") and "type" not in value
                or isinstance(image, str) and not image.lower().startswith("data:")
                or isinstance(source, dict) and source.get("type") == "url"
                or any(_remote_content(value.get(key)) for key in ("content", "parts", "output", "source", "functionResponse", "function_response")))


def _payload(raw: bytes, streamed: bool) -> dict:
    """응답 하나로 모은 객체. 스트림이면 조각을 합칩니다."""
    if not streamed:
        return json.loads(raw)
    content, calls, merged, blocks, usage = "", {}, {}, {}, {}
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        event = json.loads(line[5:])
        if isinstance(event.get("response"), dict):   # Responses: 마지막 사건이 응답 전체를 가짐
            merged = event["response"]
            continue
        if event.get("type") == "message_start":   # Anthropic: 내용은 조각으로, 사용량은 처음과 끝에 나눠 옴
            merged = event["message"]
            usage.update(merged.get("usage") or {})
        elif event.get("type") == "content_block_start":
            blocks[event["index"]] = {**event["content_block"], "json": ""}
        elif event.get("type") == "content_block_delta":
            block, delta = blocks[event["index"]], event["delta"]
            block["text"] = block.get("text", "") + delta.get("text", "")
            block["json"] += delta.get("partial_json", "")
        elif event.get("type") == "message_delta":
            usage.update({k: v for k, v in (event.get("usage") or {}).items() if v is not None})
        elif "candidates" in event or "usageMetadata" in event:   # Gemini: 조각마다 같은 모양
            parts = [p for c in event.get("candidates") or [] for p in (c.get("content") or {}).get("parts") or []]
            merged = {**merged, **event, "candidates": [{"content": {"parts": [
                *(merged["candidates"][0]["content"]["parts"] if merged else []), *parts]}}]}
        if "choices" not in event:
            continue
        merged["model"] = event.get("model") or merged.get("model")
        merged["usage"] = event.get("usage") or merged.get("usage")
        for choice in event["choices"]:
            delta = choice.get("delta") or {}
            content += delta.get("content") or ""
            for part in delta.get("tool_calls") or []:
                call = calls.setdefault(part.get("index", 0), {"name": "", "arguments": ""})
                for key in call:
                    call[key] += (part.get("function") or {}).get(key) or ""
    if blocks:
        return {**merged, "usage": usage, "content": [
            {**b, "input": json.loads(b["json"] or "{}")} if b["type"] == "tool_use" else b for b in blocks.values()]}
    if content or calls:
        merged["choices"] = [{"message": {"content": content, "tool_calls": [{"function": c} for c in calls.values()]}}]
    return merged


def _response(data: dict) -> dict:
    usage = data.get("usage") or {}
    if "candidates" in data:
        parts = [p for c in data["candidates"] for p in (c.get("content") or {}).get("parts") or []]
        usage = data["usageMetadata"]
        # 사고 토큰은 candidatesTokenCount 밖에 있어 합계에서 입력을 뺍니다.
        return {"model": data.get("modelVersion"),
                "text": "".join(p.get("text", "") for p in parts if not p.get("thought")),
                "tool_calls": [{"name": p["functionCall"]["name"],
                                "arguments": json.dumps(p["functionCall"].get("args") or {}, ensure_ascii=False)}
                               for p in parts if "functionCall" in p],
                "in_tokens": usage["promptTokenCount"],
                "out_tokens": usage["totalTokenCount"] - usage["promptTokenCount"]}
    if "choices" in data:
        message = data["choices"][0]["message"] if data["choices"] else {}
        text, calls = message.get("content") or "", [c["function"] for c in message.get("tool_calls") or []]
    elif data.get("type") == "message":
        text = "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")
        calls = [{"name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)}
                 for b in data["content"] if b["type"] == "tool_use"]
        # 캐시로 읽고 쓴 입력도 엔진(common/llm.py)과 같이 입력에 더합니다.
        usage = {**usage, "input_tokens": usage["input_tokens"] + sum(
            usage.get(k) or 0 for k in ("cache_creation_input_tokens", "cache_read_input_tokens"))}
    else:
        output = data.get("output") or []
        text = "".join(p.get("text", "") for i in output if i.get("type") == "message" for p in i.get("content") or [])
        calls = [i for i in output if i.get("type") == "function_call"]
    out = usage.get("completion_tokens", usage.get("output_tokens"))
    if type(usage.get("total_tokens")) is int and type(usage.get("prompt_tokens")) is int and type(out) is int:
        out = max(out, usage["total_tokens"] - usage["prompt_tokens"])   # Gemini 는 사고 토큰을 합계에만 넣음
    return {"model": data.get("model"), "text": text,
            "tool_calls": [{"name": c["name"], "arguments": c["arguments"]} for c in calls],
            "in_tokens": usage.get("prompt_tokens", usage.get("input_tokens")),
            "out_tokens": out}


@dataclass(frozen=True)
class Route:
    """모델 하나의 업체 주소·실제 키·가격."""

    base_url: str
    api_key: str = field(repr=False)
    price: Price | None = None


class ModelRelay:
    """more: 역할마다 모델이 다른 에이전트의 나머지 모델 {이름: Route}. 호출 한도는 모든 모델·역할이 같이 씁니다."""

    def __init__(self, base_url: str, api_key: str, model: str, *, price: Price | None = None,
                 max_calls: int = 60, transport=None, more: dict[str, Route] | None = None):
        self.routes = {**(more or {}), model: Route(base_url, api_key, price)}
        self.max_calls, self._transport = max_calls, transport

    def _refusal(self, trial, body, model) -> str | None:
        if trial.remaining_sec() <= 0:
            return "attempt_closed"
        if not isinstance(body, dict) or not isinstance(model, str) or model not in self.routes:
            return "model_not_allowed"
        if _provider_tool(body) or any(body.get(field) for field in _STORED_FIELDS):
            return "provider_tool_not_allowed"
        if any(_remote_content(body.get(key)) for key in (
                "messages", "input", "contents", "system", "systemInstruction", "system_instruction")):
            return "remote_content_not_allowed"
        if len(trial.model_calls) >= self.max_calls:
            return "max_model_calls"
        before = getattr(trial, "before_model", None)
        return before() if before is not None else None

    @staticmethod
    def _headers(request, api_key: str) -> dict:
        headers = {"Content-Type": "application/json", "Accept-Encoding": "identity"}
        if _GEMINI.fullmatch(request.url.path):
            return {**headers, "x-goog-api-key": api_key}
        if not request.url.path.endswith("/messages"):
            return {**headers, "Authorization": f"Bearer {api_key}"}
        return {**headers, "x-api-key": api_key,
                **{k: request.headers[k] for k in ("anthropic-version", "anthropic-beta") if k in request.headers}}

    async def __call__(self, request, send, trial, role: str | None = None):
        gemini = _GEMINI.fullmatch(request.url.path)
        path = gemini[1] if gemini else _PATHS.get(request.url.path)
        raw = await request.body()
        try:
            body = json.loads(raw, object_pairs_hook=_unique_keys)
        except ValueError:
            body = None
        model = gemini[2] if gemini else body.get("model") if isinstance(body, dict) else None
        refusal = "path_not_supported" if path is None or request.method != "POST" else self._refusal(trial, body, model)
        if refusal:
            trial.model_rejections.append(refusal)
            # 429·5xx 는 에이전트가 다시 시도하므로 403 으로 끊습니다.
            await JSONResponse({"error": {"message": refusal, "type": "slotagent_relay"}}, 403)(
                request.scope, request.receive, send)
            return
        route = self.routes[model]
        # 시작할 때 아직 안 끝난 호출. 시계 눈금(윈도우 약 16ms)보다 짧게 겹친 것도 알 수 있게 번호로 남깁니다.
        overlaps = [c["call"] for c in trial.model_calls if "duration_sec" not in c]
        record = {"call": len(trial.model_calls) + 1, "requested_model": model,
                  **({"overlaps": overlaps} if overlaps else {}), "started_at": datetime.now(UTC).isoformat(),
                  "at_sec": trial.timeout_sec - trial.remaining_sec(), "status": None,
                  **({"role": role} if role else {}), **_request(body),
                  "request_bytes": len(raw), "max_output": _max_output(body)}
        trial.model_calls.append(record)
        trial.definitions |= {definition_hash(d): d for d in _shown(body)}
        begun, chunks, streamed, finished, sent = time.monotonic(), [], False, False, False
        try:
            async with asyncio.timeout(trial.remaining_sec()), httpx2.AsyncClient(
                transport=self._transport, timeout=None
            ) as http, http.stream("POST", route.base_url.rstrip("/") + path, params=request.url.query, content=raw,
                                 headers=self._headers(request, route.api_key)) as reply:
                record["status"] = reply.status_code
                kind = reply.headers.get("content-type", "application/json")
                streamed = kind.startswith("text/event-stream")
                await send({"type": "http.response.start", "status": reply.status_code,
                            "headers": [(b"content-type", kind.encode("latin-1"))]})
                sent = True
                async for chunk in reply.aiter_raw():
                    chunks.append(chunk)
                    await send({"type": "http.response.body", "body": chunk, "more_body": True})
            finished = True
            await send({"type": "http.response.body", "body": b""})
        except (TimeoutError, httpx2.HTTPError) as exc:
            record["error"] = type(exc).__name__
            if sent:
                raise   # 이미 보낸 응답을 정상으로 끝내지 않음
            await JSONResponse({"error": {"message": "upstream_unavailable", "type": "slotagent_relay"}}, 502)(
                request.scope, request.receive, send)
        finally:
            record["duration_sec"], record["complete"] = time.monotonic() - begun, finished
            if (record["status"] or 0) >= 400:
                record["error_body"] = _clip(b"".join(chunks).decode("utf-8", "replace").replace(route.api_key, "[REDACTED]"))
            if record["status"] == 200:
                try:
                    record.update(_response(_payload(b"".join(chunks), streamed)))
                except (ValueError, KeyError, TypeError, AttributeError):
                    record["error"] = record.get("error", "unreadable_response")
            if getattr(trial, "on_model", None) is not None:
                trial.on_model(record)

    def usage(self, calls: list[dict]) -> tuple[dict, float | None]:
        """(합계, 비용). 사용량을 모르는 호출이 하나라도 있으면 합계를 추정하지 않고 비워 둡니다."""
        # 업체가 오류로 답한 호출만 사용량 없이 0 으로 봄. 응답 전에 끊긴 호출은 과금됐을 수 있어 모름.
        billed = [c for c in calls if c["status"] is None or c["status"] < 400]
        known = all(type(c.get(k)) is int for c in billed for k in ("in_tokens", "out_tokens"))
        total = {k: sum(c[k] for c in billed) if known else None for k in ("in_tokens", "out_tokens")}
        cost = None
        prices = [self.routes[c["requested_model"]].price for c in billed]
        if known and None not in (prices or [r.price for r in self.routes.values()]):
            cost = float(sum((p.calculate(c["in_tokens"], c["out_tokens"]) for p, c in zip(prices, billed, strict=True)), Decimal(0)))
        return {"model_calls": len(calls), **total}, cost


def requested_submission(calls: list[dict]) -> str | None:
    """모델이 마지막으로 부르려던 제출 도구의 인자. 클라이언트가 붙이는 서버 이름 앞말은 허용합니다."""
    return next((c["arguments"] for call in reversed(calls) for c in reversed(call.get("tool_calls", []))
                 if same_tool(c["name"], SUBMIT)), None)


def same_tool(seen: str, ours: str) -> bool:
    return seen == ours or seen.endswith(("_" + ours, "." + ours))


def outside_tools(calls: list[dict], ours, confirmed=()) -> dict:
    """게이트웨이를 거치지 않는 에이전트 자체 도구. 무엇을 했는지 모르므로 이름이라도 드러냅니다.

    confirmed: 사람이 확인한 넘기기·메모 도구. 이름이 정확히 같을 때만 뺍니다(② 12/19)."""
    def outside(names):
        return sorted({name for name in names if name not in confirmed and not any(same_tool(name, own) for own in ours)})
    return {"offered": outside(n for c in calls for n in c["offered_tools"]),
            "called": outside(t["name"] for c in calls for t in c.get("tool_calls", []))}
