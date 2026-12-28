"""Probe both new A/B tool bundles over the same containerized server. No LLM or DB."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'packs/it_ops/v0.1'
sys.path.insert(0, str(ROOT / 'scripts'))
from prepare_filtered_ab import build
from slotagent.engine.eng_stdio import LocalStdioConfig


def check(image):
    plan = build()
    source = PACK / 'practice/filter_server.py'
    command = ['docker', 'run', '--rm', '-i', '--network=none', '--read-only', '--cap-drop=ALL',
               '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m',
               '--mount', f'type=bind,source={source.resolve()},target=/app/filter_server.py,readonly']
    for filename in ['deployments.json', 'issues.json', 'operations.json']:
        command += ['--mount', f'type=bind,source={(PACK / "data" / filename).resolve()},target=/data/{filename},readonly']
    command += ['--entrypoint', 'python', image, '/app/filter_server.py', '--manifest', '/app/servers.json', '--data-dir', '/data']
    collected = {}
    for label, spec in plan['candidate_specs'].items():
        snapshot = {'mcp_servers': spec['mcp_servers'], 'tools': spec['tools']}
        with LocalStdioConfig({'github': command}, timeout_sec=30, startup_timeout_sec=30).open(snapshot) as call:
            repo = 'acme/payment-service'
            probes = [('list_deployments', {'repo': repo}), ('list_issues', {'repo': repo}), ('list_operation_releases', {'repo': repo})]
            if label == 'B':
                probes[:2] = [('query_deployments', {'repo': repo, 'environment': 'production', 'status': 'failure'}),
                              ('query_issues', {'repo': repo, 'state': 'open', 'unassigned': True})]
            collected[label] = [json.loads(call(name, args, 30)) for name, args in probes]
    assert collected['B'][0] == [row for row in collected['A'][0] if row['environment'] == 'production' and row['status'] == 'failure']
    assert collected['B'][1] == [row for row in collected['A'][1] if row['state'] == 'open' and not row['assignees']]
    assert collected['A'][2] == collected['B'][2]
    return {'passed': True, 'kind': 'actual_Docker_stdio_tool_bundle_probe_not_model_AB', 'image': image,
            'adapter_readonly_bind_sha256': hashlib.sha256(source.read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
            'actual_tool_calls': 6, 'data_content_hashes': plan['data_content_hashes'],
            'returned_rows': {label: [len(rows) for rows in values] for label, values in collected.items()},
            'paid_model_calls': 0, 'model_filter_uptake_verified': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker-image', required=True)
    parser.add_argument('--report', type=Path, required=True)
    options = parser.parse_args()
    result = check(options.docker_image)
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))
