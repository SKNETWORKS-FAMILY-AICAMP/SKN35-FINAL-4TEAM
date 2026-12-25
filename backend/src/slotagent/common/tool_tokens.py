"""Static estimates for tool definitions sent to the model."""

import json
from functools import lru_cache

import tiktoken
from requests.exceptions import RequestException


@lru_cache(maxsize=32)
def _encoding(model: str):
    try:
        return tiktoken.encoding_for_model(model), True
    except KeyError:
        return tiktoken.get_encoding("o200k_base"), False


def count_tool_tokens(tools: list[dict], model: str) -> int:
    if not tools:
        return 0
    definitions = [{key: t[key] for key in ("name", "description", "parameters")} for t in tools]
    payload = json.dumps(definitions, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return len(_encoding(model)[0].encode_ordinary(payload))


def candidate_tool_tokens(component: dict, model: str, provider: str) -> dict | None:
    if component["kind"] not in ("tool_bundle", "custom_tool", "tool_search"):
        return None
    tools = component["tools"]
    initial = tools
    if component["kind"] == "tool_search":
        from slotagent.engine.tool_search import SEARCH_TOOL

        always = set(component["search"].get("always_loaded", []))
        initial = [SEARCH_TOOL, *(t for t in tools if t["name"] in always)]
        tools = [SEARCH_TOOL, *tools]
    try:
        return {
            "initial_tokens": count_tool_tokens(initial, model),
            "max_tokens": count_tool_tokens(tools, model),
            "approximate": provider != "openai" or not _encoding(model)[1],
        }
    except RequestException:
        # A cold tokenizer cache may require a network download. Estimates are
        # optional display metadata, never a prerequisite for listing candidates.
        # Do not invent token counts or costs; a later request can retry.
        return None
