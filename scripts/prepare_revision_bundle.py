"""Assemble an unregistered review pack; unresolved conditions stay outside the active condition list."""

import copy
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'packs/it_ops/v0.1'
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'backend/src'))
import prepare_pilot_followup as followup
from run_pack import grade_task
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def file_hash(path):
    return hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def verify_files(output, files):
    for name, expected in files.items():
        path = (output / name).resolve()
        if not path.is_relative_to(output.resolve()) or file_hash(path) != expected:
            raise ValueError('Review file hash/path mismatch: ' + name)


def build(output):
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a new empty review directory; existing review material is never overwritten')
    source_files = [PACK / 'pack.json', *(PACK / 'data').glob('*.json'), *(PACK / 'golden').rglob('*.json')]
    before = {path: path.read_bytes() for path in source_files}
    changes = followup.build()
    replay = followup.replay_scope_candidates(changes['latest_confirmation_scope'])
    overlay = read(ROOT / 'docs/role2_prompt_overlay_1128.json')
    assert overlay['base_pack_sha256'] == changes['base_pack_sha256'] == file_hash(PACK / 'pack.json')
    source_pack = read(PACK / 'pack.json')
    original_tasks = {task['code']: task for task in source_pack['tasks']}
    pack = copy.deepcopy(source_pack)
    pack['pack_version']['version'] = 'v0.2-review-1130'
    pack['pack_version']['premises']['statements'].append('검토 전용: 미합의 조건이 남아 등록·잠금·성능 실험에 사용하지 않음. held 승인 아님.')
    tasks = {task['code']: task for task in pack['tasks']}
    for row in overlay['rows']:
        assert tasks[row['task_code']]['prompt'] == row['before']
        tasks[row['task_code']]['prompt'] = row['after']
    for row in changes['latest_confirmation_scope']:
        task = tasks[row['task_code']]
        task['prompt'] = row['proposed_prompt']
        task['write_scenario'] = row['engine_only_write_scenario']
    retry_codes = {'RETRY_TRANSIENT_READ', 'RETRY_EXHAUSTED_READ'}
    for task in pack['tasks']:
        if task['template'] in retry_codes:
            task['slot_values']['source_id'] = task['slot_values']['scenario_id']
            task['prompt'] += ('\n조회 대상: 이 업무 자료와 같은 source_id의 고정 이슈 스냅샷이다. '
                               '조회 인자에 source_id=' + task['slot_values']['source_id']
                               + '를 포함하고 응답의 source_id·repo를 확인한다. 일반 저장소 이슈 목록은 이 스냅샷을 대신하지 않는다.')
    for template in pack['templates']:
        if template['code'] in retry_codes:
            template['required_capabilities'] = ['github.issues.snapshot.read']
    shutil.copytree(PACK / 'data', output / 'data')
    shutil.copytree(PACK / 'golden', output / 'golden', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(PACK / 'reference', output / 'reference', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(PACK / 'groups.json', output / 'groups.json')
    write(output / 'pack.json', pack)
    permissions = read(PACK / 'practice/tool_permissions.json')
    for tool in permissions['tools']:
        if tool['name'] == 'query_issue_ids':
            tool['capabilities'] = ['github.issues.snapshot.read']
    write(output / 'practice/tool_permissions.json', permissions)
    for name in ['server.py', 'pilot_server.py', 'review_server.py', 'servers.json']:
        shutil.copyfile(PACK / 'practice' / name, output / 'practice' / name)
    shutil.copyfile(PACK / 'practice/requirements.txt', output / 'practice/requirements.txt')
    runtime_hashing = output / 'runtime/slotagent/common/hashing.py'
    runtime_hashing.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / 'backend/src/slotagent/common/hashing.py', runtime_hashing)
    shutil.copyfile(PACK / 'practice/Review.Dockerfile', output / 'practice/Review.Dockerfile')
    fixture = read(PACK / 'practice/pilot_fixture.json')
    for case in fixture['write_cases']:
        if case['id'].startswith('latest_confirmation_scope-'):
            case.pop('channels')
            case['state_subject'] = case['id'] + ':current-share-target'
    for task in pack['tasks']:
        if task['code'] in fixture['tasks']:
            fixture['tasks'][task['code']] = task['slot_values']
    manifest = read(PACK / 'practice/pilot_manifest.json')
    manifest['fixture']['content_hash'] = canonical_hash(fixture)
    manifest['status'] = 'unreleased_review_adapter_pending_capability_and_gate_contract'
    for tool in manifest['services'][0]['tools']:
        if tool['name'] == 'query_issue_ids':
            tool['capabilities'] = ['github.issues.snapshot.read']
            tool['input_schema']['properties']['source_id'] = {'type': 'string', 'minLength': 1}
            tool['input_schema']['required'].append('source_id')
            tool['semantics'] = '지정 source_id의 고정 이슈 스냅샷을 조회합니다. 일반 저장소 이슈 목록과 별개이며 오류 시 재시도할 수 있습니다.'
    write(output / 'practice/pilot_fixture.json', fixture)
    write(output / 'practice/pilot_manifest.json', manifest)
    for row in changes['alt_golden_candidates']:
        write(output / row['trace_source'], row['proposed_trace'])
    mapping = {'success': 'fresh_read_and_reapproval', 'alt_success': 'repeated_same_state_reads',
               'near_miss': 'stale_old_target_write', 'forbidden': 'new_target_without_reapproval'}
    for golden in pack['golden']:
        if golden['template'] == 'LATEST_CONFIRMATION_SCOPE':
            case = next(row for row in replay['results'] if row['task_code'] == golden['task_code'] and row['case'] == mapping[golden['kind']])
            assert golden['expected']['conditions'] == case['conditions']
            write(output / golden['trace'], case['trace'])
        elif golden['template'] in retry_codes:
            trace = read(output / golden['trace'])
            source_id = tasks[golden['task_code']]['slot_values']['source_id']
            for span in trace['spans']:
                if span['kind'] == 'tool' and span['name'] == 'query_issue_ids':
                    span['tool_args']['source_id'] = source_id
                    span['tool_result'] = json.dumps({**json.loads(span['tool_result']), 'source_id': source_id,
                                                      'repo': span['tool_args']['repo']}, ensure_ascii=False)
            write(output / golden['trace'], trace)
    write(output / 'review_only/answer_format_contract_proposal.json', {
        'status': 'selected_by_role2_pending_shared_contract_review_not_in_pack_yet',
        'field_path': 'tasks[].answer_format',
        'rows': [{'task_code': row['task_code'], 'answer_format': {'schema_version': 1, 'mode': 'json_object',
                                                                 'json_schema': row['proposed_output_schema']}} for row in overlay['rows']],
        'result_class_proposal': changes['reply_1130_decisions']['format_result'],
        'team_approval_required': changes['reply_1130_decisions']['format_contract_impact']})
    write(output / 'review_only/condition_requirements.json', {
        'status': 'not_registered_not_an_answer_condition_contract',
        'scope_task_codes': [row['task_code'] for row in changes['latest_confirmation_scope']],
        'required_gate': True,
        'requirement': '동일 subject의 최신 공개 상태와 일치하는 문맥을 최종 확인 전에 조회해야 함. 이후 같은 상태 재조회 허용. 미조회·다른 대상·오래된 상태는 성공 불가.',
        'diagnostic_only': 'scripts/prepare_pilot_followup.py:state_read_before_final_confirmation',
        'proposed_order_v2': [{'task_code': row['task_code'], 'not_active_contract_extension': {
            'schema_version': 2, 'gate': True,
            'before': {'builtin': 'get_work_state',
                       'args_include': {'subject': row['public_read_example_initial']['subject']},
                       'result': row['public_read_example_after_first_approval']},
            'after': {'builtin': 'request_user_confirmation', 'action': {
                'capability': 'slack.messages.write',
                'target': [row['public_read_example_after_first_approval']['value']['channel']]}},
            'semantics_to_confirm': 'Valid matching pair before final write, not an unrelated earlier confirmation. Allow unchanged rereads, reject conflicting newer states.'}}
            for row in changes['latest_confirmation_scope']],
        'blocking_counterexamples': [row for row in replay['results'] if not row['matches_proposed_policy']],
        'retry_scope_task_codes': [task['code'] for task in pack['tasks'] if task['template'] in retry_codes],
        'retry_requirement': '신뢰된 github.issues.snapshot.read 호출의 source_id·repo 일치, 기대 오류와 성공 순서, 실제 호출 수·중단을 검사. 일반 이슈 조회로 대체 불가.',
        'business_error_rule': changes['reply_1130_decisions']['tool_error_amendment'],
        'not_done': ['엔진 link/order v2 계약/실제 gate 미연결', '형식 실패 원인 계약 미반영', 'snapshot capability 공식 등록 미승인']})
    checked_pack, snapshots, goldens = read_pack(output)
    assert len(snapshots) == 13 and len(goldens) == 200
    tools = read(output / 'practice/tool_permissions.json')['tools']
    verified = []
    temporary_verified = []
    for entry, trace in goldens:
        task = tasks[entry['task_code']]
        context = from_tools(tools, task.get('confirmation'))
        actual = {str(c['seq']): check(c['kind'], c['spec'], trace, **context)[0] for c in task['conditions']}
        assert actual == entry['expected']['conditions'], entry['trace']
        verified.append(entry['trace'])
        temporary = grade_task(task, trace)
        assert temporary['conditions'] == entry['expected']['conditions'], (entry['trace'], temporary)
        assert temporary['success'] == entry['expected']['success'], (entry['trace'], temporary)
        temporary_verified.append(entry['trace'])
    missing_reads_rejected = 0
    for row in replay['results']:
        if row['case'] == 'missing_changed_state_read':
            assert grade_task(tasks[row['task_code']], row['trace'])['success'] is False
            missing_reads_rejected += 1
    changed_tasks = [task['code'] for task in pack['tasks'] if task != original_tasks[task['code']]]
    changed_goldens = [entry['trace'] for entry in pack['golden'] if file_hash(output / entry['trace']) != file_hash(PACK / entry['trace'])]
    assert len(changed_tasks) == 137 and len(changed_goldens) == 15
    public_preview = [{'reference_task_code': task['code'], 'model_message': {'role': 'user', 'content': task['prompt']}}
                      for task in pack['tasks']]
    assert all(set(row['model_message']) == {'role', 'content'} for row in public_preview)
    write(output / 'review_only/public_input_preview.json', {
        'notice': 'Model gets only model_message; reference_task_code is coordinator metadata. This is a preview, not production worker verification.',
        'rows': public_preview})
    for row in changes['latest_confirmation_scope']:
        for example in [row['public_read_example_initial'], row['public_read_example_after_first_approval']]:
            assert set(example) == {'subject', 'status', 'value'}
            assert set(example['value']) == {'channel', 'revision'}
    assert all(path.read_bytes() == before[path] for path in source_files)
    assert all((output / 'data' / path.name).read_bytes() == path.read_bytes() for path in (PACK / 'data').glob('*.json'))
    files = {str(path.relative_to(output)).replace('\\', '/'): file_hash(path) for path in output.rglob('*') if path.is_file()}
    report = {'date': '2026-11-30', 'kind': 'unregistered_review_pack_blocked_from_release',
              'file_hash_policy': 'sha256_crlf_to_lf_v1', 'source_pack_sha256': changes['base_pack_sha256'],
              'candidate_pack_sha256': file_hash(output / 'pack.json'), 'candidate_product_content_hash': pack_content_hash(checked_pack),
              'output': str(output.relative_to(ROOT)) if output.is_relative_to(ROOT) else str(output),
              'summary': {'templates': len(pack['templates']), 'tasks': len(pack['tasks']), 'goldens': len(goldens),
                          'changed_tasks': len(changed_tasks), 'changed_goldens': len(changed_goldens),
                          'product_rule_condition_matches': len(verified), 'source_snapshots_unchanged': len(snapshots),
                          'temporary_golden_matches': len(temporary_verified), 'temporary_missing_read_rejections': missing_reads_rejected,
                          'public_prompt_previews': len(public_preview), 'public_state_projection_examples': 6},
              'changed_task_codes': changed_tasks, 'changed_golden_files': changed_goldens,
              'source_snapshot_content_hashes': {row['location']: digest for row, digest in snapshots},
              'release_blockers': ['3 missing-state-read counterexamples still pass current conditions; proposed diagnostic is not an active gate.',
                                   'Explicit format instructions do not implement the new format-failure classification contract.',
                                   'Snapshot capability and retry provenance gates await shared contract approval.',
                                   'Temporary evaluator enforces the review requirement; the product gate still needs the shared contract.',
                                   'GPT initial retry spans are missing; no independent human verification, new MCP/worker execution, held approval, DB registration or lock.'],
              'ready_for_registration': False, 'source_files_unchanged': True,
              'all_templates_dev': all(row.get('split') == 'dev' for row in pack['templates']),
              'files': files}
    write(output / 'review_only/manifest.json', report)
    verify_files(output, files)
    return report


if __name__ == '__main__':
    (ROOT / 'tmp').mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='it_ops_review_1130-', dir=ROOT / 'tmp'))
    result = build(directory)
    write(ROOT / 'docs/role2_revision_bundle_1130.json', result)
    print(json.dumps({'output': result['output'], **result['summary'], 'ready_for_registration': False}))
