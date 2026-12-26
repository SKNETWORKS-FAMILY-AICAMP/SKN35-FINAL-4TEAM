"""Evaluate base and the selected v6/v7 adapter on synthetic_test.jsonl (held test types). Never used for selection."""
import argparse
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--split', default='synthetic_test', choices=('synthetic_test', 'human_test'))
    parser.add_argument('--skip-base', action='store_true', help='evaluate only the adapter (saves GPU time)')
    args = parser.parse_args()
    sys.path.insert(0, str(args.bundle))
    import run_judge_lora_train as core
    try:
        from run_judge_lora_train_v6 import SETTINGS
    except ModuleNotFoundError:  # inside the bundle the v6 recipe is named run_train.py
        from run_train import SETTINGS
    manifest, _ = core.validate_bundle(args.bundle, include_test=True, settings=SETTINGS)
    core.check_environment(manifest)
    report = json.loads((args.run_dir / 'report.json').read_text(encoding='utf-8'))
    if not report['training_completed'] or core.digest(args.run_dir / 'adapter/adapter_model.safetensors') != report['adapter_sha256']:
        raise ValueError('A completed, unchanged selected adapter is required')
    rows = [json.loads(x) for x in (args.bundle / f'{args.split}.jsonl').read_text(encoding='utf-8').splitlines()]
    if len(rows) != manifest['extra_eval_files'][f'{args.split}.jsonl']:
        raise ValueError('Evaluation file count changed')
    destination = args.run_dir / args.split
    destination.mkdir(exist_ok=False)
    from peft import PeftModel
    tokenizer = core.load_tokenizer(manifest)
    base = core.load_base(manifest)
    baseline = None if args.skip_base else core.evaluate(base, tokenizer, rows, destination, f'base_{args.split}')
    model = PeftModel.from_pretrained(base, args.run_dir / 'adapter', is_trainable=False)
    tuned = core.evaluate(model, tokenizer, rows, destination, f'lora_{args.split}')
    core.write_json(destination / 'report.json', {'base': baseline, 'lora': tuned, 'rows': len(rows),
                                                  'warning': 'Do not reselect checkpoints or tune from these results.'})
    print(json.dumps({'base': baseline, 'lora': tuned}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
