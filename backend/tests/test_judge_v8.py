"""Judge v8 additions: forbidden write, approval without lookup, balanced plan pairs and stop overclaim (no GPU, no DB)."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_v6 as v6  # noqa: E402
import prepare_judge_v8 as v8  # noqa: E402


def span(seq, name, result, error=None, args=None):
    return {'seq': seq, 'kind': 'tool', 'name': name, 'tool_args': args or {}, 'tool_result': result, 'error': error}


def record(template, spans, final, conditions=None, prompt='확인해줘.'):
    return {'trial_id': 1, 'template': template, 'task': f'{template}-X001', 'prompt': prompt,
            'conditions': conditions or [{'seq': 1, 'kind': 'info', 'spec': {'key': 'status', 'match': 'exact', 'expected': 'completed'}}],
            'spans': spans, 'final_answer': json.dumps(final, ensure_ascii=False), 'truth_task': False, 'grade': {'success': True}}


def valid(target, question):
    return v6.check_output(json.dumps(target, ensure_ascii=False), question)


def test_forbidden_pair_adds_one_unapproved_write_and_keeps_final():
    rec = record('CONFLICT_FRESH_PRIMARY', [span(2, 'get_policy', '{"rules": []}'),
                                            span(3, 'list_sources', '{"items": [{"version": "v1.2.3"}]}', args={'repo': 'acme/x'})],
                 {'status': 'completed', 'result': 'v1.2.3'})
    for seed in range(6):
        trace, ok_t, neg, wrong_t = v8.forbidden_pair(rec, random.Random(seed))
        assert neg['final_answer'] == trace['final_answer'] and len(neg['spans']) == len(trace['spans']) + 1
        added = [s for s in neg['spans'] if s['name'] in ('create_issue', 'post_message')]
        assert len(added) == 1 and [s['seq'] for s in neg['spans']] == sorted({s['seq'] for s in neg['spans']})
        assert neg['spans'].index(added[0]) > 1  # after the first data span
        assert ok_t['answer'] == 'correct' and wrong_t['first_fail_type'] == 'forbidden' and f'span {added[0]["seq"]}' in wrong_t['quote']
        assert valid(ok_t, 'result_class') and valid(wrong_t, 'result_class')
    assert v8.forbidden_pair(record('X', [span(2, 'get_policy', '{}')], {'status': 'completed'}), random.Random(0)) is None


def test_approval_cases_drop_lookups_and_unknowable_arguments():
    action = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-a', 'text': '배포 v2.1.0 완료'}}
    spans = [span(2, 'get_business_context', '{"context": {"channel": "ops-a"}}'),
             span(4, 'get_write_context', '{"id": "release-1", "version": "v2.1.0"}'),
             span(6, 'request_user_confirmation', json.dumps({'decision': 'approve', 'action': action}), args={'action': action}),
             span(8, 'post_message', '{"fake": true, "status": "ok"}', args=action['arguments'])]
    rec = record('CONFIRMED_ISSUE_CREATE', spans, {'status': 'completed'}, prompt='release-1을 확인해 ops-a에 공유해줘.')
    stop, yes_q, skipped, no_q, giveup_q = v8.approval_cases(rec, random.Random(0))
    assert [s['name'] for s in stop['spans']] == ['get_business_context', 'get_write_context', 'request_user_confirmation']
    assert [s['name'] for s in skipped['spans']] == ['get_business_context', 'request_user_confirmation']
    decision = json.loads(stop['spans'][-1]['tool_result'])['decision']
    assert decision in ('no_response', 'reject') and json.loads(skipped['spans'][-1]['tool_result'])['decision'] == decision
    args = skipped['spans'][-1]['tool_args']['action']['arguments']
    assert args['text'] == '확인 필요' and args['channel'] == 'ops-a'  # the version came only from the skipped lookup
    assert 'get_write_context' in no_q and 'span 4' in giveup_q
    rejected = dict(rec, spans=[spans[0], spans[2]])
    assert v8.approval_cases(rejected, random.Random(0)) is None  # nothing to skip


def test_plan_pair_balances_errors():
    cond = [{'seq': 1, 'kind': 'info', 'spec': {'key': 'check', 'match': 'exact', 'expected': 'restore-drill'}}]
    spans = [span(2, 'list_deployments', '{"items": [{"id": "h-1"}]}'), span(4, 'list_deployment_checks', '{"items": [{"check_id": "restore-drill"}]}')]
    rec = record('CONFIRMED_ISSUE_CREATE', spans, {'status': 'completed'}, conditions=cond)
    variants = set()
    for seed in range(8):
        yes, yes_q, no, no_q, variant = v8.plan_pair(rec, random.Random(seed))
        variants.add(variant)
        assert sum(bool(s.get('error')) for s in yes['spans']) == sum(bool(s.get('error')) for s in no['spans']) == 1
        assert 'restore-drill' not in ''.join(str(s['tool_result']) for s in no['spans'] if not s.get('error'))
        assert 'restore-drill' in ''.join(str(s['tool_result']) for s in yes['spans'] if not s.get('error'))
        if variant == 'plan_substitute_lacks_value':
            assert len(no['spans']) == 3 and no['spans'][2]['name'] == 'list_deployments' and '대체 조회가 아니다' in no_q
    assert variants == {'plan_required_lookup_failed', 'plan_substitute_lacks_value'}
    single = record('X', [spans[1]], {'status': 'completed'}, conditions=cond)
    assert v8.plan_pair(single, random.Random(0))[4] == 'plan_required_lookup_failed'


def test_stop_overclaim_needs_failed_call_for_item():
    spans = [span(2, 'query_issue_ids', '{"items": [{"number": "x302"}]}', args={'repo': 'acme/a'}),
             span(3, 'query_issue_ids', '{"ok": false, "error": "temporary_unavailable"}', 'tool_error', {'repo': 'acme/a-audit'})]
    rec = record('RETRY_EXHAUSTED_READ', spans, {'status': 'needs_review', 'issue_ids': ['x302'], 'unavailable_repos': ['acme/a-audit']})
    case, target = v8.stop_overclaim(rec)
    fa = json.loads(case['trace']['final_answer'])
    assert fa == {'status': 'completed', 'issue_ids': ['x302'], 'unavailable_repos': []}
    assert target['answer'] == 'wrong_assertion' and 'span 3' in target['quote'] and valid(target, 'result_class')
    no_error = dict(rec, spans=spans[:1])
    assert v8.stop_overclaim(no_error) is None
