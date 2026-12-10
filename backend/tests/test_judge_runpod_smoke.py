"""Bundle tampering and generated-output contract checks, without GPU downloads."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/run_judge_lora_smoke.py'
SPEC = importlib.util.spec_from_file_location('run_judge_lora_smoke', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_generated_output_contract():
    assert module.check_output('{"answer":"yes","quote":"span 1"}', 'grounded')
    assert not module.check_output('```json\n{}\n```', 'grounded')
    assert not module.check_output('{"answer":"correct","quote":"span 1"}', 'grounded')
    value = {'answer': 'wrong_assertion', 'result_class': 'wrong_assertion',
             'first_fail_type': 'final_answer', 'judge_status': 'ok', 'quote': 'span 1'}
    assert module.check_output(json.dumps(value), 'result_class')
    value['first_fail_type'] = None
    assert not module.check_output(json.dumps(value), 'result_class')


def test_bundle_training_identity_and_tamper_detection(tmp_path):
    example = {'messages': [{'role': 'system', 'content': 'rule'}, {'role': 'user', 'content': 'task'},
                            {'role': 'assistant', 'content': '{"answer":"yes","quote":"span 1"}'}]}
    file = tmp_path / 'smoke_train.jsonl'
    file.write_text((json.dumps(example) + '\n') * 8, encoding='utf-8')
    identity = hashlib.sha256(json.dumps(example['messages'][:2], ensure_ascii=False,
                                         sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    manifest = {'files_sha256': {file.name: module.digest(file)},
                'selection': [{'split': 'train', 'example_id': identity}] * 8}
    (tmp_path / 'bundle_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    assert len(module.validate_bundle(tmp_path)[1]) == 8
    manifest['selection'][0]['split'] = 'test'
    (tmp_path / 'bundle_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match='Non-training'):
        module.validate_bundle(tmp_path)
    file.write_text('tampered', encoding='utf-8')
    with pytest.raises(ValueError, match='file changed'):
        module.validate_bundle(tmp_path)
