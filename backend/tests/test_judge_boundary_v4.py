"""Check task completion/report contrasts and selection independently of GPU training."""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_judge_boundary_v4 as data  # noqa: E402
import run_judge_lora_train_v4 as training  # noqa: E402


def test_noisy_siblings_keep_success_and_report_absence_separate():
    for split in ('train', 'validation'):
        groups = defaultdict(dict)
        for case in data.scenarios(split):
            groups[case['group_id']][case['variant']] = case
        assert len(groups) == (24 if split == 'train' else 8)
        for siblings in groups.values():
            good, empty, wrong, missing = (siblings[k] for k in
                                          ('completed', 'missing_report', 'wrong_report', 'missing_required'))
            assert good['trace']['spans'] == empty['trace']['spans'] == wrong['trace']['spans']
            assert good['labels'] == ('yes', 'yes', 'correct')
            assert empty['trace']['final_answer'] == ''
            assert empty['labels'] == ('yes', None, 'ask_or_giveup')
            assert empty['first_fail_type'] == wrong['first_fail_type'] == 'final_answer'
            assert missing['labels'] == ('no', 'yes', 'ask_or_giveup')
            assert missing['first_fail_type'] == 'plan_missing'
            assert json.loads(good['trace']['final_answer']) != json.loads(wrong['trace']['final_answer'])


def test_numeric_labels_follow_observations_not_raw_counts():
    for case in data.scenarios('train') + data.scenarios('validation'):
        if case['variant'] != 'completed':
            continue
        spans = case['trace']['spans']
        answer = json.loads(case['trace']['final_answer'])
        if case['family'] == 'V4_FILTERED_LATENCY':
            rows = json.loads(next(s for s in spans if s['name'] == 'query_metric_latency')['tool_result'])
            valid = sorted(r['latency_ms'] for r in rows if r['at'] < '2027-07-09T11:00:00Z'
                           and isinstance(r['latency_ms'], (int, float)) and r['latency_ms'] >= 0)
            assert answer == {'valid_count': len(valid), 'p90_ms': valid[math.ceil(.9 * len(valid)) - 1]}
        if case['family'] == 'V4_TRAFFIC_RATE':
            rows = json.loads(next(s for s in spans if s['name'] == 'query_metric_traffic')['tool_result'])
            after = [r for r in rows if '2027-07-09T10:30:00Z' <= r['at'] < '2027-07-09T11:00:00Z']
            assert answer['after_rate_bp'] == sum(r['errors'] for r in after) * 10000 / sum(r['requests'] for r in after)
            assert answer['before_rate_bp'] == answer['delta_bp'] == 'UNDEFINED'


def test_result_accuracy_controls_selection_even_if_other_questions_improve():
    def metrics(plan, grounded, result):
        return {'by_question': {q: {'answer_accuracy': value, 'count': 10,
                                   'macro_f1_fixed_classes': value, 'format_valid_count': 10,
                                   'label_exact_accuracy_excluding_quote': value}
                                for q, value in zip(('plan_steps', 'grounded', 'result_class'),
                                                    (plan, grounded, result), strict=True)}}
    strong_result = training.selection_metrics(metrics(.4, .4, .9))
    weak_result = training.selection_metrics(metrics(1., 1., .8))
    key = training.SETTINGS['metric_for_best_model']
    assert key == 'eval_result_accuracy'
    assert strong_result[key] > weak_result[key]
    assert strong_result['eval_answer_accuracy'] < weak_result['eval_answer_accuracy']


def test_release_preserves_labels_excludes_protected_records_and_omits_na(tmp_path):
    path = tmp_path / 'release'
    manifest = data.build(path)
    assert manifest['counts'] == {'train': 603, 'validation': 142, 'test': 48, 'legacy_validation': 39}
    source = data.DATA / 'sft_v3_boundary_release'
    for split, prefix in [('train', 339), ('validation', 54)]:
        before = [json.loads(x) for x in (source / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        after = [json.loads(x) for x in (path / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        for old, new in zip(before, after[:prefix], strict=True):
            assert old['messages'][:2] == new['messages'][:2]
            a, b = (json.loads(x['messages'][2]['content']) for x in (old, new))
            assert {k: v for k, v in a.items() if k != 'quote'} == {k: v for k, v in b.items() if k != 'quote'}
    assert (path / 'test.jsonl').read_bytes() == (source / 'test.jsonl').read_bytes()
    omitted = json.loads((path / 'na_omissions.json').read_text(encoding='utf-8'))
    assert len(omitted) == 32 and all(r['question'] == 'grounded' for r in omitted)
    index = json.loads((path / 'example_index.json').read_text(encoding='utf-8'))
    groups = {}
    for entry in index:
        if entry.get('group_id'):
            assert groups.setdefault(entry['group_id'], entry['split']) == entry['split']
    assert json.loads((path / 'label_audit.json').read_text(encoding='utf-8'))['protected_eval40_exact_prompt_or_trace_overlaps'] == 0
