"""Package CPU-audited v4 data with result-accuracy checkpoint selection."""
import csv
import json
import math
import shutil
import zipfile

from prepare_judge_sft_v2 import DATA, ROOT
from run_judge_lora_train import digest, validate_bundle
from run_judge_lora_train_v4 import SELECTION_RULE, SETTINGS


def build(version='v4'):
    if version not in ('v4', 'v5'):
        raise ValueError('Unsupported release')
    release = DATA / f'sft_{version}_boundary_release'
    audit = DATA / f'qwen_tokenizer_check_{version}'
    source = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    checked = json.loads((audit / 'report.json').read_text(encoding='utf-8'))
    original = json.loads((DATA / 'runpod_train_v3/bundle_manifest.json').read_text(encoding='utf-8'))
    if digest(release / 'manifest.json') != checked['dataset_manifest_sha256']:
        raise ValueError(f'Mask audit does not match {version} data')
    for name, expected in source['file_sha256'].items():
        if digest(release / name) != expected:
            raise ValueError('Frozen data changed: ' + name)
    if not checked['mask_checks']['trainer_labels_match_assistant_mask']:
        raise ValueError('Actual trainer mask check required')
    with (audit / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if any(int(r['total_tokens']) > SETTINGS['max_length'] for r in rows):
        raise ValueError('Input exceeds fixed max_length; never truncate implicitly')
    folder = DATA / f'runpod_train_{version}'
    folder.mkdir(exist_ok=False)
    files = {'run_train.py': ROOT / f'scripts/run_judge_lora_train_{version}.py',
             'run_judge_lora_train_v2.py': ROOT / 'scripts/run_judge_lora_train_v2.py',
             'run_judge_lora_train.py': ROOT / 'scripts/run_judge_lora_train.py',
             'run_judge_lora_smoke.py': ROOT / 'scripts/run_judge_lora_smoke.py',
             'training_chat_template.jinja': audit / 'training_chat_template.jinja',
             'requirements.txt': DATA / 'runpod_train_v3/requirements.txt',
             **{n: release / n for n in ('train.jsonl', 'validation.jsonl', 'test.jsonl', 'example_index.json',
                                         'label_audit.json', 'evidence_revision_audit.json', 'scenarios.json', 'na_omissions.json')}}
    if version == 'v5':
        files['run_judge_lora_train_v4.py'] = ROOT / 'scripts/run_judge_lora_train_v4.py'
    for name, path in files.items():
        shutil.copyfile(path, folder / name)
    instructions = '''RunPod v4 preparation only. GPU training has NOT been started.
Same pinned Qwen base/revision, FRESH LoRA; do not continue the v3 adapter.
Official PyTorch container + one A40. 50GB container and50GB /workspace volume.
cd /workspace
python -m zipfile -e runpod_train_v4.zip .
python -m venv --system-site-packages /opt/judge_venv_v4
PY=/opt/judge_venv_v4/bin/python
$PY -m pip install -r /workspace/runpod_train_v4/requirements.txt
export HF_HOME=/workspace/hf-cache HF_DATASETS_CACHE=/workspace/datasets-cache HF_HUB_DISABLE_TELEMETRY=1
cd /workspace/runpod_train_v4
$PY run_train.py check
$PY -u run_train.py train --run-dir /workspace/judge_runs/v4_first
$PY run_train.py backup --run-dir /workspace/judge_runs/v4_first

603 train questions /142 development validation questions /48 OLD diagnostic test questions.
Training excludes all40 protected real evaluation records, including diagnostic24.
Empty final answers have plan/result supervision only; grounded N/A has NO target.
Validation50 result questions are the PRIMARY checkpoint selection metric; earliest tie.
Plan50/grounded42 and answer/stage/format metrics are also recorded; all142 are generated.
Same3 epochs, LR1e-4, r16/alpha32, BF16, batch1/accum8, no packing, max_length5120.
Expected optimizer updates228. No old48/real39 test runs automatically.
The real39 have been analyzed: any later use is a regression check, not fresh held performance.
Synthetic validation shares families/rule author, not independent human gold.
After training inspect report and result_class errors, download full backup, verify SHA256,
then Stop Pod. Stopped volumes still incur storage fees. No deployment is authorized by this file.
'''
    if version == 'v5':
        val_counts = {q: sum(counts.values()) for q, counts in source['label_counts']['validation'].items()}
        steps = math.ceil(source['counts']['train'] / SETTINGS['gradient_accumulation_steps']) * SETTINGS['num_train_epochs']
        instructions = (instructions.replace('v4', 'v5').replace('v3 adapter', 'v4 adapter')
                        .replace('603 train questions /142', f"{source['counts']['train']} train questions /{source['counts']['validation']}")
                        .replace('Validation50 result', f"Validation{val_counts['result_class']} result")
                        .replace('Plan50/grounded42', f"Plan{val_counts['plan_steps']}/grounded{val_counts['grounded']}")
                        .replace('all142', f"all{source['counts']['validation']}").replace('updates228', f'updates{steps}'))
        instructions += '\nV5 adds null/partial-report/followup contrasts and independently recomputed calculations.\nValidation remains synthetic development; grounded and stage metrics must be inspected alongside result accuracy.\n'
    (folder / 'RUN.txt').write_text(instructions, encoding='utf-8', newline='\n')
    splits = ('train', 'validation', 'test')
    examples = {s: [{k: int(r[k]) if k in ('line', 'total_tokens', 'prompt_tokens', 'supervised_tokens') else r[k]
                    for k in ('line', 'example_id', 'question_kind', 'total_tokens', 'prompt_tokens', 'supervised_tokens')}
                   for r in rows if r['split'] == s] for s in splits}
    manifest = {**{k: original[k] for k in ('model_id', 'revision', 'lora', 'package_versions', 'tokenizer_files_sha256')},
                'version': f'sft-{version}-boundary-candidate', 'settings': SETTINGS, 'selection_rule': SELECTION_RULE,
                'counts': {s: source['counts'][s] for s in splits}, 'examples': examples,
                'source_manifest_sha256': digest(release / 'manifest.json'), 'independent_held': False,
                'split_policy': source['split_policy'], 'real39_test_included': False,
                'files_sha256': {name: digest(folder / name) for name in [*files, 'RUN.txt']}}
    (folder / 'bundle_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    validate_bundle(folder, include_test=True, settings=SETTINGS)
    archive = DATA / f'runpod_train_{version}.zip'
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.iterdir()):
            z.write(p, f'runpod_train_{version}/' + p.name)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError('Archive CRC failure')
    report = {'zip': str(archive), 'bytes': archive.stat().st_size, 'sha256': digest(archive),
              'counts': manifest['counts'], 'selection_rule': SELECTION_RULE, 'gpu_started': False,
              'cpu_mask_check': checked['mask_checks'], 'lengths': checked['lengths']}
    (DATA / f'runpod_train_{version}_local_check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ('cpu_mask_check', 'lengths')}, ensure_ascii=False))
    return report


if __name__ == '__main__':
    build()
