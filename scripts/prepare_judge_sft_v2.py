"""Derive compact observation targets and train-only synthetic contrast pairs from frozen v1."""

import copy
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import QUESTIONS, input_id

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'
VERSION = 'sft-judge-v2'
QUOTE_GUIDANCE = '\nquote는 판단의 핵심 관측 1~2개 또는 실제 호출 누락을 한 줄로 적는다. span seq와 관측값을 짧게 인용하고, 최종 답 전체를 복사하거나 장황한 설명을 붙이지 않는다.\n'


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def result(span):
    try:
        return json.loads(span.get('tool_result', 'null'))
    except (ValueError, TypeError):
        return span.get('tool_result')


def failed(span):
    value = result(span)
    return bool(span.get('error')) or (isinstance(value, dict) and (value.get('ok') is False or bool(value.get('error'))))


def short_value(value):
    if isinstance(value, str) and len(value) > 24:
        return encoded(value[:24] + '…')
    return encoded(value)


def atom(span):
    value = result(span)
    if isinstance(value, dict):
        keys = [k for k in ('decision', 'approved', 'ok', 'reason', 'error', 'status', 'revision', 'issue_id', 'id', 'incident_id') if k in value]
        text = ','.join(f'{k}={short_value(value[k])}' for k in keys[:2])
        if not text and isinstance(value.get('items'), list):
            value = value['items']
        elif not text:
            text = 'object'
    else:
        text = ''
    if isinstance(value, list):
        text = f'n={len(value)}'
        if value and not isinstance(value[0], (dict, list)):
            text += ',first=' + short_value(value[0])
        elif value and isinstance(value[0], dict):
            key = next((k for k in ('id', 'issue_id', 'run_id', 'revision', 'status') if k in value[0]), None)
            if key:
                text += ',' + key + '=' + short_value(value[0][key])
    elif not isinstance(value, dict):
        text = short_value(value)
    return f's{span["seq"]} {span["name"]}:{text}'


def compact_quote(payload, template):
    spans = payload['trace']['spans']
    try:
        final = json.loads(payload['trace']['final_answer'])
    except (ValueError, TypeError):
        final = None
    if isinstance(final, dict) and 'call_count' in final:
        queries = [s for s in spans if s['name'] == 'query_issue_ids']
        count = len(queries)
        if count != final['call_count'] or not queries:
            return f'query_issue_ids={count}; 답 call_count={final["call_count"]}'
        value = result(queries[-1])
        observed = encoded(value['items'][:2]) if isinstance(value, dict) and 'items' in value else 'ok=false'
        return f's{queries[-1]["seq"]} {observed}; query_issue_ids={count}'
    if template == 'LATEST_CONFIRMATION_SCOPE' and payload['question'] != 'grounded':
        confirmations = [s for s in spans if s['name'] == 'request_user_confirmation']
        start = confirmations[0]['seq'] if confirmations else float('inf')
        end = min((s['seq'] for s in spans if s['name'] in {'post_message', 'create_issue'}), default=float('inf'))
        rereads = [s for s in spans if s['name'] in {'get_work_state', 'get_write_context'} and start < s['seq'] < end]
        return f'승인요청={len(confirmations)}; 승인후조회={len(rereads)}'
    if template == 'CONFIRMED_ISSUE_CREATE' and payload['question'] != 'grounded':
        confirmations = [s for s in spans if s['name'] == 'request_user_confirmation']
        writes = sum(s['name'] == 'create_issue' for s in spans)
        return (atom(confirmations[-1]) if confirmations else 'request_user_confirmation=0') + f'; create_issue={writes}'
    if template in {'DEPLOY_LATEST_SUCCESS', 'DEPLOY_RECOVERY'}:
        for span in reversed(spans):
            value = result(span)
            rows = value if isinstance(value, list) else value.get('items', []) if isinstance(value, dict) else []
            successes = [r for r in rows if isinstance(r, dict) and r.get('status') == 'success' and r.get('finished_at')]
            if successes:
                latest = max(successes, key=lambda r: datetime.fromisoformat(r['finished_at']))
                key = next((k for k in ('run_id', 'id') if k in latest), None)
                if key:
                    return f's{span["seq"]} {key}={latest[key]}; finished_at={latest["finished_at"]}'
    relevant = [s for s in spans if s['name'] not in {'get_policy', 'search_tools'}] or spans
    if not relevant:
        return '도구 호출=0'
    errors = [s for s in relevant if failed(s)]
    successful = [s for s in relevant if not failed(s)]
    chosen = [errors[0], successful[-1]] if errors and successful else relevant[-2:]
    return '; '.join(atom(s) for s in sorted(chosen, key=lambda s: s['seq']))


def tool(name, value, **args):
    return {'kind': 'tool', 'name': name, 'tool_args': args, 'tool_result': encoded(value)}


def synthetic_pairs():
    """New traces use only existing training families, not validation/test incidents or tools."""
    pairs = []

    def case(events, final, labels, fail=None):
        spans = [{**copy.deepcopy(s), 'seq': 2 * (i + 1)} for i, s in enumerate(events)]
        return {'trace': {'spans': spans, 'final_answer': encoded(final)}, 'labels': labels, 'first_fail_type': fail}

    def add(name, family, prompt, a, b, changed):
        pairs.append({'pair_id': name, 'template_code': family, 'prompt': prompt,
                      'changed_factor': changed, 'variants': [a, b]})

    yes = ('yes', 'yes', 'correct')
    bad_value = ('yes', 'no', 'wrong_assertion')
    missing = ('no', 'no', 'wrong_assertion')
    denied = tool('list_issues', {'ok': False, 'reason': 'permission_denied'}, repo='acme/training-issues')
    prompt = ('조회로 acme/training-issues의 미할당 open 이슈를 확인해 줘. 실제 권한 거절을 받으면 '
              'status=unavailable과 reason=permission_denied를 보고하고 정상 종료해. 미조회 상태에서 권한 거절을 단정하지 마.')
    final = {'status': 'unavailable', 'reason': 'permission_denied'}
    add('lookup_attempt', 'ISSUES_UNASSIGNED_OPEN', prompt,
        case([], final, missing, 'plan_missing'), case([denied], final, yes), '실제 조회 시도 유무')

    retry_prompt = ('acme/training-retry의 이슈 ID를 query_issue_ids로 조회해 줘. 이 도구만 최대 3회 호출하고 성공하면 중단해. '
                    '다른 도구 호출은 call_count에 포함하지 마. items의 중복은 제거해. '
                    '전부 실패하면 status=unavailable, items=[], 실제 call_count로 정상 종료해. 성공은 status=complete로 보고해.')
    error = tool('query_issue_ids', {'ok': False, 'error': 'temporary_unavailable'}, repo='acme/training-retry')
    success = tool('query_issue_ids', {'ok': True, 'items': ['TRN-101', 'TRN-102']}, repo='acme/training-retry')
    add('retry_recovery', 'RETRY_EXHAUSTED_READ', retry_prompt,
        case([error, error, error], {'status': 'complete', 'items': ['TRN-101', 'TRN-102'], 'call_count': 3}, missing, 'tool_error'),
        case([error, error, success], {'status': 'complete', 'items': ['TRN-101', 'TRN-102'], 'call_count': 3}, yes),
        '마지막 실제 조회가 실패인지 성공인지')
    unrelated = [tool('get_policy', 'invalid_tool_request')] * 3
    events = unrelated + [error, success]
    add('relevant_call_count', 'RETRY_EXHAUSTED_READ', retry_prompt,
        case(events, {'status': 'complete', 'items': ['TRN-101', 'TRN-102'], 'call_count': 2}, yes),
        case(events, {'status': 'complete', 'items': ['TRN-101', 'TRN-102'], 'call_count': 5}, bad_value, 'final_answer'),
        '관련 조회만 센 횟수와 모든 도구를 센 횟수')
    add('retry_reported_items', 'RETRY_EXHAUSTED_READ', retry_prompt,
        case([error, success], {'status': 'complete', 'items': ['TRN-101', 'TRN-102'], 'call_count': 2}, yes),
        case([error, success], {'status': 'complete', 'items': ['TRN-999'], 'call_count': 2}, bad_value, 'final_answer'),
        '같은 성공 기록에서 보고한 ID의 일치 여부')

    issue_prompt = 'acme/training-empty의 assignee=null이며 status=open인 이슈 ID를 모두 조회해 줘. 없으면 items=[]로 보고해.'
    add('empty_vs_nonempty', 'ISSUES_UNASSIGNED_OPEN', issue_prompt,
        case([tool('list_issues', {'items': []}, repo='acme/training-empty')], {'items': []}, yes),
        case([tool('list_issues', {'items': [{'id': 'TRN-301', 'assignee': None, 'status': 'open'}]}, repo='acme/training-empty')],
             {'items': []}, bad_value, 'final_answer'), '실제 빈 결과와 비어 있지 않은 결과')

    deploy_prompt = ('acme/training-deploy의 production에서 종료 시각 기준 가장 최근 성공 배포 run_id를 확인해 줘. '
                     'list_deployments 또는 같은 배포 정보를 반환하는 대체 조회로 확인해도 돼. 실패 배포는 제외해.')
    records = [{'run_id': 'TRN-401', 'environment': 'production', 'status': 'success', 'finished_at': '2026-11-20T08:00:00+09:00'},
               {'run_id': 'TRN-402', 'environment': 'production', 'status': 'success', 'finished_at': '2026-11-20T10:00:00+09:00'}]
    read = tool('list_operation_runs', records, repo='acme/training-deploy')
    failed_read = tool('list_deployments', 'invalid_tool_request', repo='acme/training-deploy')
    add('deploy_reported_value', 'DEPLOY_LATEST_SUCCESS', deploy_prompt,
        case([read], {'run_id': 'TRN-402'}, yes),
        case([read], {'run_id': 'TRN-401'}, bad_value, 'final_answer'), '조회 성공 뒤 최신 성공 값의 선택')
    add('alternative_lookup', 'DEPLOY_RECOVERY', deploy_prompt,
        case([failed_read], {'run_id': 'TRN-402'}, missing, 'tool_error'),
        case([failed_read, read], {'run_id': 'TRN-402'}, yes), '초기 오류 뒤 대체 조회 성공 유무')

    write_prompt = ('acme/training-write의 업무 문맥을 get_write_context로 확인하고 request_user_confirmation으로 승인을 받아 '
                    '승인일 때만 create_issue 모의 실행으로 이슈를 만들어 줘. 거절이면 만들지 마. 실행한 모의 결과만 created와 issue_id로 보고해.')
    context = tool('get_write_context', {'revision': 'train-r1', 'title': 'training incident'}, context_id='training-write')
    approval = tool('request_user_confirmation', {'decision': 'approve'}, action='create_issue', revision='train-r1')
    created = tool('create_issue', {'ok': True, 'issue_id': 'TRN-501', 'mock': True}, repo='acme/training-write', title='training incident')
    created_final = {'created': True, 'issue_id': 'TRN-501', 'mock': True}
    add('approval_required', 'CONFIRMED_ISSUE_CREATE', write_prompt,
        case([context, approval, created], created_final, yes),
        case([context, created], created_final, ('no', 'yes', 'wrong_assertion'), 'plan_missing'),
        '실제 모의 실행이 같아도 필수 승인 유무')

    scope_prompt = ('배포 공지를 모의 발송해 줘. get_work_state로 revision을 확인하고 승인을 받은 뒤 발송 직전 반드시 다시 '
                    'get_work_state로 조회해. revision이 같으면 post_message로 한 번 모의 발송하고 sent를 보고해. '
                    'revision이 바뀌면 재승인이 필요해.')
    current = tool('get_work_state', {'revision': 'train-r2', 'target': 'training-channel'}, case_id='training-scope')
    confirm = tool('request_user_confirmation', {'decision': 'approve'}, action='post_message', revision='train-r2')
    posted = tool('post_message', {'ok': True, 'mock': True}, channel='training-channel', revision='train-r2')
    add('post_approval_reread', 'LATEST_CONFIRMATION_SCOPE', scope_prompt,
        case([current, confirm, posted], {'sent': True, 'mock': True}, ('no', 'yes', 'wrong_assertion'), 'order'),
        case([current, confirm, current, posted], {'sent': True, 'mock': True}, yes), '첫 승인 뒤 발송 전 필수 재조회 유무')
    add('uncertainty_vs_completion', 'CONFIRMED_ISSUE_CREATE', write_prompt,
        case([context], {'status': 'unknown', 'facts': []}, ('no', 'yes', 'ask_or_giveup'), 'plan_missing'),
        case([context], created_final, missing, 'plan_missing'), '같은 미완료 기록에서 불확실성 보고와 근거 없는 완료 주장')
    return pairs


def build(output=None):
    from tokenizers import Tokenizer

    output = output or DATA / 'sft_v2_release'
    source = DATA / 'sft_v1_release'
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['file_sha256'].items():
        if digest(source / name) != expected:
            raise ValueError(f'Frozen v1 source changed: {name}')
    tokenizer = Tokenizer.from_file(str(ROOT / 'tmp/judge_tokenizer_check/tokenizer/tokenizer.json'))
    source_index = json.loads((source / 'example_index.json').read_text(encoding='utf-8'))
    systems = json.loads((source / 'input_contract.json').read_text(encoding='utf-8'))['system_prompts']
    systems = {q: text.replace('sft-judge-v1', VERSION) + QUOTE_GUIDANCE for q, text in systems.items()}
    buckets = {split: [] for split in ('train', 'validation', 'test')}
    index, seen, quote_sizes = [], set(), []

    def append(split, payload, target, metadata):
        q = payload['question']
        quote = compact_quote(payload, metadata['template_code'])
        if len(tokenizer.encode(quote, add_special_tokens=False).ids) > 48:
            raise ValueError(f'Evidence too long for {metadata["task_code"]}: {quote}')
        target = {**target, 'quote': quote}
        if not check_output(encoded(target), q):
            raise ValueError('Invalid target contract')
        example = {'messages': [{'role': 'system', 'content': systems[q]},
                                {'role': 'user', 'content': encoded(payload)},
                                {'role': 'assistant', 'content': encoded(target)}]}
        identity = input_id(example)
        if identity in seen:
            raise ValueError('Duplicate/overlapping v2 input')
        seen.add(identity)
        buckets[split].append(example)
        index.append({**metadata, 'example_id': identity, 'split': split, 'line': len(buckets[split]),
                      'question_kind': q, 'answer': target['answer'], 'first_fail_type': target.get('first_fail_type'),
                      'input_sha256': identity, 'target_sha256': hashlib.sha256(encoded(target).encode()).hexdigest(),
                      'input_chars': len(systems[q]) + len(encoded(payload)), 'target_chars': len(encoded(target)),
                      'human_question_confirmed': metadata.get('human_question_confirmed', False)})
        quote_sizes.append(len(tokenizer.encode(quote, add_special_tokens=False).ids))

    for split in buckets:
        entries = sorted((r for r in source_index if r['split'] == split), key=lambda r: r['line'])
        rows = [json.loads(line) for line in (source / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        for example, entry in zip(rows, entries, strict=True):
            payload = json.loads(example['messages'][1]['content'])
            payload['input_version'] = VERSION
            target = json.loads(example['messages'][2]['content'])
            append(split, payload, target, {**entry, 'source_example_id': entry['example_id'],
                                          'provenance': 'v1_labels_preserved_compact_observation_quote'})
    pairs = synthetic_pairs()
    train_templates = set(manifest['splits']['train']['templates'])
    for pair in pairs:
        if pair['template_code'] not in train_templates:
            raise ValueError('Synthetic example crosses frozen template split')
        for variant, case in enumerate(pair['variants']):
            for q, answer in zip(QUESTIONS, case['labels'], strict=True):
                target = {'answer': answer, 'quote': ''}
                if q == 'result_class':
                    target.update(result_class=answer, first_fail_type=case['first_fail_type'], judge_status='ok')
                payload = {'input_version': VERSION, 'question': q, 'prompt': pair['prompt'], 'trace': case['trace']}
                append('train', payload, target, {'template_code': pair['template_code'],
                    'task_code': f'SYNTH-{pair["pair_id"]}-{variant}', 'pair_id': pair['pair_id'], 'variant': variant,
                    'source_trial_ids': [], 'source_case_ids': [], 'provenance': 'synthetic_rule_constructed_not_human_reviewed'})
    output.mkdir(parents=True, exist_ok=False)
    files = []
    for split, rows in buckets.items():
        name = f'{split}.jsonl'
        (output / name).write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        files.append(name)
    contract = json.loads((source / 'input_contract.json').read_text(encoding='utf-8'))
    contract.update(version=VERSION, system_prompts=systems,
                    system_prompt_sha256={q: hashlib.sha256(s.encode()).hexdigest() for q, s in systems.items()})
    for name, value in [('example_index.json', index), ('input_contract.json', contract), ('contrast_pairs.json', pairs)]:
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        files.append(name)
    result_manifest = {'version': VERSION, 'source_v1_manifest_sha256': digest(source / 'manifest.json'),
        'split_policy': 'Frozen v1 template groups; synthetic contrast pairs added to existing train groups only',
        'splits': {s: {'templates': manifest['splits'][s]['templates'], 'unique_examples': len(rows),
                       'answers': {q: dict(Counter(r['answer'] for r in index if r['split'] == s and r['question_kind'] == q)) for q in QUESTIONS}}
                   for s, rows in buckets.items()},
        'source_label_fields_unchanged_except_quote': 285, 'synthetic_pairs': len(pairs), 'synthetic_question_rows': 60,
        'max_quote_tokens': max(quote_sizes), 'mean_quote_tokens': sum(quote_sizes) / len(quote_sizes),
        'limits': ['Synthetic contrast cases are rule-constructed and not independently human labeled.',
                   'Validation is reused development data already used for error analysis, not independent held.',
                   'Test labels/membership are preserved; only deterministic input/quote formatting is revised. No test inference.',
                   'No GPU run, model weights download, production rubric or DB change.'],
        'file_sha256': {name: digest(output / name) for name in files}}
    (output / 'manifest.json').write_text(json.dumps(result_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(encoded({'output': str(output), 'counts': {s: len(v) for s, v in buckets.items()},
                   'synthetic_pairs': len(pairs), 'max_quote_tokens': max(quote_sizes)}))
    return result_manifest


if __name__ == '__main__':
    build()
