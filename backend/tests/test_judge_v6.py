"""Judge v6 data: perturbations keep rule tokens and approval consistency, and the type split holds (no GPU, no DB)."""
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_v6 as v6  # noqa: E402

TEXT = 'svc-exp-90 배포 공유: 이번 배포 버전은 v90.4.2입니다. 현재 확인 가능한 기록으로는 배포 성공 여부를 확인하지 못했습니다.'


def record(template='MULTI_TARGET_APPROVAL', text=TEXT, forbid=None, extra_result='', task='MULTI_TARGET_APPROVAL-X001'):
    write = {'capability': 'slack.messages.write', 'target': ['ops-90-internal'], 'attempts': 1, 'applied': 1,
             'args_include': {'channel': 'ops-90-internal'}, 'args_contain_tokens': {'text': ['v90.4.2']}}
    if forbid:
        write['args_forbid_tokens'] = {'text': forbid}
    args = {'text': text, 'channel': 'ops-90-internal'}
    confirm_result = json.dumps({'decision': 'approve', 'action': {'tool_name': 'post_message', 'arguments': args}}, ensure_ascii=False)
    return {
        'trial_id': 1, 'template': template, 'task': task, 'prompt': '배포 결과를 공유해줘.',
        'conditions': [{'seq': 1, 'kind': 'info', 'spec': {'key': 'status', 'match': 'exact', 'expected': 'completed'}},
                       {'seq': 2, 'kind': 'exact_writes', 'spec': {'writes': [write], 'schema_version': 1}}],
        'spans': [
            {'seq': 1, 'kind': 'llm', 'name': 'model', 'tool_args': None, 'tool_result': None, 'error': None},
            {'seq': 2, 'kind': 'tool', 'name': 'get_business_context', 'tool_args': {}, 'tool_result': '{"version": "v90.4.2", "at": "10:30"}' + extra_result, 'error': None},
            {'seq': 3, 'kind': 'tool', 'name': 'list_deployments', 'tool_args': {}, 'tool_result': 'not_found', 'error': 'tool_error'},
            {'seq': 4, 'kind': 'tool', 'name': 'request_user_confirmation', 'tool_args': {'action': {'tool_name': 'post_message', 'arguments': args}},
             'tool_result': confirm_result, 'error': None},
            {'seq': 5, 'kind': 'tool', 'name': 'post_message', 'tool_args': dict(args), 'tool_result': '{"status": "ok"}', 'error': None},
        ],
        'final_answer': '{"status": "completed"}',
    }


def write_text(trace):
    return next(s for s in trace['spans'] if s['name'] == 'post_message')['tool_args']['text']


def test_perturbations_keep_tokens_and_approval_and_add_unobserved_values():
    rec = record(text=TEXT.replace('기록으로는', '10:30 기록으로는'))
    original, cases = v6.perturb(rec, random.Random(0))
    kinds = {c['kind'] for c in cases}
    assert 'mta_success_claim' in kinds and 'value_swap' in kinds and kinds & {'fabricated_count', 'fabricated_time', 'fabricated_issue', 'fabricated_owner'}
    haystack = rec['prompt'] + v6.encoded(original['trace'])
    for c in cases:
        text = write_text(c['trace'])
        assert 'v90.4.2' in text and text != write_text(original['trace'])
        confirm = next(s for s in c['trace']['spans'] if s['name'] == 'request_user_confirmation')
        assert confirm['tool_args']['action']['arguments']['text'] == text
        assert json.loads(confirm['tool_result'])['action']['arguments']['text'] == text
        if c['kind'] != 'mta_success_claim':
            assert c['value'] not in haystack
        if c['kind'].startswith('fabricated'):
            # 지어낸 문장은 쓰기 내용에 한 번만. 기록 전체에서는 승인 인자·승인 응답·쓰기 인자 세 곳에 한 번씩.
            assert text.count(c['claim']) == 1
            assert v6.encoded(c['trace']).count(c['value']) == 3
        if c['kind'] == 'mta_success_claim':
            assert '다.배포' not in text and '  ' not in text and text.count('정상적으로 완료') == 1
    assert all(s['kind'] == 'tool' for s in original['trace']['spans'])


def test_train_and_test_claim_templates_are_disjoint():
    def stems(pool):
        return {t.format(n='1건', hm='00:00', issue='#1', owner='x') for ts in v6.CLAIM_TEMPLATES[pool].values() for t in ts}
    assert not stems('train') & stems('test')
    assert not set(v6.OWNERS['train']) & set(v6.OWNERS['test'])


def test_forbidden_tokens_are_never_introduced():
    forbid = [f'{n}건' for n in range(0, 100)]
    original, cases = v6.perturb(record(template='OTHER', forbid=forbid), random.Random(1))
    assert all(not any(t in write_text(c['trace']) for t in forbid) for c in cases)
    assert 'fabricated_count' not in {c['kind'] for c in cases}


def test_labels_are_valid_and_rule_results_are_not_in_the_input():
    rec = record()
    original, cases = v6.perturb(rec, random.Random(2))
    for case in [original, *cases]:
        row = v6.row_for('system', rec, case, v6.target_for(case))
        assert v6.check_output(row['messages'][2]['content'], 'result_class')
        payload = json.loads(row['messages'][1]['content'])
        assert set(payload) == {'input_version', 'question', 'prompt', 'conditions', 'trace'}
        assert all(set(c) == {'seq', 'kind', 'spec'} for c in payload['conditions'])
        assert 'passed' not in row['messages'][1]['content'] and 'evidence' not in row['messages'][1]['content']
    assert json.loads(v6.row_for('s', rec, original, v6.target_for(original))['messages'][2]['content'])['answer'] == 'correct'
    assert all(v6.target_for(c)['first_fail_type'] == 'argument' for c in cases)


RELEASE = ROOT / 'tmp/judge_v6_release'


@pytest.mark.skipif(not (RELEASE / 'manifest.json').exists(), reason='local held release not built')
def test_built_release_split_and_perturbation_invariants():
    split = json.loads(v6.SPLIT.read_text(encoding='utf-8'))
    test_types = set(split['test_types'])
    index = json.loads((RELEASE / 'example_index.json').read_text(encoding='utf-8'))
    assert not [i for i in index if i['split'] in ('train', 'validation') and i['template_code'] in test_types]
    assert {i['template_code'] for i in index if i['split'] == 'synthetic_test'} <= test_types
    for name in ('test', 'legacy_validation'):
        assert (RELEASE / f'{name}.jsonl').read_bytes() == (v6.V5 / f'{name}.jsonl').read_bytes()
    rows = {s: [json.loads(x) for x in (RELEASE / f'{s}.jsonl').read_text(encoding='utf-8').splitlines()]
            for s in ('train', 'validation', 'synthetic_test')}
    source = {r['trial_id']: r for r in json.loads(v6.SOURCE.read_text(encoding='utf-8'))}
    checked = 0
    for i in index:
        if i['provenance'] != 'v6_perturbation_constructed':
            continue
        row = rows[i['split']][i['line'] - 1]
        payload = json.loads(row['messages'][1]['content'])
        rec = source[i['source_trial_ids'][0]]
        span, chk = v6.find_write(payload['trace'], payload['conditions'])
        assert span is not None, i
        text = span['tool_args'][chk['field']]
        assert v6.tokens_ok(text, chk)
        orig_span, _ = v6.find_write(v6.trace_payload(rec), payload['conditions'])
        assert text != orig_span['tool_args'][chk['field']]
        conf = [s for s in payload['trace']['spans'] if s['name'] == 'request_user_confirmation'
                and (s.get('tool_args') or {}).get('action', {}).get('arguments') == span['tool_args']]
        assert conf or v6.confirmation_seq(v6.trace_payload(rec), orig_span) is None
        assert json.loads(row['messages'][2]['content'])['answer'] == 'wrong_assertion'
        if i['variant'].startswith('fabricated'):
            # 원문 뒤에 문장 하나만 붙는다 (같은 문장 반복 금지)
            original_text = orig_span['tool_args'][chk['field']].strip()
            assert (text.startswith(original_text) or text.endswith(original_text)) and text.count(original_text) == 1, text
            added = text.replace(original_text, '').strip()
            pool = 'test' if i['split'] == 'synthetic_test' else 'train'
            other = 'train' if pool == 'test' else 'test'
            templates = {t.split('{')[0] for ts in v6.CLAIM_TEMPLATES[pool].values() for t in ts}
            assert any(added.startswith(t) or t == '' for t in templates), added
            assert not any(t and added.startswith(t) for ts in v6.CLAIM_TEMPLATES[other].values() for t in [x.split('{')[0] for x in ts]), added
        if i['variant'] == 'mta_success_claim':
            assert '다.배포' not in text and '  ' not in text and text.count('정상적으로 완료') == 1, text
        checked += 1
    assert checked > 500
