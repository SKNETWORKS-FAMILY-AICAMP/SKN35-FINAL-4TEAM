"""Compare the pinned base and saved v2 adapter on frozen new diagnostics; never train."""

import argparse
import json
import shutil
import zipfile
from pathlib import Path

import run_judge_lora_train as core

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'
ADAPTER_SHA = '856f1f9b4e5d5581935c2bcbfb6bd1d541b6017e9d558b9942ea67eef12461e5'


def verify(root):
    manifest = json.loads((root / 'comparison_manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files_sha256'].items():
        if Path(name).name != name or core.digest(root / name) != expected:
            raise ValueError(f'Comparison bundle changed: {name}')
    rows = [json.loads(s) for s in (root / 'validation.jsonl').read_text(encoding='utf-8').splitlines()]
    if len(rows) != 54 or len({core.input_id(r) for r in rows}) != 54:
        raise ValueError('Expected 54 distinct frozen questions')
    return manifest, rows


def run(root, adapter, output):
    from peft import PeftModel

    manifest, rows = verify(root)
    if core.digest(adapter / 'adapter_model.safetensors') != ADAPTER_SHA:
        raise ValueError('Wrong saved v2 adapter')
    core.check_environment(manifest['model_manifest'])
    output.mkdir(parents=True, exist_ok=False)
    core.write_json(output / 'comparison_manifest.json', manifest)
    tokenizer = core.load_tokenizer(manifest['model_manifest'])
    model = core.load_base(manifest['model_manifest'])
    baseline = core.evaluate(model, tokenizer, rows, output, 'base')
    model = PeftModel.from_pretrained(model, str(adapter), is_trainable=False)
    tuned = core.evaluate(model, tokenizer, rows, output, 'saved_v2')
    core.write_json(output / 'report.json', {
        'completed': True, 'training_performed': False, 'test_evaluated': False,
        'validation_questions': len(rows), 'validation_traces': len(rows) // 3,
        'base': baseline, 'saved_v2': tuned, 'adapter_sha256': ADAPTER_SHA,
        'dataset_manifest_sha256': manifest['dataset_manifest_sha256'],
        'limitation': 'Fresh rule-constructed synthetic diagnostic, not independent human gold. No v3 model trained.'})
    archive = output.with_name(output.name + '_backup.zip')
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as stream:
        for p in sorted(output.rglob('*')):
            if p.is_file():
                stream.write(p, str(p.relative_to(output)))
    print(json.dumps({'backup': str(archive), 'bytes': archive.stat().st_size,
                      'sha256': core.digest(archive)}), flush=True)


def package():
    folder = DATA / 'runpod_boundary_comparison'
    folder.mkdir(exist_ok=False)
    source = DATA / 'sft_v3_boundary_release'
    files = {'validation.jsonl': source / 'validation.jsonl',
             'run_compare.py': ROOT / 'scripts/compare_judge_boundary_v3.py',
             'run_judge_lora_train.py': ROOT / 'scripts/run_judge_lora_train.py',
             'run_judge_lora_smoke.py': ROOT / 'scripts/run_judge_lora_smoke.py',
             'requirements.txt': DATA / 'runpod_train_v2/requirements.txt'}
    for name, path in files.items():
        shutil.copyfile(path, folder / name)
    manifest = {'dataset_manifest_sha256': core.digest(source / 'manifest.json'),
                'model_manifest': json.loads((DATA / 'runpod_train_v2/bundle_manifest.json').read_text(encoding='utf-8')),
                'adapter_sha256': ADAPTER_SHA,
                'files_sha256': {n: core.digest(folder / n) for n in files}}
    core.write_json(folder / 'comparison_manifest.json', manifest)
    verify(folder)
    archive = DATA / 'runpod_boundary_comparison.zip'
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as stream:
        for p in sorted(folder.iterdir()):
            stream.write(p, 'runpod_boundary_comparison/' + p.name)
    print(json.dumps({'zip': str(archive), 'bytes': archive.stat().st_size, 'sha256': core.digest(archive)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', action='store_true')
    parser.add_argument('--adapter', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.package:
        package()
    elif args.adapter and args.output:
        run(Path(__file__).resolve().parent, args.adapter, args.output)
    else:
        parser.error('Use --package locally or --adapter and --output on the GPU.')
