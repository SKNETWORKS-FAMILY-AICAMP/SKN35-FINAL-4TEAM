"""Package audited v3 boundaries with the existing answer-accuracy training runner."""

import csv
import json
import shutil
import zipfile
from pathlib import Path

from run_judge_lora_train import digest, validate_bundle
from run_judge_lora_train_v2 import SELECTION_RULE, SETTINGS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'


def build():
    release = DATA / 'sft_v3_boundary_release'
    audit = DATA / 'qwen_tokenizer_check_v3'
    source = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    checked = json.loads((audit / 'report.json').read_text(encoding='utf-8'))
    original = json.loads((DATA / 'runpod_train_v2/bundle_manifest.json').read_text(encoding='utf-8'))
    if digest(release / 'manifest.json') != checked['dataset_manifest_sha256']:
        raise ValueError('Dataset differs from the v3 mask audit')
    for name, expected in source['file_sha256'].items():
        if digest(release / name) != expected:
            raise ValueError(f'Frozen v3 changed: {name}')
    index = json.loads((release / 'example_index.json').read_text(encoding='utf-8'))
    groups = {s: {i['group_id'] for i in index if i['split'] == s and 'group_id' in i}
              for s in ('train', 'validation')}
    if groups['train'] & groups['validation']:
        raise ValueError('Scenario groups overlap')
    with (audit / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as f:
        lengths = list(csv.DictReader(f))
    if any(int(r['total_tokens']) > SETTINGS['max_length'] for r in lengths):
        raise ValueError('Example exceeds the fixed context limit')
    splits = ('train', 'validation', 'test')
    examples = {s: [{k: int(r[k]) if k in ('line', 'total_tokens', 'prompt_tokens', 'supervised_tokens') else r[k]
                    for k in ('line', 'example_id', 'question_kind', 'total_tokens', 'prompt_tokens', 'supervised_tokens')}
                   for r in lengths if r['split'] == s] for s in splits}
    folder = DATA / 'runpod_train_v3'
    folder.mkdir(exist_ok=False)
    files = {'run_train.py': ROOT / 'scripts/run_judge_lora_train_v2.py',
             'run_judge_lora_train.py': ROOT / 'scripts/run_judge_lora_train.py',
             'run_judge_lora_smoke.py': ROOT / 'scripts/run_judge_lora_smoke.py',
             'training_chat_template.jinja': audit / 'training_chat_template.jinja',
             'requirements.txt': DATA / 'runpod_train_v2/requirements.txt',
             **{n: release / n for n in ('train.jsonl', 'validation.jsonl', 'test.jsonl',
                                         'example_index.json', 'label_audit.json', 'scenarios.json')}}
    for name, path in files.items():
        shutil.copyfile(path, folder / name)
    instructions = '''RunPod v3: fixed base model + fresh LoRA (not resumed from v2).
cd /workspace
python -m zipfile -e runpod_train_v3.zip .
cd /workspace/runpod_train_v3
python run_train.py check
python -m pip install -r requirements.txt
export HF_HOME=/workspace/hf-cache HF_DATASETS_CACHE=/workspace/datasets-cache HF_HUB_DISABLE_TELEMETRY=1
python -u run_train.py train --run-dir /workspace/judge_runs/v3_first
python run_train.py backup --run-dir /workspace/judge_runs/v3_first

339 training / same54 development validation / test48 NOT run.
Same v2 hyperparameters; three epochs, answer-accuracy selection, earliest tie.
Scenario groups disjoint, task families shared; synthetic diagnostics, not held human gold.
Compare saved v2 result35/54 base and36/54 adapter by exact validation input identities.
Download full backup, verify SHA256, then Stop Pod; stopped storage still costs money.
'''
    (folder / 'RUN.txt').write_text(instructions, encoding='utf-8', newline='\n')
    names = [*files, 'RUN.txt']
    manifest = {**{k: original[k] for k in ('model_id', 'revision', 'lora', 'package_versions', 'tokenizer_files_sha256')},
                'version': 'sft-v3-boundary-candidate', 'settings': SETTINGS, 'selection_rule': SELECTION_RULE,
                'counts': {s: source['counts'][s] for s in splits}, 'examples': examples,
                'source_manifest_sha256': digest(release / 'manifest.json'), 'independent_held': False,
                'split_policy': source['split_policy'],
                'files_sha256': {n: digest(folder / n) for n in names}}
    (folder / 'bundle_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    validate_bundle(folder, include_test=True, settings=SETTINGS)
    archive = DATA / 'runpod_train_v3.zip'
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.iterdir()):
            z.write(p, 'runpod_train_v3/' + p.name)
    print(json.dumps({'zip': str(archive), 'bytes': archive.stat().st_size,
                      'sha256': digest(archive), 'counts': manifest['counts']}))


if __name__ == '__main__':
    build()
