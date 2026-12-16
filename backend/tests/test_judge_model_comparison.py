"""Offline comparison must penalize missing outputs and keep all evaluation provenance."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/evaluate_judge_models.py'
SPEC = importlib.util.spec_from_file_location('evaluate_judge_models', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def fixture_data():
    rows = {}
    contract = {'output': {'plan_steps': ['answer', 'quote'], 'grounded': ['answer', 'quote'],
                           'result_class': ['answer', 'quote', 'result_class', 'first_fail_type', 'judge_status']}}
    for tid, classification in enumerate(('correct', 'wrong_assertion', 'ask_or_giveup'), 1):
        for question in module.QUESTIONS:
            answer = classification if question == 'result_class' else 'no' if (question, tid) in {('grounded', 2), ('plan_steps', 3)} else 'yes'
            target = {'answer': answer, 'quote': '근거 span 1'}
            if question == 'result_class':
                target.update(result_class=answer, judge_status='ok',
                              first_fail_type=None if answer == 'correct' else 'final_answer' if tid == 2 else 'plan_missing')
            eid = f'{tid}:{question}'
            rows[eid] = {'example_id': eid, 'question_kind': question, 'target': target,
                         'source_trial_ids': [tid], 'template_code': f'TEMPLATE_{tid}',
                         'messages': [{'role': 'system', 'content': 'criterion'}, {'role': 'user', 'content': '{}'}]}
    dataset = {'rows': rows, 'contract': contract, 'split': 'test', 'manifest': {'limits': ['synthetic fixture']},
               'dataset_manifest_sha256': 'a' * 64, 'input_contract_sha256': 'b' * 64}
    submissions = {r: module.template(dataset, r) for r in module.RUNS}
    for run, submitted in submissions.items():
        submitted['models'] = {q: {'model_id': 'api' if run == 'api_baseline' else 'base', 'revision': 'pinned'}
                               for q in module.QUESTIONS}
        submitted['adapter_sha256'] = 'c' * 64 if run == 'sft_lora' else None
        submitted['cost_basis'] = 'synthetic unit test, not real measurements'
        for record in submitted['records']:
            record['response_text'] = json.dumps(rows[record['example_id']]['target'])
            record['cost_krw'], record['latency_sec'] = 1.0, 2.0
    return dataset, submissions


def test_perfect_predictions_and_three_questions_form_one_trial():
    dataset, submitted = fixture_data()
    submitted['sft_lora']['records'][0]['quote_review'] = 'correct'
    report, _ = module.evaluate(dataset, submitted)
    result = report['models']['sft_lora']
    assert result['mean_question_macro_f1'] == 1
    assert result['questions']['result_class']['cohen_kappa'] == 1
    assert result['questions']['result_class']['first_fail_accuracy'] == 1
    assert result['combined_trials']['source_trials'] == 3
    assert result['combined_trials']['false_success_among_predicted_success']['denominator'] == 1
    assert result['combined_trials']['false_success_among_predicted_success']['errors'] == 0
    assert result['manual_quote_review']['accuracy_on_reviewed'] == 1
    assert report['models']['base_model']['manual_quote_review']['accuracy_on_reviewed'] is None
    assert report['comparison']['adoption_verdict'] == 'insufficient_evidence'


def test_missing_invalid_and_undecidable_are_not_dropped():
    dataset, submitted = fixture_data()
    records = {r['example_id']: r for r in submitted['sft_lora']['records']}
    records['1:grounded'].update(response_text=None, cost_krw=None, latency_sec=None)
    records['2:grounded']['response_text'] = '{"answer":"yes"}'
    records['3:grounded']['response_text'] = '{"answer":"undecidable","quote":"記録不足"}'
    report, _ = module.evaluate(dataset, submitted)
    result = report['models']['sft_lora']
    assert result['questions']['grounded']['n'] == 3
    assert result['questions']['grounded']['accuracy'] == 0
    assert result['questions']['grounded']['macro_f1'] == 0
    assert result['response_status_counts'] == {'ok': 6, 'missing': 1, 'invalid': 1, 'undecidable': 1}
    assert not report['comparison']['comparable']
    assert result['cost']['mean_per_question_krw'] is None
    assert result['latency']['p95_sec'] is None


def test_false_success_denominators_use_combined_verdict():
    dataset, submitted = fixture_data()
    for record in submitted['sft_lora']['records']:
        if record['example_id'].startswith('2:'):
            q = dataset['rows'][record['example_id']]['question_kind']
            target = {'answer': 'correct' if q == 'result_class' else 'yes', 'quote': 'span 1'}
            if q == 'result_class':
                target.update(result_class='correct', first_fail_type=None, judge_status='ok')
            record['response_text'] = json.dumps(target)
    report, _ = module.evaluate(dataset, submitted)
    result = report['models']['sft_lora']['combined_trials']
    assert result['false_success_among_predicted_success']['errors'] == 1
    assert result['false_success_among_predicted_success']['denominator'] == 2
    assert result['false_positive_among_gold_failure']['denominator'] == 2


def test_blank_templates_are_not_measured_zero_scores():
    dataset, _ = fixture_data()
    report, _ = module.evaluate(dataset, {r: module.template(dataset, r) for r in module.RUNS})
    for result in report['models'].values():
        assert result['status'] == 'not_run'
        assert result['mean_question_macro_f1'] is None
        assert result['questions']['result_class']['accuracy'] is None
        assert result['combined_trials']['false_success_among_predicted_success'] is None
    assert report['comparison']['proposed_gain_goal_0_05_met'] is None


def test_source_id_metadata_and_numeric_validation():
    dataset, submitted = fixture_data()
    bad = deepcopy(submitted['base_model'])
    bad['dataset_manifest_sha256'] = 'changed'
    with pytest.raises(ValueError, match='mismatch'):
        module.score_run(dataset, 'base_model', bad)
    bad = deepcopy(submitted['base_model'])
    bad['records'].append(bad['records'][0])
    with pytest.raises(ValueError, match='duplicate'):
        module.score_run(dataset, 'base_model', bad)
    bad = deepcopy(submitted['base_model'])
    bad['records'][0]['latency_sec'] = float('nan')
    with pytest.raises(ValueError, match='finite'):
        module.score_run(dataset, 'base_model', bad)
    submitted['sft_lora']['models']['grounded']['revision'] = 'another_base'
    report, _ = module.evaluate(dataset, submitted)
    assert not report['comparison']['before_after_same_base']
    assert report['comparison']['mean_macro_f1_after_minus_before'] is None


def test_repeated_source_aliases_and_safe_csv_output(tmp_path):
    dataset, submitted = fixture_data()
    for example in dataset['rows'].values():
        if example['source_trial_ids'] == [1]:
            example['source_trial_ids'].append(4)
    report, _ = module.evaluate(dataset, submitted)
    assert report['models']['base_model']['combined_trials']['source_trials'] == 4
    text = module.csv_text([{'quote': '=HYPERLINK("example")', 'accuracy': 1.0}])
    assert "'=HYPERLINK" in text
    module.write_new_files(tmp_path, {'table.csv': text})
    module.write_new_files(tmp_path, {'table.csv': text})
    with pytest.raises(ValueError, match='Refusing'):
        module.write_new_files(tmp_path, {'table.csv': 'changed'})


def test_duplicate_json_keys_are_invalid_not_silently_repaired():
    dataset, submitted = fixture_data()
    submitted['sft_lora']['records'][0]['response_text'] = '{"answer":"no","answer":"yes","quote":"span 1"}'
    result, _ = module.score_run(dataset, 'sft_lora', submitted['sft_lora'])
    assert result['response_status_counts']['invalid'] == 1
    assert result['questions']['plan_steps']['accuracy'] == pytest.approx(2 / 3)
