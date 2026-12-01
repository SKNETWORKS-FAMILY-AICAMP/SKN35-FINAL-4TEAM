import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('review_originals', ROOT / 'scripts/review_pilot_originals.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def test_missing_spans_are_not_reconstructed_and_scripts_are_not_executed(tmp_path):
    path = tmp_path / 'originals.zip'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('result_pilot_server.json', json.dumps({'model': 'test', 'trials': [
            {'code': 'RETRY_TRANSIENT_READ-001', 'label': 'A', 'tools': 'list_issues'}]}))
        archive.writestr('do_not_execute.py', "raise RuntimeError('must never run')")
    result = review.inspect_archive(path)
    assert result['runs'][0]['spans_available'] is False
    assert result['retry_evidence'][0]['query_calls_observed'] is None
    assert result['scripts_executed'] is False and result['historical_grades_changed'] is False


def test_python_repr_arguments_parse_without_eval_and_unsafe_paths_are_rejected(tmp_path):
    assert review.decode("{'repo':'acme/ops'}") == {'repo': 'acme/ops'}
    with pytest.raises((ValueError, SyntaxError)):
        review.decode("__import__('os').getcwd()")
    path = tmp_path / 'unsafe.zip'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('../outside.py', 'unused')
    with pytest.raises(ValueError, match='Unsafe evidence path'):
        review.inspect_archive(path)


def test_cost_summary_preserves_rates_counts_and_separates_missing_time(tmp_path):
    path = tmp_path / 'costs.zip'
    data = {'model': 'test', 'price_assumed': {'in_per_1k_krw': 0.5, 'out_per_1k_krw': 2},
            'elapsed_sec': 10, 'engine_cost_krw': '1.2', 'trials': [
                {'code': 'TASK-001', 'label': 'A', 'in': '1000', 'out': '100'},
                {'code': 'TASK-001', 'label': 'B', 'in': 1000, 'out': 0}]}
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('result_cost.json', json.dumps(data))
    report = review.summarize_costs(path)
    run = report['runs'][0]
    assert run['calculated_krw'] == 1.2 and run['engine_cost_matches'] is True
    assert run['mean_krw_per_trial'] == 0.6 and run['summed_trial_sec'] is None
    assert report['total_trials'] == 2 and report['actual_billing_verified'] is False
    assert [p['trials_per_model'] for p in report['scale_proposals']] == [70, 210]


@pytest.mark.parametrize('bad', [-1, 'nan', True, 1.5])
def test_cost_summary_rejects_invalid_tokens(tmp_path, bad):
    path = tmp_path / 'costs.zip'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('result_cost.json', json.dumps({'model': 'test', 'trials': [
            {'code': 'TASK-001', 'label': 'A', 'in': bad, 'out': 0}],
            'price_assumed': {'in_per_1k_krw': 1, 'out_per_1k_krw': 4}, 'elapsed_sec': 1}))
    with pytest.raises(ValueError, match='token counts'):
        review.summarize_costs(path)
