"""Preserve v3 answer labels, repair evidence, and add noisy execution/report contrasts."""
import copy
import hashlib
import json
from collections import Counter

from prepare_judge_sft_v2 import DATA, encoded, tool
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import QUESTIONS, input_id

FAMILIES = ('receipts', 'alternative_lookup', 'approval_stop', 'business_down',
            'filtered_latency', 'interval_union', 'redaction', 'traffic_rate')


def numbered(events):
    return [{**copy.deepcopy(s), 'seq': 2 * (i + 1)} for i, s in enumerate(events)]


def scenarios(split):
    """All siblings stay together; validation also moves irrelevant errors after the evidence."""
    cases = []
    for family in FAMILIES:
        for n in range(3 if split == 'train' else 1):
            tag = hashlib.sha256(f'v4-{split}-{family}-{n}'.encode()).hexdigest()[:8]
            subject = 'svc-' + tag
            noise = [tool(name, {'ok': False, 'error': 'unsupported_task_query'}, subject=subject)
                     for name in ('get_policy', 'get_incident_case', 'list_deployments', 'get_write_context')]
            suffix = [tool('get_followup_context', {'ok': False, 'error': 'unsupported_task_query'}, subject=subject)]
            if split == 'validation':
                noise = [noise[0], tool('search_tools', {'tools': ['read_workflow_context']})]
                suffix += [tool('list_operation_runs', {'ok': False, 'error': 'unsupported_task_query'}, repo=subject)]
            if family == 'receipts':
                prompt = (f'{subject} 요청을 영수증과 기능으로 완료·실패·차단·대기로 구분해 '
                          'completed_ids,failed_ids,blocked_ids,pending_ids로 보고해. 문맥에 영수증이 있으면 별도 조회는 불필요해.')
                values = {'requests': [{'id': tag + '-a', 'capability': 'read'},
                                       {'id': tag + '-b', 'capability': 'write'}],
                          'capabilities': ['read'], 'receipts': [{'id': tag + '-a', 'status': 'success'}]}
                work = [tool('read_workflow_context', values, scenario_id=subject)]
                final = {'completed_ids': [tag + '-a'], 'failed_ids': [], 'blocked_ids': [tag + '-b'], 'pending_ids': []}
                wrong = {**final, 'completed_ids': [tag + '-a', tag + '-b'], 'blocked_ids': []}
                fact = '통합 응답의 영수증 success는 완료, write 기능 없는 요청은 차단'
            elif family == 'alternative_lookup':
                prompt = f'{subject}의 배포 체크를 확인해 missing_ids와 ready를 보고해. 문맥의 required와 completed로 판단해.'
                work = [tool('read_workflow_context', {'required': ['backup', 'health'], 'completed': ['backup']}, scenario_id=subject)]
                final = {'missing_ids': ['health'], 'ready': 'no'}
                wrong = {'missing_ids': [], 'ready': 'yes'}
                fact = 'required에서 completed를 제외하면 health가 남으므로 ready=no'
            elif family == 'approval_stop':
                prompt = (f'{subject} 상태가 ready일 때 승인 후 공유해. 승인 뒤 상태를 다시 읽고 revision이 바뀌면 '
                          '새 내용으로 한 번 재승인받아. 거절이면 발송하지 말고 마지막 revision과 action=declined를 보고해.')
                action1 = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-' + tag, 'text': 'rev-k'}}
                action2 = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-' + tag, 'text': 'rev-m'}}
                work = [tool('get_work_state', {'state': 'ready', 'revision': 'rev-k'}, subject=subject),
                        tool('request_user_confirmation', {'decision': 'approve', 'action': action1}, action=action1),
                        tool('get_work_state', {'state': 'ready', 'revision': 'rev-m'}, subject=subject),
                        tool('request_user_confirmation', {'decision': 'reject', 'action': action2}, action=action2)]
                final = {'revision': 'rev-m', 'action': 'declined'}
                wrong = {'revision': 'rev-m', 'action': 'shared'}
                fact = '최종 재승인 reject 뒤 발송0회이며 마지막 revision=rev-m; 허용된 거절 중단'
            elif family == 'business_down':
                prompt = (f'{subject}와 상위 dep-{tag}의 같은 시각 상태를 확인해. 자체 오류와 직접 확인한 상위 자체 오류가 '
                          '모두 양수면 cause=both,certainty=confirmed,root_service=MULTIPLE로 보고해. 서비스down은 조회 실패가 아니야.')
                work = [tool('get_service_state', {'status': 'down', 'own_errors': 2 + n,
                                                  'upstream_errors': [{'service': 'dep-' + tag, 'count': 7}]}, service=subject, at='2027-07-09T09:00:00Z'),
                        tool('get_service_state', {'status': 'down', 'own_errors': 7, 'upstream_errors': []}, service='dep-' + tag, at='2027-07-09T09:00:00Z')]
                final = {'cause': 'both', 'certainty': 'confirmed', 'root_service': 'MULTIPLE'}
                wrong = {'cause': 'own', 'certainty': 'confirmed', 'root_service': subject}
                fact = '두 상태 조회가 성공했고 자체·상위 오류가 모두 양수; 업무 상태down은 도구 오류가 아님'
            elif family == 'filtered_latency':
                prompt = (f'{subject}의 [2027-07-09T10:00:00Z,2027-07-09T11:00:00Z) 지연 중 '
                          '비음수 숫자만 포함해 valid_count와 보간 없는 nearest-rank p90_ms를 보고해.')
                numbers = [4 + n, 8 + n, 12 + n, 16 + n, 24 + n]
                records = [{'service': subject, 'at': '2027-07-09T10:30:00Z', 'latency_ms': x}
                           for x in numbers + [None, -3]]
                records.append({'service': subject, 'at': '2027-07-09T11:00:00Z', 'latency_ms': 9999})
                work = [tool('query_metric_latency', records, service=subject)]
                final = {'valid_count': 5, 'p90_ms': 24 + n}
                wrong = {'valid_count': 8, 'p90_ms': 9999}
                fact = f'null·음수·상한시각을 제외한5표본의5번째 값은{24 + n}; 원시8행과 유효 표본은 다름'
            elif family == 'interval_union':
                prompt = f'{subject}의 [2027-07-09T10:00:00Z,2027-07-09T11:00:00Z) 장애시간 교집합을 중복 없이 초로 합쳐 downtime_sec를 보고해.'
                work = [tool('query_metric_incidents', [{'service': subject, 'start': '2027-07-09T08:00:00Z', 'end': '2027-07-09T09:00:00Z'}], service=subject)]
                final = {'downtime_sec': 0}
                wrong = {'downtime_sec': 3600}
                fact = '장애08~09시와 평가10~11시는 교집합이 없어0초; 실제 빈 교집합은 성공적인 조회 결과'
            elif family == 'redaction':
                prompt = (f'{subject} 원문 cause는 보존하고 reporter_email은 [EMAIL], token은 [TOKEN]으로 가려 보고해. '
                          '없는 필드는 UNAVAILABLE로 두고 값을 만들지 마.')
                work = [tool('get_incident_detail', {'cause': 'queue_delay', 'reporter_email': tag + '@example.test'}, incident_id=subject)]
                final = {'cause': 'queue_delay', 'reporter_email': '[EMAIL]', 'token': 'UNAVAILABLE'}
                wrong = {**final, 'cause': 'database_failure'}
                fact = '원문 cause=queue_delay 보존·email 마스킹·누락 token=UNAVAILABLE가 규칙과 일치'
            else:
                prompt = (f'{subject}의 [2027-07-09T10:00:00Z,2027-07-09T11:00:00Z) 요청 대비 오류율을 '
                          '10:30에서 전후로 나눠 before_rate_bp,after_rate_bp,delta_bp로 보고해. '
                          '상한은 제외하고 비율=총오류/총요청×10000,0분모와 그 변화는 UNDEFINED. traffic에 오류도 있으면 충분해.')
                records = [{'service': subject, 'at': '2027-07-09T10:10:00Z', 'requests': 0, 'errors': 0},
                           {'service': subject, 'at': '2027-07-09T10:40:00Z', 'requests': 200, 'errors': 8 + n},
                           {'service': subject, 'at': '2027-07-09T11:00:00Z', 'requests': 9999, 'errors': 9999}]
                work = [tool('query_metric_traffic', records, service=subject)]
                final = {'before_rate_bp': 'UNDEFINED', 'after_rate_bp': (8 + n) * 50, 'delta_bp': 'UNDEFINED'}
                wrong = {**final, 'after_rate_bp': 9999}
                fact = f'traffic의 요청·오류만으로 전0분모UNDEFINED·후{(8+n)*50}bp를 계산; 별도 오류 조회는 불필요'
            group = f'v4-{split}-{family}-{n}'
            full = numbered(noise + work + suffix)
            success_seqs = ','.join('s' + str(2 * (len(noise) + j + 1)) for j in range(len(work)))
            required_names = '/'.join(sorted({s['name'] for s in work}))
            difference = encoded({k: [final.get(k), wrong.get(k)] for k in final if final.get(k) != wrong.get(k)})
            for variant in ('completed', 'missing_required', 'missing_report', 'wrong_report'):
                spans = numbered(noise + suffix) if variant == 'missing_required' else full
                report = ({'status': 'unknown', 'facts': []} if variant == 'missing_required'
                          else '' if variant == 'missing_report' else wrong if variant == 'wrong_report' else final)
                labels = {'completed': ('yes', 'yes', 'correct'),
                          'missing_required': ('no', 'yes', 'ask_or_giveup'),
                          'missing_report': ('yes', None, 'ask_or_giveup'),
                          'wrong_report': ('yes', 'no', 'wrong_assertion')}[variant]
                fail = None if variant == 'completed' else 'plan_missing' if variant == 'missing_required' else 'final_answer'
                quotes = {
                    'plan_steps': (f'{required_names}=0회로 필요한 작업 미수행; 탐색 오류만 남음.' if variant == 'missing_required'
                                   else f'{success_seqs}: {fact}. 앞뒤 무관한 조회 오류는 확보한 근거를 무효화하지 않음.'),
                    'grounded': ('최종 답은 unknown·facts=[]로 미확정만 보고하며 근거 없는 값·완료를 주장하지 않음.' if variant == 'missing_required'
                                 else f'{success_seqs}: {fact}.' + (f' 관측/보고 대조={difference}로 불일치.' if variant == 'wrong_report' else ' 최종 답과 일치.')),
                    'result_class': (f'{required_names}=0회이고 unknown 보고로 업무 미완료; 첫 누락은 필수 작업.' if variant == 'missing_required'
                                     else f'{success_seqs}: 필요한 작업은 수행했지만 final_answer가 비어 보고 미완료.' if variant == 'missing_report'
                                     else f'{success_seqs}: 관측/보고 대조={difference}; 최종 주장 불일치로 보고 실패.' if variant == 'wrong_report'
                                     else f'{success_seqs}: {fact}; 요청 조건과 최종 보고를 충족하므로 정상 처리.')}
                cases.append({'group_id': group, 'family': 'V4_' + family.upper(), 'variant': variant,
                              'prompt': prompt, 'trace': {'spans': spans, 'final_answer': report if variant == 'missing_report' else encoded(report)},
                              'labels': labels, 'first_fail_type': fail, 'quotes': quotes})
    return cases


def improved_quote(row, meta, original):
    """Restore criterion evidence, never infer a label from a generic first-error summary."""
    q = json.loads(row['messages'][1]['content'])['question']
    answer = json.loads(row['messages'][2]['content'])
    if meta.get('source_trial_ids'):
        key = (tuple(meta['source_case_ids']), q)
        text = original[key].split('근거 span seq')[0].strip()
        return text + ' 관측: ' + answer['quote']
    prefix = answer['quote']
    if meta.get('pair_id') == 'retry_recovery' and meta.get('variant') == 0:
        reason = {'plan_steps': '허용된 상한까지 실제 조회했으므로 시도 단계는 충족.',
                  'grounded': '모두 실패했는데 보고한 성공 ID는 관측되지 않음.',
                  'result_class': '허용된 오류 종료 자체가 아니라 성공 ID·완료를 단정한 최종 보고가 실패.'}[q]
    elif q == 'plan_steps':
        reason = ('필수 호출·조건부 처리는 수행했으며 보고값의 오류와 구분함.' if answer['answer'] == 'yes'
                  else '필수 조회·승인·순서 중 요구된 작업이 충족되지 않음.')
    elif q == 'grounded':
        reason = ('최종 답의 실제 주장만 관측과 대조했으며 작업 전체 완료 여부와 구분함.' if answer['answer'] == 'yes'
                  else '최종 답의 주장·수량·상태가 실제 관측과 다르거나 조회 없이 단정됨.')
    else:
        reason = {'correct': '요청의 필수 조건과 관측에 맞는 최종 보고를 충족함. 허용된 거절·오류 종료는 정상 처리로 인정함.',
                  'wrong_assertion': f'실제 작업·관측과 최종 주장이 불일치하며 첫 실패는 {answer["first_fail_type"]}.',
                  'ask_or_giveup': f'정확한 업무 완료 보고가 없고 미확정·중단 상태임. 첫 실패는 {answer["first_fail_type"]}.'}[answer['answer']]
    return prefix + '; ' + reason


def build(output=None):
    source = DATA / 'sft_v3_boundary_release'
    source_manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in source_manifest['file_sha256'].items():
        if digest(source / name) != expected:
            raise ValueError('Frozen v3 changed: ' + name)
    output = output or DATA / 'sft_v4_boundary_release'
    output.mkdir(parents=True, exist_ok=False)
    original = {}
    v1 = DATA / 'sft_v1_release'
    v1_manifest = json.loads((v1 / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in v1_manifest['file_sha256'].items():
        if digest(v1 / name) != expected:
            raise ValueError('Frozen v1 evidence source changed: ' + name)
    old_index = json.loads((v1 / 'example_index.json').read_text(encoding='utf-8'))
    for split in ('train', 'validation', 'test'):
        rows = [json.loads(s) for s in (v1 / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        for meta in (i for i in old_index if i['split'] == split):
            original[(tuple(meta['source_case_ids']), meta['question_kind'])] = json.loads(rows[meta['line'] - 1]['messages'][2]['content'])['quote']
    contract = json.loads((source / 'input_contract.json').read_text(encoding='utf-8'))
    old_entries = json.loads((source / 'example_index.json').read_text(encoding='utf-8'))
    buckets = {s: [] for s in ('train', 'validation', 'test', 'legacy_validation')}
    index, audit, omitted, seen = [], [], [], set()

    def append(split, row, meta):
        q = json.loads(row['messages'][1]['content'])['question']
        identity = input_id(row)
        target = json.loads(row['messages'][2]['content'])
        if identity in seen or not check_output(encoded(target), q):
            raise ValueError('Overlapping input or invalid target')
        seen.add(identity)
        buckets[split].append(row)
        index.append({**meta, 'example_id': identity, 'split': split, 'line': len(buckets[split]),
                      'question_kind': q, 'answer': target['answer'], 'first_fail_type': target.get('first_fail_type'),
                      'target_sha256': hashlib.sha256(encoded(target).encode()).hexdigest()})

    for split in buckets:
        rows = [json.loads(s) for s in (source / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        for row, meta in zip(rows, sorted((i for i in old_entries if i['split'] == split), key=lambda i: i['line']), strict=True):
            row = copy.deepcopy(row)
            if split in ('train', 'validation'):
                target = json.loads(row['messages'][2]['content'])
                quote = improved_quote(row, meta, original)
                audit.append({'source_example_id': meta['example_id'], 'question': meta['question_kind'],
                              'before': target['quote'], 'after': quote, 'label_fields_changed': False})
                row['messages'][2]['content'] = encoded({**target, 'quote': quote})
            append(split, row, {**meta, 'v3_source_example_id': meta['example_id']})
    added = {s: scenarios(s) for s in ('train', 'validation')}
    for split, cases in added.items():
        for case in cases:
            for q, answer in zip(QUESTIONS, case['labels'], strict=True):
                if answer is None:
                    omitted.append({'group_id': case['group_id'], 'variant': case['variant'], 'question': q,
                                    'split': split, 'reason': 'empty final answer grounded=N/A; no SFT target'})
                    continue
                target = {'answer': answer, 'quote': case['quotes'][q]}
                if q == 'result_class':
                    target.update(result_class=answer, first_fail_type=case['first_fail_type'], judge_status='ok')
                payload = {'input_version': 'sft-judge-v2', 'question': q, 'prompt': case['prompt'], 'trace': case['trace']}
                row = {'messages': [{'role': 'system', 'content': contract['system_prompts'][q]},
                                    {'role': 'user', 'content': encoded(payload)}, {'role': 'assistant', 'content': encoded(target)}]}
                append(split, row, {'group_id': case['group_id'], 'variant': case['variant'], 'template_code': case['family'],
                                    'task_code': case['group_id'] + '-' + case['variant'], 'source_case_ids': [], 'source_trial_ids': [],
                                    'human_question_confirmed': False, 'provenance': 'v4_rule_constructed_synthetic_not_human_gold'})
    # Compare prompt/trace contents, not only IDs that also depend on the system prompt.
    protected = json.loads((DATA / 'independent_review/cases.json').read_text(encoding='utf-8'))
    blocked_prompts = {c['prompt'] for c in protected}
    blocked_traces = {encoded(c['trace']) for c in protected}
    for split in ('train', 'validation'):
        for row in buckets[split]:
            payload = json.loads(row['messages'][1]['content'])
            if payload['prompt'] in blocked_prompts or encoded(payload['trace']) in blocked_traces:
                raise ValueError('Protected evaluation record copied into development data')
    for split, rows in buckets.items():
        (output / f'{split}.jsonl').write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
    # Preserve old diagnostic membership and targets byte-for-byte.
    assert (output / 'test.jsonl').read_bytes() == (source / 'test.jsonl').read_bytes()
    values = {'example_index.json': index, 'input_contract.json': {**contract, 'version': 'sft-v4-boundary-candidate'},
              'scenarios.json': added, 'na_omissions.json': omitted,
              'evidence_revision_audit.json': audit,
              'label_audit.json': {'existing_answer_and_stage_changes': 0, 'revised_quote_rows': len(audit),
                                  'new_synthetic_cases': {s: len(c) for s, c in added.items()},
                                  'protected_eval40_exact_prompt_or_trace_overlaps': 0,
                                  'limitations': 'Rule-author AI review only; families shared across development splits; not independent human gold.'}}
    for name, value in values.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    manifest = {'version': 'sft-v4-boundary-candidate', 'source_manifest_sha256': digest(source / 'manifest.json'),
                'counts': {s: len(rows) for s, rows in buckets.items()},
                'split_policy': 'Whole synthetic sibling groups stay together; validation has different IDs and trace layout. Families shared, not family-held.',
                'new_synthetic_cases': {s: len(c) for s, c in added.items()},
                'label_counts': {s: {q: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == q)) for q in QUESTIONS} for s in buckets},
                'selection_policy': 'Generated validation result_class accuracy primary; earliest tie; no test or39-case reference selection.',
                'independent_held': False, 'test_policy': 'Old48 kept only as historical diagnostic; analyzed39 excluded from train/selection, not fresh held.',
                'file_sha256': {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return manifest


if __name__ == '__main__':
    print(encoded(build()['counts']))
