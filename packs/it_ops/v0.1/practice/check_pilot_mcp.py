"""Run scripted goldens through real MCP reads and the engine fake-write proxy; no model API or DB."""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

from server import PracticeData
from slotagent.common import contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import merge_snapshot
from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_pipeline import check_conditions

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
ROOT = PACK.parents[2]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def snapshot(manifest_path=None):
    examples = ROOT / 'contracts/examples'
    source = read(examples / 'slot_and_candidates.json')
    result = merge_snapshot(read(examples / 'agent_version.json'), source['slot'], source['candidates'][0])
    manifest = read(manifest_path or HERE / 'pilot_manifest.json')
    result['tools'] = [
        {'name': tool['name'], 'description': tool['semantics'], 'parameters': tool['input_schema'],
         'service': 'slack' if tool['name'] == 'post_message' else 'github', 'access': tool['access'],
         'origin': 'mcp:github', 'capabilities': tool['capabilities'],
         **({'call_capabilities': tool['call_capabilities']} if tool.get('call_capabilities') else {}),
         **({'write_mode': 'fake'} if tool['access'] == 'write' else {})}
        for tool in manifest['services'][0]['tools']]
    result['runtime'].update(max_steps=60, timeout_sec=120)
    return contracts.validate('config_snapshot', result)


def check(docker_image=None, pack_dir=PACK, review=False):
    here = pack_dir / 'practice'
    pack = read(pack_dir / 'pack.json')
    tasks = {task['code']: task for task in pack['tasks']}
    manifest = read(here / 'pilot_manifest.json')
    selected = [entry for entry in pack['golden'] if entry['template'] in manifest['template_codes']
                and entry['kind'] in {'success', 'alt_success'}]
    snap = snapshot(here / 'pilot_manifest.json')
    prereg = read(ROOT / 'contracts/examples/experiment.json')['prereg']
    results = []
    base_names = set(PracticeData(here / 'servers.json', pack_dir / 'data').tools)
    cases = [(entry, read(pack_dir / entry['trace']), entry['expected']['success']) for entry in selected]
    if review:
        from run_pack import grade_task
        cases.extend(({'task_code': row['task_code'], 'template': 'LATEST_CONFIRMATION_SCOPE', 'kind': 'missing_read_counterexample',
                       'trace': 'review_only/condition_requirements.json', 'expected': {'conditions': row['conditions']}}, row['trace'], False)
                     for row in read(pack_dir / 'review_only/condition_requirements.json')['blocking_counterexamples'])
    for entry, trace, temporary_expected in cases:
        task = tasks[entry['task_code']]
        calls = [span for span in trace['spans'] if span['kind'] == 'tool']
        replies = [Reply(tool_calls=(ToolCall(str(index), span['name'], json.dumps(span['tool_args'])),),
                         in_tokens=1, out_tokens=1) for index, span in enumerate(calls)]
        model = FakeModel([*replies, Reply(text=trace['final_answer'], in_tokens=1, out_tokens=1)])
        if docker_image:
            command = ['docker', 'run', '--rm', '-i', '--network=none', '--read-only', '--cap-drop=ALL',
                       '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m']
            for filename in ['deployments.json', 'issues.json', 'operations.json']:
                command += ['--mount', f'type=bind,source={(pack_dir / "data" / filename).resolve()},target=/data/{filename},readonly']
            command += [docker_image, '--task-code', task['code']]
        else:
            command = [sys.executable, '-u', str(here / ('review_server.py' if review else 'pilot_server.py')),
                       '--manifest', str(here / 'pilot_manifest.json'), '--data-dir', str(pack_dir / 'data'), '--task-code', task['code']]
        stdio = LocalStdioConfig({'github': command}, timeout_sec=30, startup_timeout_sec=30)
        with stdio.open(snap) as call_tool:
            result = run_agent(snap, task['prompt'], task['seed'], Dependencies(model, call_tool), prereg=prereg,
                               confirmation=task.get('confirmation'), write_scenario=task.get('write_scenario')).trace
        assert result['run_outcome'] == 'completed', (entry['trace'], result['run_outcome'])
        conditions = [{**copy.deepcopy(condition), 'answer_condition_id': condition['seq']} for condition in task['conditions']]
        observed = {str(row.seq): row.passed for row in check_conditions(conditions, result, from_snapshot(snap, task.get('confirmation')))}
        assert observed == entry['expected']['conditions'], (entry['trace'], observed, entry['expected']['conditions'])
        actual_reads = [span for span in result['spans'] if span['kind'] == 'tool'
                        and any(tool['name'] == span['name'] and tool['access'] == 'read' for tool in snap['tools'])]
        for old, actual in zip([span for span in calls if span['name'] in {r['name'] for r in actual_reads}], actual_reads, strict=True):
            if old['name'] not in base_names:
                assert json.loads(old['tool_result']) == json.loads(actual['tool_result']), (entry['trace'], old['name'])
        if review:
            temporary = grade_task(task, result)
            assert temporary['success'] == temporary_expected, (task['code'], entry['kind'], temporary)
        results.append({'template': entry['template'], 'task_code': task['code'], 'kind': entry['kind'],
                        'read_calls': len(actual_reads), 'conditions': observed, 'passed': True,
                        **({'temporary_success': temporary['success']} if review else {})})
        print(f"PASS {entry['template']} {entry['kind']}", flush=True)
    return {'kind': 'scripted_model_real_MCP_and_engine_rules_not_model_performance', 'passed': True,
            'transport': 'docker_stdio' if docker_image else 'local_stdio', 'image': docker_image,
            'templates': len({row['template'] for row in results}), 'traces': len(results),
            'actual_mcp_read_calls': sum(row['read_calls'] for row in results), 'external_model_calls': 0,
            'pack_sha256': hashlib.sha256((pack_dir / 'pack.json').read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
            'fixture_content_hash': manifest['fixture']['content_hash'],
            'temporary_rejections': sum(row.get('temporary_success') is False for row in results),
            'database_or_worker_verified': False, 'results': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker-image')
    parser.add_argument('--pack-dir', type=Path, default=PACK)
    parser.add_argument('--review', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT / 'tmp/pilot-mcp-1128.json')
    options = parser.parse_args()
    if options.review:
        sys.path.insert(0, str(PACK / 'reference'))
    report = check(options.docker_image, options.pack_dir.resolve(), options.review)
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'results'}))
