"""Reject mask leakage and empty supervision without needing the tokenizer/GPU dependencies."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/check_judge_tokenizer.py'
SPEC = importlib.util.spec_from_file_location('check_judge_tokenizer', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_correct_assistant_only_labels():
    module.verify_labels([1, 2, 3, 4], [-100, -100, 3, 4], [0, 0, 1, 1], [1, 2])


@pytest.mark.parametrize(('labels', 'mask', 'prefix', 'error'), [
    ([1, -100, 3, 4], [0, 0, 1, 1], [1, 2], 'differ from'),
    ([-100, 2, 3, 4], [0, 1, 1, 1], [1, 2], 'leaked'),
    ([-100] * 4, [0] * 4, [1, 2], 'No supervised'),
    ([-100, -100, 3, 4], [0, 0, 1, 1], [1, 9], 'not a token prefix'),
])
def test_invalid_mask_rejected(labels, mask, prefix, error):
    with pytest.raises(ValueError, match=error):
        module.verify_labels([1, 2, 3, 4], labels, mask, prefix)


def test_nearest_rank_p95_and_even_median():
    rows = [{'total_tokens': n, 'prompt_tokens': n - 2, 'supervised_tokens': 2} for n in [10, 20, 30, 40]]
    result = module.length_summary(rows)
    assert result['median'] == 25
    assert result['p95_nearest_rank'] == 40
    assert result['max_prompt_tokens'] == 38
