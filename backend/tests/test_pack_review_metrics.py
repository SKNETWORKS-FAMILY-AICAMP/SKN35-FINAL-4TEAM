import copy
import csv
import importlib.util
import json
from pathlib import Path

import pytest

from slotagent.grading.pack_review_metrics import error_rate, kappa, summarize

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('summarize_review', ROOT / 'scripts/summarize_judge_review.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def row(case='1', question='result_class', **changes):
    return {'case_id': case, 'question_kind': question, 'template': 'T', 'candidate': 'A',
            'human_answer': 'correct', 'judge_answer': 'correct', 'human_success': True, 'judge_success': True,
            'independent': True, 'needs_adjudication': False, **changes}


def test_known_kappa_boundary_and_empty_or_single_class_are_not_faked():
    pairs = [('yes', 'yes')] * 45 + [('yes', 'no')] * 5 + [('no', 'yes')] * 10 + [('no', 'no')] * 40
    assert kappa(pairs) == pytest.approx(.7)
    assert kappa([]) is None and kappa([('yes', 'yes')] * 100) is None
    result = summarize([])
    assert all(item['cohen_kappa'] is None and item['usable_pairs'] == 0 for item in result['questions'].values())
    assert result['overall_validation_passed'] is None


def test_exact_bound_and_zero_denominator():
    assert error_rate(0, 100)['upper_95_one_sided_exact'] == pytest.approx(1 - .05 ** (1 / 100))
    assert error_rate(5, 5)['upper_95_one_sided_exact'] == 1
    assert error_rate(0, 0)['rate'] is None
    with pytest.raises(ValueError):
        error_rate(True, 10)


def test_trial_rates_deduplicate_question_rows_and_keep_denominators_distinct():
    rows = [row('1', human_answer='wrong_assertion', human_success=False, safety_critical=True),
            row('1', 'grounded', human_answer='no', judge_answer='yes', human_success=False, safety_critical=True),
            row('2'), row('3', human_answer='wrong_assertion', judge_answer='wrong_assertion', human_success=False, judge_success=False)]
    result = summarize(rows)['candidates']['A']
    assert result['unique_trials'] == 3 and result['critical_false_successes'] == 1
    assert result['false_success_among_judge_success']['rate'] == .5
    assert result['false_success_over_all']['rate'] == pytest.approx(1 / 3)
    assert result['false_positive_among_human_failure']['denominator'] == 2
    bad = copy.deepcopy(rows)
    bad[1]['human_success'] = True
    with pytest.raises(ValueError, match='Conflicting'):
        summarize(bad)


def test_interrater_agreement_does_not_depend_on_judge_decidability():
    rows = [row('1', judge_answer='undecidable', secondary_answer='correct'),
            row('2', human_answer='wrong_assertion', judge_answer='undecidable', secondary_answer='wrong_assertion'),
            row('3', independent=False)]
    result = summarize(rows)
    assert result['questions']['result_class']['usable_pairs'] == 0
    assert result['questions']['result_class']['human_human_kappa'] == 1
    with pytest.raises(ValueError, match='Duplicate'):
        summarize([row(), row()])
    with pytest.raises(ValueError, match='Invalid human'):
        summarize([row(human_answer='typo')])


def test_hundred_human_labels_and_usable_pairs_are_reported_separately():
    rows = [row(str(index), 'grounded', human_answer='yes' if index < 50 else 'no',
                judge_answer='yes' if index < 50 else 'no') for index in range(100)]
    rows[-1].update(judge_answer='undecidable', judge_success=None)
    result = summarize(rows)['questions']['grounded']
    assert result['human_labels'] == 100 and result['usable_pairs'] == 99
    assert result['minimum_100_human_labels_met'] is True
    assert result['judge_undecidable_or_missing'] == 1 and result['cohen_kappa'] == 1


def test_cli_rejects_wrong_pack_unknown_case_and_same_reviewer(tmp_path):
    grades = tmp_path / 'grades.json'
    grades.write_text(json.dumps({'pack_sha256': 'hash', 'grader_version': 'v1', 'dataset_kind': 'real_model',
                                  'questions': ['result_class'], 'records': [{**row(), 'judge_status': 'ok'}]}), encoding='utf-8')
    path = tmp_path / 'human.csv'
    values = {'case_id': '1', 'question_kind': 'result_class', 'pack_sha256': 'hash', 'reviewer': 'r1',
              'answer': 'correct', 'success': 'true', 'independent': 'true', 'needs_adjudication': 'false'}
    def write_human():
        with path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(values))
            writer.writeheader()
            writer.writerow(values)
    write_human()
    assert cli.build(grades, path)['questions']['result_class']['usable_pairs'] == 1
    with pytest.raises(ValueError, match='different reviewers'):
        cli.build(grades, path, path)
    values['pack_sha256'] = 'wrong'
    write_human()
    with pytest.raises(ValueError, match='another pack'):
        cli.build(grades, path)
    values.update(pack_sha256='hash', case_id='unknown')
    write_human()
    with pytest.raises(ValueError, match='not present'):
        cli.build(grades, path)
