# ruff: noqa: E402

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import prepare_role2_engine_handoff as handoff


def test_read_gate_is_required_scoped_and_idempotent():
    pack = {"tasks": [{"code": "sample", "template": "RETRY_EXHAUSTED_READ",
                       "slot_values": {"repo": "acme/example"},
                       "conditions": [{"seq": 1, "kind": "end_state", "spec": {}}]}]}
    assert handoff.add_read_gates(pack) == ["sample"]
    first = copy.deepcopy(pack)
    handoff.add_read_gates(pack)
    assert pack == first
    condition = pack["tasks"][0]["conditions"][-1]
    assert condition["spec"]["gate"] is True
    assert condition["spec"]["call"]["args_include"] == {"repo": "acme/example"}


def test_current_pack_has_real_read_rejections_and_explicit_engine_gaps():
    pack = handoff.read(handoff.PACK / "pack.json")
    tools = handoff.read(handoff.PACK / "practice/servers.json")["tools"]
    requirements, cases = handoff.acceptance_cases(pack, handoff.PACK, tools)
    assert len(requirements) == 15
    supported_negatives = [c for c in cases if c["case"] in {"no_read_forged_answer", "wrong_repository"}]
    assert len(supported_negatives) == 18
    assert all(not c["current_rule_result"]["success"] for c in supported_negatives)
    assert all(c["status"] == "pending_engine" for c in cases if c["case"] == "wrong_cursor")
    label_positives = [c for c in cases if c["case"] in {"reordered_labels", "additional_label"}]
    assert len(label_positives) == 12 and all(c["required_success"] for c in label_positives)
