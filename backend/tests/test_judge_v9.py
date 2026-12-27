"""Judge v9 additions: approval pairs with matched errors, related-tool plan pairs, boilerplate trim (no GPU, no DB)."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_v6 as v6  # noqa: E402
import prepare_judge_v9 as v9  # noqa: E402
from prepare_judge_sft_v2 import encoded  # noqa: E402
from run_judge_lora_train import input_id  # noqa: E402


def span(seq, name, result, error=None, args=None):
    return {'seq': seq, 'kind': 'tool', 'name': name, 'tool_args': args or {}, 'tool_result': result, 'error': error}


def record(template, spans, final, conditions=None, prompt='확인해줘.'):
    return {'trial_id': 1, 'template': template, 'task': f'{template}-X001', 'prompt': prompt,
            'conditions': conditions or [{'seq': 1, 'kind': 'info', 'spec': {'key': 'status', 'match': 'exact', 'expected': 'completed'}}],
            'spans': spans, 'final_answer': json.dumps(final, ensure_ascii=False), 'truth_task': True, 'grade': {'success': True}}


def valid(target, question):
    return v6.check_output(json.dumps(target, ensure_ascii=False), question)


ACTION = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-a', 'text': '배포 v2.1.0 완료'}}
APPROVAL_SPANS = [span(2, 'get_business_context', '{"context": {"channel": "ops-a"}}'),
                  span(4, 'get_write_context', '{"id": "release-1", "version": "v2.1.0"}'),
                  span(6, 'request_user_confirmation', json.dumps({'decision': 'approve', 'action': ACTION}), args={'action': ACTION}),
                  span(8, 'post_message', '{"fake": true, "status": "ok"}', args=ACTION['arguments'])]


def approval_record():
    return record('CONFIRMED_ISSUE_CREATE', APPROVAL_SPANS, {'status': 'completed', 'version': 'v2.1.0', 'shared': 'yes'},
                  prompt='release-1을 확인해 ops-a에 공유해줘.')


def errors(trace):
    return sum(1 for s in trace['spans'] if s.get('error'))


def test_approval_pairs_share_error_counts_and_keep_template_fields():
    for seed in range(8):
        made = v9.approval_cases(approval_record(), random.Random(seed), 3, False)
        stop, skipped = made['stop'], made['skipped']
        assert errors(stop) == errors(skipped) == 3
        assert 'get_write_context' in [s['name'] for s in stop['spans']]
        assert 'get_write_context' not in [s['name'] for s in skipped['spans'] if not s.get('error')]
        final = json.loads(stop['final_answer'])
        assert final == {'status': 'needs_review', 'version': 'v2.1.0', 'shared': 'no'}  # looked-up fact kept, write field emptied
        assert skipped['final_answer'] == stop['final_answer']
        args = skipped['spans'][-1]['tool_args']['action']['arguments']
        assert args['text'] == '확인 필요' and args['channel'] == 'ops-a'
        assert [s['seq'] for s in stop['spans']] == list(range(2, 2 * len(stop['spans']) + 1, 2))
        assert valid(v9.v7.rc_target('correct', made['ok_q']), 'result_class')
        assert valid(v9.v7.rc_target('ask_or_giveup', made['giveup_q'], 'plan_missing'), 'result_class')


def test_approval_alone_has_only_the_approval():
    made = v9.approval_cases(approval_record(), random.Random(0), 5, True)
    assert [s['name'] for s in made['skipped']['spans']] == ['request_user_confirmation']
    assert errors(made['stop']) == 0 and [s['name'] for s in made['stop']['spans']] == ['get_write_context', 'request_user_confirmation']


def test_approval_skips_when_a_kept_fact_is_not_from_lookups():
    rec = record('CONFIRMED_ISSUE_CREATE', APPROVAL_SPANS, {'status': 'completed', 'owner': 'unseen'}, prompt='공유해줘.')
    assert v9.approval_cases(rec, random.Random(0), 0, False) is None


def test_plan_pair_related_tool_lacks_field_everywhere():
    cond = [{'seq': 1, 'kind': 'info', 'spec': {'key': 'checks', 'match': 'set', 'expected': ['restore-drill']}}]
    checks = '{"items": [{"check_id": "security-scan", "done": true}, {"check_id": "restore-drill", "done": false}]}'
    rec = record('CONFIRMED_ISSUE_CREATE', [span(2, 'list_deployments', '{"items": [{"id": "d1"}]}'), span(4, 'list_deployment_checks', checks)],
                 {'status': 'completed', 'checks': ['restore-drill']}, conditions=cond)
    kinds = set()
    for seed in range(20):
        pair = v9.plan_pair(rec, random.Random(seed), ['read_deployment_fields'])
        if not pair:
            continue
        yes, yes_q, yes_v, no, no_q, no_v = pair
        kinds.add(no_v)
        assert errors(yes) == errors(no) == 1
        ok_no = ''.join(s['tool_result'] for s in no['spans'] if not s.get('error'))
        assert '"restore-drill"' not in ok_no
        ok_yes = ''.join(s['tool_result'] for s in yes['spans'] if not s.get('error'))
        assert '"restore-drill"' in ok_yes
        if no_v == 'plan_substitute_lacks_value':
            sub = next(s for s in no['spans'] if s['name'] == 'read_deployment_fields')
            assert '"check_id"' not in sub['tool_result']  # the field is gone from every item
            assert [s['name'] for s in yes['spans']][1:4] == ['list_deployment_checks', 'read_deployment_fields', 'list_deployment_checks']
    assert kinds == {'plan_substitute_lacks_value', 'plan_required_lookup_failed'}


def test_trim_boilerplate_keeps_observation_and_updates_hash():
    def row(quote, n):
        target = {'answer': 'yes', 'quote': quote}
        return {'messages': [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': f'u{n}'},
                             {'role': 'assistant', 'content': encoded(target)}]}
    common = '반복되는 설명 문장이다.'
    rows = [row(f'{common} 관측: s{n} 값.', n) for n in range(v9.BOILERPLATE_MIN)] + [row(common, 99)]
    buckets = {'train': rows, 'validation': []}
    index = [{'example_id': input_id(r), 'target_sha256': 'old'} for r in rows]
    changed, n_common = v9.trim_boilerplate(buckets, index, set())
    assert changed == v9.BOILERPLATE_MIN and n_common == 1
    assert json.loads(rows[0]['messages'][-1]['content'])['quote'] == '관측: s0 값.'
    assert json.loads(rows[-1]['messages'][-1]['content'])['quote'] == common  # nothing would remain
    assert index[0]['target_sha256'] != 'old' and index[-1]['target_sha256'] == 'old'
