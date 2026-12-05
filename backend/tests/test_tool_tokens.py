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
