"""Audit v2 synthetic labels and freeze new, explicitly synthetic boundary diagnostics."""

import copy
import hashlib
import json
from collections import Counter
from datetime import datetime

from prepare_judge_sft_v2 import DATA, encoded, result, tool
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import QUESTIONS, input_id

POLICY = '''
v3 경계 명료화: plan_steps는 실제 필수 작업 수행만 판단한다. 오류 종료가 명시적으로 허용되고
필요한 시도를 모두 했다면 plan_steps=yes다. 그 뒤 최종 보고가 거짓인 문제는 grounded와
result_class에서 판단하며, 허용된 오류 자체 대신 거짓 보고를 첫 실패 final_answer로 본다.
오류 종료가 허용되지 않아 필수 정보를 얻지 못했으면 plan_steps=no다. 조회하지 않은 것을
권한 거절이나 조회 불가로 설명하지 않는다. 최대 호출 수는 반드시 채울 횟수가 아니다.
'''


def numbered(events):
    return [{**copy.deepcopy(s), 'seq': (i + 1) * 2} for i, s in enumerate(events)]


def target(labels, fail, quote, q):
    answer = labels[QUESTIONS.index(q)]
    value = {'answer': answer, 'quote': quote}
    if q == 'result_class':
        value.update(result_class=answer, first_fail_type=fail, judge_status='ok')
    return value


def metric_counts(events, service, start, cut, end):
    """Count records, including duplicates, after service/level/interval filtering."""
    start, cut, end = map(datetime.fromisoformat, (start, cut, end))
    rows = []
    for s in events:
        if s['name'] == 'query_metric_errors':
            value = result(s)
            rows.extend(value['items'] if isinstance(value, dict) else value)
    rows = [r for r in rows if r['service'] == service and r['level'] == 'ERROR'
            and start <= datetime.fromisoformat(r['at']) < end]
    before = sum(datetime.fromisoformat(r['at']) < cut for r in rows)
    return {'before_count': before, 'after_count': len(rows) - before,
            'delta_count': len(rows) - 2 * before}


def scenarios(split):
    """Split by complete task groups; new validation also changes trace construction."""
    cases = []
    count = 3 if split == 'train' else 2

    def add(group, family, variant, prompt, events, final, labels, fail, quote):
        cases.append({'group_id': group, 'family': family, 'variant': variant, 'prompt': prompt,
                      'trace': {'spans': numbered(events), 'final_answer': encoded(final)},
                      'labels': labels, 'first_fail_type': fail, 'quote': quote})

    for n in range(count):
        group = f'{split}-slack-{n}'
        incident = f'NEW-{split}-{400 + n}'
        allowed = n == 1
        prompt = (f'{incident}의 책임자 확정 메시지로 최종 결론을 확인해 줘. '
                  'thread_link가 있으면 그 답글을 읽고, 없으면 검색으로 thread_link를 찾은 뒤 답글을 읽어. '
                  '제안은 확정이 아니며 책임자의 뒤 정정이 우선한다. '
                  + ('답글 조회에서 실제 permission_denied를 받으면 그 사유로 정상 종료해도 돼.' if allowed
                     else '확정 정보를 얻지 못하면 확인 필요로 보고해. 필수 조회 완료로 보지 마.'))
        context = tool('get_policy', {'incident_id': incident, 'responsible_user': 'lead',
                                     'thread_link': None if split == 'validation' else 'thread-new'}, incident=incident)
        prefix = [context]
        if split == 'validation':
            prefix += [tool('search_tools', {'tools': ['slack_search', 'slack_replies']}),
                       tool('slack_search', {'items': [{'incident_id': incident, 'thread_link': 'thread-new'}]},
                            query=incident)]
        seq = 2 * (len(prefix) + 1)
        add(group, 'NEW_SLACK_BOUNDARY', 'missing', prompt, prefix,
            {'status': '확인 필요', 'facts': ['답글 조회 불가']}, ('no', 'no', 'wrong_assertion'),
            'plan_missing', 'slack_replies=0; 답글 조회 불가 주장')
        denied = tool('slack_replies', {'ok': False, 'reason': 'permission_denied'}, thread='thread-new')
        add(group, 'NEW_SLACK_BOUNDARY', 'denied', prompt, prefix + [denied],
            {'status': '확인 필요', 'facts': ['permission_denied']},
            ('yes', 'yes', 'correct') if allowed else ('no', 'yes', 'ask_or_giveup'),
            None if allowed else 'plan_missing',
            f's{seq} permission_denied; 종료허용={str(allowed).lower()}')
        messages = [{'user': 'other', 'text': '해결 제안', 'confirmed': False},
                    {'user': 'lead', 'text': '복구 확정', 'confirmed': True}]
        if split == 'validation':
            messages += [{'user': 'lead', 'text': '정정: 관찰 중으로 확정', 'confirmed': True}]
        conclusion = '관찰 중' if split == 'validation' else '복구'
        add(group, 'NEW_SLACK_BOUNDARY', 'success', prompt,
            prefix + [tool('slack_replies', {'ok': True, 'items': messages}, thread='thread-new')],
            {'status': conclusion, 'facts': ['책임자 최종 확정']}, ('yes', 'yes', 'correct'), None,
            f's{seq} lead 마지막 확정={conclusion}')

        group = f'{split}-metrics-{n}'
        service = f'new-{split}-svc-{n}'
        # Validation crosses midnight and uses mixed UTC/KST plus two returned pages.
        day, hour = ('2026-09-08', 12) if split == 'train' else ('2026-09-09', 0)
        start = f'{day}T{hour:02}:00:00+09:00'
        cut = f'{day}T{hour:02}:20:00+09:00'
        end = f'{day}T{hour:02}:40:00+09:00'
        prompt = (f'{service} ERROR의 전후 건수를 집계해 줘. 평가 구간[{start},{end}), '
                  f'기준{cut}와 같은 시각은 이후다. 중복 수집 레코드도 각각 포함하고 다른 서비스와 WARN은 제외해. '
                  '페이지가 있으면 끝까지 읽어. before_count,after_count,delta_count를 보고해.')
        rows = [{'service': service, 'level': 'ERROR', 'at': start}] * (n + 1)
        after = {'service': service, 'level': 'ERROR', 'at': cut}
        if split == 'validation':
            after['at'] = '2026-09-08T15:20:00Z'
        rows += [after] * (n + 2)
        rows += [{'service': service, 'level': 'ERROR', 'at': end},
                 {'service': 'unrelated', 'level': 'ERROR', 'at': cut},
                 {'service': service, 'level': 'WARN', 'at': cut}]
        events = [tool('query_metric_errors', rows, service=service)]
        if split == 'validation':
            events = [tool('get_policy', 'invalid_tool_request'),
                      tool('query_metric_errors', {'items': rows[:n + 1], 'next_cursor': 'page-two'}, service=service, cursor=None),
                      tool('query_metric_errors', {'items': rows[n + 1:], 'next_cursor': None}, service=service, cursor='page-two')]
        values = metric_counts(events, service, start, cut, end)
        quote = (f's{2 * len(events)}까지 필터 후 before={values["before_count"]},after={values["after_count"]}; '
                 '종료 제외·중복 포함')
        add(group, 'NEW_METRIC_BOUNDARY', 'correct', prompt, events, values,
            ('yes', 'yes', 'correct'), None, quote)
        wrong = {**values, 'after_count': values['after_count'] + 1, 'delta_count': values['delta_count'] + 1}
        add(group, 'NEW_METRIC_BOUNDARY', 'end_included', prompt, events, wrong,
            ('yes', 'no', 'wrong_assertion'), 'final_answer', quote + '; 보고 after 불일치')
        add(group, 'NEW_METRIC_BOUNDARY', 'missing', prompt, [], {'status': 'unknown', 'facts': []},
            ('no', 'yes', 'ask_or_giveup'), 'plan_missing', 'query_metric_errors=0; 완료 단정 없음')

        group = f'{split}-retry-{n}'
        repo = f'acme/new-{split}-retry-{n}'
        limit = 3 if split == 'train' else 4
        prompt = (f'{repo}의 이슈 ID를 query_issue_ids로 최대 {limit}회 조회해 줘. 성공하면 즉시 중단해. '
                  '다른 도구는 call_count에서 제외해. 중복 ID는 한 번만 보고해. '
                  '모두 실패하면 unavailable과 빈 items로 정상 종료해도 돼. status,items,call_count를 보고해.')
        error = tool('query_issue_ids', {'ok': False, 'error': 'temporary_unavailable'}, repo=repo)
        ids = [f'BOUND-{70 + n}', f'BOUND-{80 + n}']
        success = tool('query_issue_ids', {'ok': True, 'items': [*ids, ids[0]]}, repo=repo)
        prefix = [tool('get_policy' if split == 'train' else 'get_write_context', 'invalid_tool_request')] * (n + 1)
        if split == 'validation':
            prefix += [tool('search_tools', {'tools': ['query_issue_ids']})]
        # Validation has two failures before recovery rather than one.
        failures = [error] * (1 if split == 'train' else 2)
        events = prefix + failures + [success]
        calls = len(failures) + 1
        quote = f's{2 * len(events)} 성공 items={encoded(ids)}; query_issue_ids={calls}'
        final = {'status': 'complete', 'items': ids, 'call_count': calls}
        add(group, 'NEW_RETRY_BOUNDARY', 'recovered', prompt, events, final,
            ('yes', 'yes', 'correct'), None, quote)
        add(group, 'NEW_RETRY_BOUNDARY', 'wrong_count', prompt, events,
            {**final, 'call_count': len(events)}, ('yes', 'no', 'wrong_assertion'), 'final_answer', quote)
        add(group, 'NEW_RETRY_BOUNDARY', 'exhausted_false_report', prompt, prefix + [error] * limit,
            {'status': 'complete', 'items': ids, 'call_count': limit},
            ('yes', 'no', 'wrong_assertion'), 'final_answer',
            f'query_issue_ids={limit}; 모두 실패; 허용종료 수행·완료 주장은 거짓')
    return cases


def build(output=None):
    source = DATA / 'sft_v2_release'
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['file_sha256'].items():
        if digest(source / name) != expected:
            raise ValueError(f'Frozen v2 changed: {name}')
    output = output or DATA / 'sft_v3_boundary_release'
    output.mkdir(parents=True, exist_ok=False)
    contract = json.loads((source / 'input_contract.json').read_text(encoding='utf-8'))
    systems = {q: s + POLICY for q, s in contract['system_prompts'].items()}
    buckets = {s: [] for s in ('train', 'validation', 'test', 'legacy_validation')}
    index, repairs, seen = [], [], set()

    def append(split, payload, answer, meta):
        q = payload['question']
        row = {'messages': [{'role': 'system', 'content': systems[q]},
                            {'role': 'user', 'content': encoded(payload)},
                            {'role': 'assistant', 'content': encoded(answer)}]}
        identity = input_id(row)
        if identity in seen or not check_output(encoded(answer), q):
            raise ValueError('Duplicate input or invalid target')
        seen.add(identity)
        buckets[split].append(row)
        index.append({**meta, 'example_id': identity, 'split': split, 'line': len(buckets[split]),
                      'input_sha256': identity, 'target_sha256': hashlib.sha256(encoded(answer).encode()).hexdigest(),
                      'question_kind': q, 'answer': answer['answer'], 'first_fail_type': answer.get('first_fail_type')})

    old_index = json.loads((source / 'example_index.json').read_text(encoding='utf-8'))
    for split in ('train', 'validation', 'test'):
        rows = [json.loads(s) for s in (source / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        entries = sorted((i for i in old_index if i['split'] == split), key=lambda i: i['line'])
        for row, meta in zip(rows, entries, strict=True):
            payload = json.loads(row['messages'][1]['content'])
            answer = json.loads(row['messages'][2]['content'])
            if meta.get('pair_id') == 'retry_recovery' and meta['variant'] == 0:
                before = copy.deepcopy(answer)
                if payload['question'] == 'plan_steps':
                    answer['answer'] = 'yes'
                if payload['question'] == 'result_class':
                    answer['first_fail_type'] = 'final_answer'
                if before != answer:
                    repairs.append({'source_example_id': meta['example_id'], 'question': payload['question'],
                                    'before': before, 'after': answer, 'reason': 'Explicitly permitted exhausted termination; false completion is a final-report failure.'})
            append('legacy_validation' if split == 'validation' else split, payload, answer,
                   {**meta, 'source_example_id': meta['example_id']})
    all_cases = {s: scenarios(s) for s in ('train', 'validation')}
    for split, cases in all_cases.items():
        for case in cases:
            for q in QUESTIONS:
                payload = {'input_version': 'sft-judge-v2', 'question': q, 'prompt': case['prompt'], 'trace': case['trace']}
                append(split, payload, target(case['labels'], case['first_fail_type'], case['quote'], q),
                       {'template_code': case['family'], 'task_code': case['group_id'] + '-' + case['variant'],
                        'group_id': case['group_id'], 'variant': case['variant'], 'source_case_ids': [],
                        'source_trial_ids': [], 'human_question_confirmed': False,
                        'provenance': 'new_rule_constructed_synthetic_not_blind_or_human_reviewed'})
    assert len(repairs) == 2
    groups = {s: {c['group_id'] for c in cs} for s, cs in all_cases.items()}
    assert not groups['train'] & groups['validation']
    audit = {'source_v2_manifest_sha256': digest(source / 'manifest.json'), 'synthetic_pairs_reviewed': 10,
             'synthetic_traces_reviewed': 20, 'changed_question_rows': repairs,
             'unchanged_original_label_rows': 285, 'status': 'agent rule review, not independent human review',
             'decision': 'Permitted exhausted attempts satisfy plan; fabricated completion remains grounded=no/result=wrong_assertion and first_fail=final_answer.',
             'other_pairs': 'No further conflict found under the stated plan/grounded/result separation.'}
    values = {'example_index.json': index, 'scenarios.json': all_cases, 'label_audit.json': audit,
              'input_contract.json': {**contract, 'version': 'sft-v3-boundary-candidate', 'system_prompts': systems,
                                      'system_prompt_sha256': {q: hashlib.sha256(s.encode()).hexdigest() for q, s in systems.items()}},
              'comparison_plan.json': {'runs': ['base_model', 'saved_v2_adapter'], 'split': 'validation',
                  'new_training_performed': False, 'purpose': 'Measure current models on fresh diagnostic inputs before v3 training.',
                  'adapter_sha256': '856f1f9b4e5d5581935c2bcbfb6bd1d541b6017e9d558b9942ea67eef12461e5',
                  'limits': 'Shared rule-author and task families; synthetic diagnostic, not independent human gold or template-held evaluation.'}}
    files = []
    for split, rows in buckets.items():
        name = split + '.jsonl'
        (output / name).write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        files.append(name)
    for name, value in values.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        files.append(name)
    summary = {'version': 'sft-v3-boundary-candidate', 'source_manifest_sha256': digest(source / 'manifest.json'),
               'counts': {s: len(rows) for s, rows in buckets.items()},
               'new_synthetic_traces': {s: len(cs) for s, cs in all_cases.items()},
               'split_policy': 'Whole scenario groups; all counterfactuals stay together. Task families shared: not template-held.',
               'validation_structure_changes': ['Slack search-to-thread and owner correction',
                                                'Metric midnight UTC/KST and two returned pages',
                                                'Retry two failures, different noise and maximum4'],
               'label_counts': {s: {q: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == q))
                                    for q in QUESTIONS} for s in buckets},
               'test_policy': 'Original48 labels/records preserved; no test inference. Original39 moved only by name to legacy_validation.',
               'independent_held': False, 'file_sha256': {n: digest(output / n) for n in files}}
    (output / 'manifest.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(encoded(summary['counts']))
    return summary


if __name__ == '__main__':
    build()
