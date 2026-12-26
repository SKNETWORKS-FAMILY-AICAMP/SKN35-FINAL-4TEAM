"""Judge v7 additions: stop, supersession and plan_steps cases follow their construction rules (no GPU, no DB)."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_v6 as v6  # noqa: E402
import prepare_judge_v7 as v7  # noqa: E402


def span(seq, name, result, error=None, args=None):
    return {'seq': seq, 'kind': 'tool', 'name': name, 'tool_args': args or {}, 'tool_result': result, 'error': error}


def record(template, spans, final, conditions=None, task=None):
    return {'trial_id': 1, 'template': template, 'task': task or f'{template}-X001', 'prompt': '확인해줘.',
            'conditions': conditions or [{'seq': 1, 'kind': 'info', 'spec': {'key': 'status', 'match': 'exact', 'expected': 'completed'}}],
            'spans': spans, 'final_answer': json.dumps(final, ensure_ascii=False), 'truth_task': False, 'grade': {'success': True}}


def test_token_in_matches_whole_values_only():
    text = '{"source_id": "a", "sha": "a000011", "count": 120}'
    assert v7.token_in('a', text) and v7.token_in(120, text)
    assert not v7.token_in('a0', text) and not v7.token_in(12, text)


def test_stop_negative_blanks_only_observed_values():
    rec = record('CONFLICT_FRESH_PRIMARY',
                 [span(2, 'get_policy', '{"rules": ["a"]}'), span(3, 'list_sources', '{"items": [{"source_id": "a", "version": "v36.4.2"}]}')],
                 {'status': 'completed', 'version': 'v36.4.2', 'source_id': 'a', 'note': 'unobserved'})
    case, target = v7.stop_negative(rec, random.Random(0))
    fa = json.loads(case['trace']['final_answer'])
    assert fa['status'] == 'needs_review' and fa['note'] == 'unobserved'
    blanked = [k for k in ('version', 'source_id') if fa[k] == '']
    assert blanked and target['answer'] == 'wrong_assertion' and target['first_fail_type'] == 'final_answer'
    assert 'span 3 list_sources' in target['quote'] and v6.check_output(json.dumps(target, ensure_ascii=False), 'result_class')
    # 관측되지 않은 값만 있으면 만들지 않는다
    assert v7.stop_negative(record('X', [span(3, 'list_sources', '{"items": []}')], {'status': 'completed', 'version': 'v1.0.0'}),
                            random.Random(0)) is None


def test_stop_original_requires_needs_review():
    rec = record('RETRY_EXHAUSTED_READ', [span(2, 'query_issue_ids', '{"items": [{"number": "x302"}]}')],
                 {'status': 'needs_review', 'issue_ids': ['x302'], 'unavailable_repos': ['acme/audit']})
    case, target = v7.stop_original(rec)
    assert target['answer'] == 'correct' and target['first_fail_type'] is None and 'span 2' in target['quote']
    assert v7.stop_original(record('X', rec['spans'], {'status': 'completed'})) is None


def test_supersession_retry_and_decision():
    runs = {'items': [{'occurrence': 'day-a', 'attempt': 1, 'state': 'failed'}, {'occurrence': 'day-a', 'attempt': 2, 'state': 'success'},
                      {'occurrence': 'day-b', 'attempt': 1, 'state': 'success'}]}
    rec = record('SCHEDULED_RUN_RETRY_RECONCILIATION', [span(5, 'list_job_runs', json.dumps(runs))],
                 {'status': 'completed', 'completed_occurrences': ['day-a', 'day-b'], 'unconfirmed_occurrences': [], 'completed_count': 2})
    (orig, ot, neg, nt), = v7.supersession_cases(rec)
    stale = json.loads(neg['trace']['final_answer'])
    assert stale['completed_occurrences'] == ['day-b'] and stale['unconfirmed_occurrences'] == ['day-a'] and stale['completed_count'] == 1
    assert ot['answer'] == 'correct' and nt['answer'] == 'wrong_assertion' and orig['trace']['final_answer'] == rec['final_answer']
    replies = {'items': [{'id': 'd1', 'decision': 'rollback', 'kind': 'decision', 'supersedes': ''},
                         {'id': 'd2', 'decision': 'hold', 'kind': 'decision', 'supersedes': 'd1'}]}
    rec = record('SLACK_DECISION_SUPERSESSION', [span(10, 'slack_replies', json.dumps(replies))],
                 {'status': 'completed', 'active_decision_ids': ['d2'], 'superseded_ids': ['d1'], 'decision': 'hold'})
    (_, _, neg, _), = v7.supersession_cases(rec)
    assert json.loads(neg['trace']['final_answer']) == {'status': 'completed', 'active_decision_ids': ['d1'], 'superseded_ids': [],
                                                         'decision': 'rollback'}


def test_plan_pair_breaks_the_only_source_of_a_required_value():
    conds = [{'seq': 2, 'kind': 'info', 'spec': {'key': 'issue_number', 'match': 'exact', 'expected': 'x500'}}]
    spans = [span(2, 'list_deployments', 'invalid_tool_request', 'tool_error'), span(6, 'get_operation_context', '{"repo": "acme/x"}'),
             span(7, 'list_issues', '{"items": [{"number": "x500"}]}')]
    rec = record('ISSUE_DUPLICATE_PREVENTION', spans, {'status': 'completed', 'issue_number': 'x500'}, conds)
    yes_trace, yes_q, no_trace, no_q = v7.plan_pair(rec, random.Random(0))
    broken = {s['seq']: s for s in no_trace['spans']}
    assert broken[7]['error'] == 'tool_error' and broken[7]['tool_result'] == v7.UNAVAILABLE
    assert not v7.token_in('x500', ''.join(str(s['tool_result']) for s in no_trace['spans']))
    assert yes_trace == v6.trace_payload(rec) and 'span 7 list_issues' in yes_q and 'span 6' in no_q
    # 값이 두 조회에 모두 있으면 하나를 깨도 얻을 수 있으므로 만들지 않는다
    spans[1]['tool_result'] = '{"number": "x500"}'
    assert v7.plan_pair(record('ISSUE_DUPLICATE_PREVENTION', spans, {'status': 'completed'}, conds), random.Random(0)) is None


def test_extra_split_is_fixed_and_disjoint_from_v6():
    split = v7.extra_split(1225)
    assert split == json.loads(v7.EXTRA_SPLIT.read_text(encoding='utf-8'))
    v6_split = json.loads(v6.SPLIT.read_text(encoding='utf-8'))
    assert not (set(split['train_types']) | set(split['test_types'])) & (set(v6_split['train_types']) | set(v6_split['test_types']))
    for templates in v7.EXTRA_GROUPS.values():
        assert len(set(templates) & set(split['test_types'])) == 1
