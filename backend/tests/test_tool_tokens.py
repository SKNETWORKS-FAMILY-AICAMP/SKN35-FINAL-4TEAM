from requests.exceptions import ConnectionError

from slotagent.common import tool_tokens
from slotagent.common.tool_tokens import candidate_tool_tokens, count_tool_tokens
from slotagent.engine.tool_search import SEARCH_TOOL


def test_search_counts_initial_and_fully_loaded_definitions():
    tool = {"name": "lookup", "description": "조회", "parameters": {"type": "object"}}
    component = {"kind": "tool_search", "tools": [tool], "search": {}}
    counts = candidate_tool_tokens(component, "gpt-5.4-mini", "openai")
    assert counts["initial_tokens"] == count_tool_tokens([SEARCH_TOOL], "gpt-5.4-mini")
    assert counts["max_tokens"] > counts["initial_tokens"]
    component["search"]["always_loaded"] = ["lookup"]
    counts = candidate_tool_tokens(component, "claude", "anthropic")
    assert counts["approximate"]
    assert counts["initial_tokens"] == counts["max_tokens"]
    assert count_tool_tokens([], "gpt-5.4-mini") == 0

def test_unavailable_tokenizer_omits_optional_estimates(monkeypatch):
    tool = {"name": "lookup", "description": "read", "parameters": {"type": "object"}}
    component = {"kind": "tool_bundle", "tools": [tool]}

    def unavailable(_model):
        raise ConnectionError("tokenizer download unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(tool_tokens, "_encoding", unavailable)
        assert candidate_tool_tokens(component, "gpt-5.4-mini", "openai") is None

    # A temporary network failure must not poison the cache.
    assert candidate_tool_tokens(component, "gpt-5.4-mini", "openai")["initial_tokens"] > 0
