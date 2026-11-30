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
