"""Check data isolation, scoring, resume identity and backups without paid GPU work."""

import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
SPEC = importlib.util.spec_from_file_location('judge_train_tested', ROOT / 'scripts/run_judge_lora_train.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
BUNDLE = ROOT / 'docs/evaluation/judge_sft_labels_1208/runpod_train'


def example(question, answer, **extra):
    return {'messages': [{'role': 'system', 'content': 'rule'},
                         {'role': 'user', 'content': json.dumps({'question': question})},
                         {'role': 'assistant', 'content': json.dumps({'answer': answer, 'quote': 'evidence', **extra})}]}


def test_full_bundle_integrity_and_split_isolation(tmp_path):
    manifest, splits = module.validate_bundle(BUNDLE)
    assert {k: len(v) for k, v in splits.items()} == {'train': 198, 'validation': 39}
    assert 'test' not in splits
    assert manifest['settings']['gradient_accumulation_steps'] == 8
    assert manifest['settings']['warmup_steps'] == 0.03
    _, all_splits = module.validate_bundle(BUNDLE, include_test=True)
    assert len(all_splits['test']) == 48
    with zipfile.ZipFile(BUNDLE.with_suffix('.zip')) as archive:
        archive.extractall(tmp_path)
    copy = tmp_path / 'runpod_train'
    (copy / 'validation.jsonl').write_text('changed', encoding='utf-8')
    with pytest.raises(ValueError, match='Bundle file changed'):
        module.validate_bundle(copy)


def test_metrics_count_invalid_json_as_wrong_and_do_not_score_quotes():
    examples = [example('grounded', 'yes'), example('grounded', 'no'),
                example('result_class', 'wrong_assertion', result_class='wrong_assertion',
                        first_fail_type='order', judge_status='ok')]
    texts = ['{"answer":"yes","quote":"different evidence"}', 'invalid',
             '{"answer":"wrong_assertion","quote":"q","result_class":"wrong_assertion",'
             '"first_fail_type":"final_answer","judge_status":"ok"}']
    metrics, records = module.score_predictions(examples, texts)
    assert metrics['by_question']['grounded']['answer_accuracy'] == 0.5
    assert metrics['by_question']['grounded']['format_valid_count'] == 1
    assert metrics['by_question']['result_class']['answer_accuracy'] == 1
    assert metrics['by_question']['result_class']['first_fail_accuracy'] == 0
    assert metrics['by_question']['result_class']['label_exact_accuracy_excluding_quote'] == 0
    assert not metrics['quote_correctness_measured']
    assert records[0]['label_exact']
    with pytest.raises(ValueError, match='count'):
        module.score_predictions(examples, [])


def test_resume_rejects_wrong_recipe_external_or_incomplete_checkpoint(tmp_path):
    output = tmp_path / 'run'
    assert module.check_resume(BUNDLE, output, None) is None
    with pytest.raises(FileExistsError):
        module.check_resume(BUNDLE, output, None)
    checkpoint = output / 'trainer/checkpoint-25'
    checkpoint.mkdir(parents=True)
    with pytest.raises(ValueError, match='Incomplete'):
        module.check_resume(BUNDLE, output, checkpoint)
    for name in ('trainer_state.json', 'optimizer.pt', 'scheduler.pt', 'rng_state.pth', 'adapter_model.safetensors'):
        (checkpoint / name).write_text('fixture', encoding='utf-8')
    module.write_json(output / 'base_validation_metrics.json', {})
    assert module.check_resume(BUNDLE, output, checkpoint) == str(checkpoint.resolve())
    with pytest.raises(ValueError, match='belong'):
        module.check_resume(BUNDLE, output, tmp_path / 'external')
    value = json.loads((output / 'run_identity.json').read_text(encoding='utf-8'))
    value['bundle_manifest_sha256'] = 'changed'
    module.write_json(output / 'run_identity.json', value)
    with pytest.raises(ValueError, match='changed'):
        module.check_resume(BUNDLE, output, checkpoint)


def test_backup_preserves_checkpoint_and_refuses_overwrite(tmp_path):
    output = tmp_path / 'run'
    output.mkdir()
    module.write_json(output / 'run_identity.json', {})
    (output / 'optimizer.pt').write_bytes(b'state')
    result = module.backup(output)
    with zipfile.ZipFile(result['archive']) as archive:
        assert archive.testzip() is None
        assert archive.read('run/optimizer.pt') == b'state'
    with pytest.raises(FileExistsError):
        module.backup(output)
