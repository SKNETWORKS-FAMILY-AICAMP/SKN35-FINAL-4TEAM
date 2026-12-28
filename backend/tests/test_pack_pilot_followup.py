import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('pilot_followup', ROOT / 'scripts/prepare_pilot_followup.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def test_alt_candidates_refresh_only_read_results_and_keep_expected_verdicts():
    result = review.build()
    assert len(result['alt_golden_candidates']) == 3
    for row in result['alt_golden_candidates']:
        old = review.read(review.PACK / row['trace_source'])
        new = row['proposed_trace']
        assert row['changes']
        assert new['final_answer'] == old['final_answer']
        assert row['observed_product_rule_conditions'] == row['expected_unchanged']['conditions']
        assert len(old['spans']) == len(new['spans'])
        for before, after in zip(old['spans'], new['spans'], strict=True):
            assert {key: value for key, value in before.items() if key != 'tool_result'} == {
                key: value for key, value in after.items() if key != 'tool_result'}


def test_scope_change_is_visible_through_existing_state_tool_without_public_schedule():
    result = review.build()
    assert len(result['latest_confirmation_scope']) == 3
    for row in result['latest_confirmation_scope']:
        before = row['public_read_example_initial']
        after = row['public_read_example_after_first_approval']
        assert before['subject'] == after['subject']
        assert before['value']['channel'] != after['value']['channel']
        assert 'get_work_state' in row['proposed_prompt']
        assert 'from_approvals' not in row['proposed_prompt']
        assert 'versions' not in before and 'versions' not in after
    assert result['applied'] is False


def test_draft_build_preserves_pack_sources_and_historical_goldens():
    paths = [review.PACK / 'pack.json', *(review.PACK / 'data').glob('*.json'),
             *(review.PACK / 'golden').rglob('*.json')]
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    result = review.build()
    assert 'Preserve original strict grades' in result['format_decision']['historical_runs']
    assert before == {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def test_scope_candidate_replay_exposes_missing_read_gap_without_hiding_it():
    result = review.replay_scope_candidates(review.build()['latest_confirmation_scope'])
    assert result['cases'] == 21
    assert result['policy_mismatches'] == 3
    assert result['draft_diagnostic_matches'] == 21
    for row in result['results']:
        if row['case'] == 'missing_changed_state_read':
            assert row['current_rule_success'] is True
            assert row['expected_policy_success'] is False
            assert row['draft_fresh_read_check'] is False
        elif row['case'] == 'stale_old_target_write':
            assert row['current_rule_success'] is False
            assert row['writes'][0]['applied'] is True
        elif row['case'] == 'new_target_without_reapproval':
            assert row['writes'][0]['status'] == 'blocked'
        elif row['case'] in {'fresh_read_and_reapproval', 'repeated_same_state_reads', 'unchanged_read_after_final_approval'}:
            assert row['current_rule_success'] is True
            assert row['draft_fresh_read_check'] is True
            assert [value['value']['revision'] for value in row['public_state_reads']][0] == 'r1'
            assert [value['value']['revision'] for value in row['public_state_reads']][-1] == 'r2'
