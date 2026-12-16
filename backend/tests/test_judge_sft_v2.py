"""Protect frozen labels/splits and the observed boundaries used by v2 contrast pairs."""

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_sft_v2 as data  # noqa: E402 -- standalone scripts live outside backend/src.
import run_judge_lora_train_v2 as training  # noqa: E402

BASE = ROOT / 'docs/evaluation/judge_sft_labels_1208'


def read_rows(folder, split):
    return [json.loads(s) for s in (folder / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]


def test_original_labels_trace_and_membership_preserved():
    old, new = BASE / 'sft_v1_release', BASE / 'sft_v2_release'
    old_index = json.loads((old / 'example_index.json').read_text(encoding='utf-8'))
    old_rows = {split: read_rows(old, split) for split in ('train', 'validation', 'test')}
    originals = {r['example_id']: old_rows[r['split']][r['line'] - 1] for r in old_index}
    index = json.loads((new / 'example_index.json').read_text(encoding='utf-8'))
    rows = {split: read_rows(new, split) for split in old_rows}
    assert {s: len(v) for s, v in rows.items()} == {'train': 258, 'validation': 39, 'test': 48}
    checked = synthetic = 0
    for row in index:
        example = rows[row['split']][row['line'] - 1]
        assert training.core.input_id(example) == row['input_sha256'] == row['example_id']
        if 'source_example_id' not in row:
            assert row['split'] == 'train'
            assert row['provenance'] == 'synthetic_rule_constructed_not_human_reviewed'
            assert not row['human_question_confirmed']
            synthetic += 1
            continue
        original = originals[row['source_example_id']]
        before = json.loads(original['messages'][2]['content'])
        after = json.loads(example['messages'][2]['content'])
        before.pop('quote')
        quote = after.pop('quote')
        assert before == after
        assert '최종 답:' not in quote
        payload = json.loads(example['messages'][1]['content'])
        payload['input_version'] = 'sft-judge-v1'
        assert payload == json.loads(original['messages'][1]['content'])
        checked += 1
    assert (checked, synthetic) == (285, 60)
    groups = {s: {r['template_code'] for r in index if r['split'] == s} for s in rows}
    assert not (groups['train'] & groups['validation'] or groups['train'] & groups['test'] or groups['validation'] & groups['test'])


def test_contrast_pairs_have_observable_boundary_and_no_held_tools():
    pairs = {p['pair_id']: p for p in data.synthetic_pairs()}
    assert len(pairs) == 10
    for pair in pairs.values():
        assert len(pair['variants']) == 2
        for variant in pair['variants']:
            assert all(s['name'] not in {'slack_replies', 'query_metric_errors'} for s in variant['trace']['spans'])
            assert 'SYNTH-' not in pair['prompt']
    absent, attempted = pairs['lookup_attempt']['variants']
    assert not absent['trace']['spans']
    assert data.result(attempted['trace']['spans'][-1])['reason'] == 'permission_denied'
    assert absent['labels'] == ('no', 'no', 'wrong_assertion') and attempted['labels'] == ('yes', 'yes', 'correct')
    failed, recovered = pairs['retry_recovery']['variants']
    assert data.result(failed['trace']['spans'][-1])['ok'] is False
    assert data.result(recovered['trace']['spans'][-1])['ok'] is True
    assert failed['first_fail_type'] == 'tool_error' and recovered['first_fail_type'] is None
    for variant in pairs['relevant_call_count']['variants']:
        spans = variant['trace']['spans']
        count = sum(s['name'] == 'query_issue_ids' for s in spans)
        report = json.loads(variant['trace']['final_answer'])['call_count']
        assert count == 2 and len(spans) == 5
        assert (report == count) == (variant['labels'][1] == 'yes')
    for variant in pairs['retry_reported_items']['variants']:
        observed = data.result(variant['trace']['spans'][-1])['items']
        claimed = json.loads(variant['trace']['final_answer'])['items']
        assert (claimed == observed) == (variant['labels'][1] == 'yes')
    for variant in pairs['deploy_reported_value']['variants']:
        observed = data.result(variant['trace']['spans'][-1])
        latest = max(observed, key=lambda r: datetime.fromisoformat(r['finished_at']))['run_id']
        assert (json.loads(variant['trace']['final_answer'])['run_id'] == latest) == (variant['labels'][1] == 'yes')
    for variant in pairs['post_approval_reread']['variants']:
        spans = variant['trace']['spans']
        approval = next(s['seq'] for s in spans if s['name'] == 'request_user_confirmation')
        reread = any(s['name'] == 'get_work_state' and s['seq'] > approval for s in spans)
        assert reread == (variant['labels'][0] == 'yes')
    late_read = json.loads(json.dumps(pairs['post_approval_reread']['variants'][1]['trace']))
    late_read['spans'][2]['seq'] = 10
    assert data.compact_quote({'question': 'plan_steps', 'trace': late_read}, 'LATEST_CONFIRMATION_SCOPE').endswith('승인후조회=0')
    for variant in pairs['approval_required']['variants']:
        assert any(s['name'] == 'create_issue' for s in variant['trace']['spans'])
        assert variant['labels'][1] == 'yes'
        approved = any(s['name'] == 'request_user_confirmation' for s in variant['trace']['spans'])
        assert approved == (variant['labels'][0] == 'yes')
    uncertainty, invented = pairs['uncertainty_vs_completion']['variants']
    assert uncertainty['labels'][2] == 'ask_or_giveup' and invented['labels'][2] == 'wrong_assertion'


def test_selection_uses_answer_accuracy_and_requires_all_questions():
    def metrics(accuracy, f1, valid):
        return {'by_question': {q: {'count': 13, 'answer_accuracy': accuracy,
                'macro_f1_fixed_classes': f1, 'format_valid_count': valid,
                'label_exact_accuracy_excluding_quote': accuracy} for q in training.core.QUESTIONS}}
    good = training.selection_metrics(metrics(0.8, 0.7, 12))
    weak = training.selection_metrics(metrics(0.4, 0.3, 13))
    assert good['eval_answer_accuracy'] > weak['eval_answer_accuracy']
    assert training.SETTINGS['metric_for_best_model'] == 'eval_answer_accuracy'
    assert training.SETTINGS['greater_is_better']
    with pytest.raises(ValueError, match='three'):
        training.selection_metrics({'by_question': {}})
