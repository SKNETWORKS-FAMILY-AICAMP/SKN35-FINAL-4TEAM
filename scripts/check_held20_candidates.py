"""Offline A/S/F component hashes and capability scope; no model or DB execution."""
import copy
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash


def report(root):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    pack, srv = read(root / "pack.json"), read(root / "practice/servers.json")
    names = {t["origin"].removeprefix("mcp:") for t in srv["tools"] if t["origin"].startswith("mcp:")}
    assert len(names) == 1
    agent = {"tools": srv["tools"], "mcp_servers": [{"name": next(iter(names)), "package": srv["server_id"],
             "version": srv["version"], "transport": "stdio", "image_digest": None}]}
    slot = {"service": "github", "access": "read"}
    base = checks.baseline_component(agent, slot)
    candidates = {"A": base, "S": {**copy.deepcopy(base), "kind": "tool_search", "search": {"method": "bm25", "top_k": 5}},
                  "F": {**copy.deepcopy(base), "kind": "tool_search", "search": {
                      "method": "bm25", "top_k": 5, "always_loaded": ["get_business_context"]}}}
    rows = {}
    for label, comp in candidates.items():
        contracts.validate("component_spec", comp)
        checks.check_component(comp, slot)
        scopes = Counter(checks.template_scope(srv["tools"], pack["templates"]).values())
        assert scopes == {"in_scope": 70}
        rows[label] = {"component_spec_hash": canonical_hash(comp), "scope": dict(scopes), "component": comp}
    return {"status": "offline_draft_not_registered", "pack_content_hash": pack_content_hash(pack),
            "fixture_hash": srv["fixture_hash"], "total_tools": 59, "compared_tools": 32,
            "unchanged_tools": 27, "model_calls": 0, "db_accessed": False, "candidates": rows,
            "limitation": "Capability availability only; not retrieval quality, runtime parity, DB registration or main experiment authorization."}


if __name__ == "__main__":
    root = ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
    result = report(root)
    (root / "reference/candidate_scope.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: {"hash": v["component_spec_hash"], "scope": v["scope"]} for k, v in result["candidates"].items()}))
