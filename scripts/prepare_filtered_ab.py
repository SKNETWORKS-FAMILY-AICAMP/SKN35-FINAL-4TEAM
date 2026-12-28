"""Prepare a new 3-vs-3 tool-interface comparison and exact-equivalence witnesses; no model calls."""

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'packs/it_ops/v0.1'
sys.path.insert(0, str(PACK / 'practice'))
from filter_server import FilterData
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash


def build():
    old = json.loads((PACK / 'practice/ab_plan.json').read_text(encoding='utf-8'))
    data = FilterData(PACK / 'practice/servers.json', PACK / 'data')
    candidates = {}
    for label, names in [('A', ['list_deployments', 'list_issues', 'list_operation_releases']),
                         ('B', ['query_deployments', 'query_issues', 'list_operation_releases'])]:
        spec = copy.deepcopy(old['candidate_specs']['B'])
        for server in spec['mcp_servers']:
            server.pop('image_digest', None)
            server['package'] = 'slotagent-it-ops-filter-review'
        spec['tools'] = [{'name': name, 'description': data.tools[name]['semantics'], 'parameters': data.tools[name]['input_schema'],
                          'service': 'github', 'origin': 'mcp:github', 'access': 'read',
                          'capabilities': data.tools[name]['capabilities']} for name in names]
        contracts.validate('agent_spec', spec)
        candidates[label] = spec
    repo = 'acme/payment-service'
    broad_runs = data.call('list_deployments', {'repo': repo})
    filtered_runs = data.call('query_deployments', {'repo': repo, 'environment': 'production', 'status': 'failure'})
    assert filtered_runs == [row for row in broad_runs if row['environment'] == 'production' and row['status'] == 'failure']
    broad_issues = data.call('list_issues', {'repo': repo})
    filtered_issues = data.call('query_issues', {'repo': repo, 'state': 'open', 'unassigned': True})
    assert filtered_issues == [row for row in broad_issues if row['state'] == 'open' and not row['assignees']]
    assert len(filtered_runs) < len(broad_runs) and len(filtered_issues) < len(broad_issues)
    return {'date': '2026-11-30', 'status': 'new_design_not_executed_not_replacement_for_old_AB',
            'comparison': 'A: repository raw lists; B: repository plus explicit filters. Three tools each, same fixed MCP inventory/data; no computed answers.',
            'candidate_specs': candidates, 'tasks': old['tasks'], 'tasks_count': 26, 'templates': 8,
            'model': old['model'], 'instructions': old['instructions'],
            'worker_stdio': {'kind': 'local', 'servers': {'github': [sys.executable, str(PACK / 'practice/filter_server.py')]}},
            'data_content_hashes': data.hashes,
            'interface_hashes': {label: canonical_hash(spec['tools']) for label, spec in candidates.items()},
            'preflight_witnesses': [{'kind': 'deployments', 'A_rows': len(broad_runs), 'B_rows': len(filtered_runs), 'same_matching_records': True},
                                    {'kind': 'issues', 'A_rows': len(broad_issues), 'B_rows': len(filtered_issues), 'same_matching_records': True}],
            'preflight_before_paid_run': ['Freeze model/instructions/runtime/format/gates/seeds/budget and archive all prompts/spans/results.',
                                          'Small real-model preflight must show actual filtered calls; scripted witnesses do not prove model uptake.',
                                          'B requires repo and at least one filter on query tools. Both candidates keep the same data coverage and 3 tools.',
                                          'Treat missing timestamp fields as unavailable, not a proven empty scope.',
                                          'No superiority/equivalence claim from the earlier 26 pairs; preserve old results.'],
            'paid_model_calls': 0}


if __name__ == '__main__':
    result = build()
    (ROOT / 'docs/role2_filtered_ab_1130.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result['preflight_witnesses']))
