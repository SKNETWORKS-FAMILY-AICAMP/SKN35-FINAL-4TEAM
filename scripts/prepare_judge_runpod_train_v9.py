"""LAST planned judge LoRA training (decided 2026-12-27). Package CPU-audited v9 data (held main-run traces) for RunPod. Preparation only: no pod, no GPU, no billing.

v9 reuses the v6 recipe file unchanged (v4/v5 selection, max_length 10240) as run_train.py.

Release and audit live under tmp/ because they contain held traces; the bundle is written there too.
"""
import argparse
import csv
import json
import math
import shutil
import zipfile
from pathlib import Path

from prepare_judge_sft_v2 import DATA, ROOT
from run_judge_lora_train import digest, validate_bundle
from run_judge_lora_train_v6 import SELECTION_RULE, SETTINGS

RELEASE = ROOT / 'tmp/judge_v9_release'
AUDIT = ROOT / 'tmp/judge_v9_tokenizer_check'
OUT = ROOT / 'tmp/judge_v9_runpod'


def build(release=RELEASE, audit=AUDIT, out=OUT):
    source = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    checked = json.loads((audit / 'report.json').read_text(encoding='utf-8'))
    original = json.loads((DATA / 'runpod_train_v3/bundle_manifest.json').read_text(encoding='utf-8'))
    if digest(release / 'manifest.json') != checked['dataset_manifest_sha256']:
        raise ValueError('Mask audit does not match v9 data')
    for name, expected in source['file_sha256'].items():
        if digest(release / name) != expected:
            raise ValueError('Frozen data changed: ' + name)
    if not checked['mask_checks']['trainer_labels_match_assistant_mask'] or checked['mask_checks']['truncation_applied']:
        raise ValueError('Actual trainer mask check required')
    with (audit / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if any(int(r['total_tokens']) > SETTINGS['max_length'] for r in rows):
        raise ValueError('Input exceeds fixed max_length; never truncate implicitly')
    folder = out / 'runpod_train_v9'
    folder.mkdir(parents=True, exist_ok=False)
    files = {'run_train.py': ROOT / 'scripts/run_judge_lora_train_v6.py',
             'run_judge_lora_train_v4.py': ROOT / 'scripts/run_judge_lora_train_v4.py',
             'run_judge_lora_train_v2.py': ROOT / 'scripts/run_judge_lora_train_v2.py',
             'run_judge_lora_train.py': ROOT / 'scripts/run_judge_lora_train.py',
             'run_judge_lora_smoke.py': ROOT / 'scripts/run_judge_lora_smoke.py',
             'training_chat_template.jinja': audit / 'training_chat_template.jinja',
             'requirements.txt': DATA / 'runpod_train_v3/requirements.txt',
             **{n: release / n for n in ('train.jsonl', 'validation.jsonl', 'test.jsonl', 'synthetic_test.jsonl',
                                         'human_test.jsonl', 'example_index.json', 'input_contract.json',
                                         'perturbation_audit.json')}}
    for name, path in files.items():
        shutil.copyfile(path, folder / name)
    steps = math.ceil(source['counts']['train'] / SETTINGS['gradient_accumulation_steps']) * SETTINGS['num_train_epochs']
    val_result = source['label_counts']['validation']
    instructions = f'''RunPod v9 preparation only. GPU training has NOT been started.
Same pinned Qwen base/revision, FRESH LoRA; do not continue the v5, v6, v7 or v9 adapter.
Official PyTorch container + one A40. 50GB container and 50GB /workspace volume.
This bundle contains HELD main-run traces (pack 9, experiments 21/23). Delete the pod volume copy after the backup is verified.
cd /workspace
python -m zipfile -e runpod_train_v9.zip .
python -m venv --system-site-packages /opt/judge_venv_v9
PY=/opt/judge_venv_v9/bin/python
$PY -m pip install -r /workspace/runpod_train_v9/requirements.txt
export HF_HOME=/workspace/hf-cache HF_DATASETS_CACHE=/workspace/datasets-cache HF_HUB_DISABLE_TELEMETRY=1
cd /workspace/runpod_train_v9
$PY run_train.py check
# Smoke first: max_length is now {SETTINGS['max_length']} (v5 was 5120). Confirm GPU memory on the longest train rows before the full run.
$PY -u run_train.py train --run-dir /workspace/judge_runs/v9_first
$PY run_train.py backup --run-dir /workspace/judge_runs/v9_first

{source['counts']['train']} train rows / {source['counts']['validation']} validation rows / 48 OLD diagnostic test rows (byte-identical to v5).
Validation result_class labels: {json.dumps(val_result, ensure_ascii=False)}. Checkpoint selection = generated validation result_class accuracy, earliest tie
(v5 validation rows, v6 main-run rows, v7 and v9 additions together; report the groups separately when inspecting).
v6/v7 result_class rows and v9 forbidden pairs with a same-format original give pack conditions (specs only, never rule results). v5 rows and v9 approval/plan rows keep the v5 input.
Test types (6 of 12 plus 2 v7 extra templates) never appear in train/validation. synthetic_test.jsonl ({source['counts']['synthetic_test']} rows) and human_test.jsonl
({source['counts']['human_test']} rows) are NOT used by train/check/test; they need a separate evaluation run.
Same 3 epochs, LR 1e-4, r16/alpha32, BF16, batch1/accum8, no packing, max_length {SETTINGS['max_length']}. Expected optimizer updates {steps}.
Acceptance criteria: same as v6 (fixed 2026-12-25, docs/evaluation/eng_evaluation.md "판정기 v6 설계 결정").
After training inspect report and result_class errors, download full backup, verify SHA256,
then Stop Pod. Stopped volumes still incur storage fees. No deployment is authorized by this file.
'''
    (folder / 'RUN.txt').write_text(instructions, encoding='utf-8', newline='\n')
    splits = ('train', 'validation', 'test')
    examples = {s: [{k: int(r[k]) if k in ('line', 'total_tokens', 'prompt_tokens', 'supervised_tokens') else r[k]
                    for k in ('line', 'example_id', 'question_kind', 'total_tokens', 'prompt_tokens', 'supervised_tokens')}
                   for r in rows if r['split'] == s] for s in splits}
    manifest = {**{k: original[k] for k in ('model_id', 'revision', 'lora', 'package_versions', 'tokenizer_files_sha256')},
                'version': 'sft-v9-candidate', 'settings': SETTINGS, 'selection_rule': SELECTION_RULE,
                'counts': {s: source['counts'][s] for s in splits}, 'examples': examples,
                'extra_eval_files': {'synthetic_test.jsonl': source['counts']['synthetic_test'],
                                     'human_test.jsonl': source['counts']['human_test']},
                'source_manifest_sha256': digest(release / 'manifest.json'), 'independent_held': False,
                'contains_held_traces': True, 'split_policy': source['split_policy'], 'real39_test_included': False,
                'files_sha256': {name: digest(folder / name) for name in [*files, 'RUN.txt']}}
    (folder / 'bundle_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    validate_bundle(folder, include_test=True, settings=SETTINGS)
    archive = out / 'runpod_train_v9.zip'
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.iterdir()):
            z.write(p, 'runpod_train_v9/' + p.name)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError('Archive CRC failure')
    report = {'zip': str(archive.relative_to(ROOT)), 'bytes': archive.stat().st_size, 'sha256': digest(archive),
              'counts': manifest['counts'], 'extra_eval_files': manifest['extra_eval_files'], 'selection_rule': SELECTION_RULE,
              'max_length': SETTINGS['max_length'], 'expected_updates': steps, 'gpu_started': False,
              'cpu_mask_check': checked['mask_checks'], 'lengths': checked['lengths'], 'audit_versions': checked['versions']}
    (out / 'runpod_train_v9_local_check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ('cpu_mask_check', 'lengths', 'audit_versions')}, ensure_ascii=False))
    return report


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(OUT))
    build(out=Path(ap.parse_args().out))
