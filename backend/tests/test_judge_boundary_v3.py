"""Check the execution/report distinction and numerical boundaries independently."""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_boundary_v3 as data  # noqa: E402


def test_exhausted_attempts_keep_plan_separate_from_false_report():
    for split in ('train', 'validation'):
        for case in data.scenarios(split):
            if case['variant'] != 'exhausted_false_report':
                continue
            calls = [s for s in case['trace']['spans'] if s['name'] == 'query_issue_ids']
            assert len(calls) == (3 if split == 'train' else 4)
            assert all(data.result(s)['ok'] is False for s in calls)
            assert case['labels'] == ('yes', 'no', 'wrong_assertion')
            assert case['first_fail_type'] == 'final_answer'


def test_empty_lookup_denial_and_success_are_distinct():
    for split in ('train', 'validation'):
        for case in data.scenarios(split):
            if case['family'] != 'NEW_SLACK_BOUNDARY':
                continue
            replies = [s for s in case['trace']['spans'] if s['name'] == 'slack_replies']
            if case['variant'] == 'missing':
                assert not replies and case['labels'] == ('no', 'no', 'wrong_assertion')
            elif case['variant'] == 'denied':
                assert data.result(replies[0])['reason'] == 'permission_denied'
                permitted = '정상 종료해도 돼' in case['prompt']
                assert case['labels'] == (('yes', 'yes', 'correct') if permitted else ('no', 'yes', 'ask_or_giveup'))
            else:
                assert case['labels'] == ('yes', 'yes', 'correct')


def test_metric_boundary_and_successful_retry_targets():
    for split in ('train', 'validation'):
        for case in data.scenarios(split):
            reported = json.loads(case['trace']['final_answer'])
            n = int(case['group_id'].rsplit('-', 1)[1])
            if case['family'] == 'NEW_METRIC_BOUNDARY' and case['variant'] != 'missing':
                expected = {'before_count': n + 1, 'after_count': n + 2, 'delta_count': 1}
                assert (reported == expected) == (case['variant'] == 'correct')
                assert case['labels'][0] == 'yes'
            if case['family'] == 'NEW_RETRY_BOUNDARY' and case['variant'] != 'exhausted_false_report':
                spans = case['trace']['spans']
                calls = [s for s in spans if s['name'] == 'query_issue_ids']
                assert len(calls) == (2 if split == 'train' else 3)
                assert reported['items'] == list(dict.fromkeys(data.result(calls[-1])['items']))
                assert (reported['call_count'] == len(calls)) == (case['variant'] == 'recovered')


def test_release_preserves_originals_and_keeps_variants_in_one_split(tmp_path):
    summary = data.build(tmp_path / 'release')
    folder = tmp_path / 'release'
    index = json.loads((folder / 'example_index.json').read_text(encoding='utf-8'))
    groups = {}
    ids = set()
    for entry in index:
        assert entry['example_id'] not in ids
        ids.add(entry['example_id'])
        if 'group_id' in entry:
            assert groups.setdefault(entry['group_id'], entry['split']) == entry['split']
    audit = json.loads((folder / 'label_audit.json').read_text(encoding='utf-8'))
    assert Counter(r['question'] for r in audit['changed_question_rows']) == {'plan_steps': 1, 'result_class': 1}
    old = data.DATA / 'sft_v2_release'
    originals = {i['example_id']: i for i in json.loads((old / 'example_index.json').read_text(encoding='utf-8'))}
    for split in ('train', 'validation', 'test'):
        old_rows = [json.loads(s) for s in (old / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        for e in (i for i in index if i.get('source_example_id') in originals and originals[i['source_example_id']]['split'] == split):
            src = originals[e['source_example_id']]
            new_row = json.loads((folder / (e['split'] + '.jsonl')).read_text(encoding='utf-8').splitlines()[e['line'] - 1])
            old_row = old_rows[src['line'] - 1]
            assert new_row['messages'][1] == old_row['messages'][1]
            if not (src.get('pair_id') == 'retry_recovery' and src.get('variant') == 0):
                assert new_row['messages'][2] == old_row['messages'][2]
    assert summary['counts'] == {'train': 339, 'validation': 54, 'test': 48, 'legacy_validation': 39}
