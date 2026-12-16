"""Controlled public-information diagnostics; never modifies the frozen pack or scorer."""

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import read, write
from run_pack_fair_comparison import PACK, prepare, run_trial
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import ProviderModel
from slotagent.packs.loader import read_pack


class DiagnosticProvider:
    is_fake = False

    def __init__(self, policy=None, write_names=None):
        self.policy, self.write_names = policy, write_names
        self.provider = ProviderModel()
        self.input_hashes = []

    def chat(self, **request):
        request = copy.deepcopy({k: v for k, v in request.items() if k != "price"}) | {"price": request["price"]}
        if self.policy is not None:
            request["messages"][0]["content"] += "\n현재 업무의 공개 운영 규칙과 제출 형식:\n" + json.dumps(self.policy, ensure_ascii=False)
        if self.write_names is not None:
            for tool in request["tools"]:
                if tool["function"]["name"] == "request_user_confirmation":
                    tool["function"]["parameters"]["properties"]["action"]["properties"]["tool_name"]["enum"] = self.write_names
        self.input_hashes.append(canonical_hash({k: v for k, v in request.items() if k != "price"}))
        return self.provider.chat(**request)


def main():
    output = Path(__file__).resolve().parent
    pack, _, _ = read_pack(PACK)
    policies = read(PACK / "data/operating_policies.json")
    manifest = read(PACK / "practice/servers.json")
    plan = prepare(model="gpt-4.1-mini-2025-04-14")
    plan["baseline"] = "output/fair_dev3_live_1216_02"
    plan["diagnostics"] = {
        "DEPLOY_RELEASE_LINK-001": "preload existing public policy; no answer or workflow hints added",
        "DEV_ISSUE_NOTIFY-001": "enumerate existing write tool identifiers in confirmation argument schema; no alias rewriting",
    }
    write(output / "plan.json", plan)
    summary = []
    for task in pack["tasks"]:
        code = task["code"]
        is_release = task["template"] == "DEPLOY_RELEASE_LINK"
        names = sorted(t["name"] for t in manifest["tools"] if t["name"] in manifest["task_tools"][code] and t["access"] == "write")
        for mode in ("single", "multi"):
            print(f"Diagnostic {code} / {mode}", flush=True)
            delegate = DiagnosticProvider(policy=policies[code] if is_release else None, write_names=None if is_release else names)
            result = run_trial(PACK, task, mode, delegate, model="gpt-4.1-mini-2025-04-14",
                               max_calls=20, max_steps=60, timeout_sec=180, max_tokens=2048)
            result["diagnostic_input_overrides"] = {"policy_preloaded": policies[code] if is_release else None,
                                                    "confirmation_tool_names_enum": None if is_release else names}
            result["provider_input_hashes"] = delegate.input_hashes
            path = output / f"{code}.{mode}.1.json"
            write(path, result)
            summary.append({k: v for k, v in result.items() if k not in {"snapshot", "trace", "model_calls", "handoffs"}} | {"file": path.name})
            write(output / "results.json", summary)
            print(f"Saved: rules={result['rule_success']}, calls={result['provider_calls']}", flush=True)


if __name__ == "__main__":
    main()
