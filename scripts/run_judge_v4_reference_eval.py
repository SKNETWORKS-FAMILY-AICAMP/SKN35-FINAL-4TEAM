"""Compare selected v4 with frozen, previously generated base/v3 reference outputs."""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from run_judge_reference_eval import digest, infer, load_release, read, score, write

GENERATION = {'do_sample': False, 'max_new_tokens': 512, 'seed': 42, 'context_budget': 8192}
V4_ADAPTER = 'ed7259f536b9d599a04ff1846490c6fe9af3487e4002affb1509c753e71dc90c'


def check_prior(dataset, prior, core):
    manifest, requests, targets = load_release(dataset)
    identity = read(prior / 'run_identity.json')
    assert identity['release_manifest_sha256'] == digest(dataset / 'manifest.json')
    assert identity['adapter_sha256'] == manifest['fixed_v3_adapter_sha256']
    assert (identity['model_id'], identity['revision']) == (manifest['fixed_model_id'], manifest['fixed_model_revision'])
    assert identity['generation'] == GENERATION
    for name in ('base', 'v3'):
        raw = [json.loads(line) for line in (prior / f'{name}_raw.jsonl').read_text(encoding='utf-8').splitlines()]
        metrics, records = score(core, requests, targets, raw)
        assert metrics == read(prior / f'{name}_metrics.json'), f'{name} saved metrics changed'
        assert records == read(prior / f'{name}_predictions.json'), f'{name} saved predictions changed'
    return manifest, requests, targets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dataset', 'prior', 'bundle'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--training-run', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--candidate', choices=('v4', 'v5'), default='v4')
    parser.add_argument('--v4-prior', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.bundle))
    import run_judge_lora_train as core
    manifest, requests, targets = check_prior(args.dataset, args.prior, core)
    prior_models = {'base': args.prior, 'v3': args.prior}
    if args.candidate == 'v5':
        if args.v4_prior is None:
            parser.error('--v4-prior is required for v5')
        v4_identity = read(args.v4_prior / 'run_identity.json')
        assert v4_identity['release_manifest_sha256'] == digest(args.dataset / 'manifest.json')
        assert v4_identity['v4_adapter_sha256'] == V4_ADAPTER
        assert v4_identity['generation'] == GENERATION
        assert (v4_identity['model_id'], v4_identity['revision']) == (manifest['fixed_model_id'], manifest['fixed_model_revision'])
        previous = [json.loads(line) for line in (args.v4_prior / 'v4_raw.jsonl').read_text(encoding='utf-8').splitlines()]
        v4_metrics, v4_records = score(core, requests, targets, previous)
        assert v4_metrics == read(args.v4_prior / 'v4_metrics.json')
        assert v4_records == read(args.v4_prior / 'v4_predictions.json')
        prior_models['v4'] = args.v4_prior
    if args.self_test:
        print('Frozen101 IDs, prior identities and all base/v3 scores reproduced.')
        return
    if args.training_run is None or args.output is None:
        parser.error('--training-run and --output are required')
    report = read(args.training_run / 'report.json')
    identity = read(args.training_run / 'run_identity.json')
    model_manifest = read(args.bundle / 'bundle_manifest.json')
    assert report['training_completed'] and report['reload_outputs_identical']
    assert report['selection_metric'] == 'eval_result_accuracy'
    assert identity['bundle_manifest_sha256'] == digest(args.bundle / 'bundle_manifest.json')
    assert digest(args.training_run / 'adapter/adapter_model.safetensors') == report['adapter_sha256']
    assert (model_manifest['model_id'], model_manifest['revision']) == (manifest['fixed_model_id'], manifest['fixed_model_revision'])
    core.check_environment(model_manifest)
    import torch
    from peft import PeftModel
    started = time.monotonic()
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(args.dataset, args.output / 'frozen_reference')
    shutil.copytree(args.prior, args.output / 'prior_base_v3')
    if args.candidate == 'v5':
        shutil.copytree(args.v4_prior, args.output / 'prior_v4')
    for source in (Path(__file__), Path(__file__).with_name('run_judge_reference_eval.py')):
        shutil.copyfile(source, args.output / source.name)
    write(args.output / 'run_identity.json', {
        'release_manifest_sha256': digest(args.dataset / 'manifest.json'),
        f'{args.candidate}_adapter_sha256': report['adapter_sha256'],
        'training_bundle_sha256': identity['bundle_manifest_sha256'],
        'model_id': model_manifest['model_id'], 'revision': model_manifest['revision'],
        'generation': GENERATION, 'base_v3_reused': True,
        'prior_file_sha256': {p.name: digest(p) for p in sorted(args.prior.iterdir()) if p.is_file()},
        'runner_sha256': digest(Path(__file__)), 'checkpoint_selected_using_reference39': False})
    tokenizer = core.load_tokenizer(model_manifest)
    lengths = {row['example_id']: row['prompt_tokens'] for row in read(args.dataset / 'token_length_report.json')['lengths']}
    base = core.load_base(model_manifest)
    tuned = PeftModel.from_pretrained(base, args.training_run / 'adapter', is_trainable=False)
    assert not any(p.requires_grad for p in tuned.parameters())
    raw = infer(tuned, tokenizer, requests, lengths, args.output, args.candidate)
    metrics, records = score(core, requests, targets, raw)
    write(args.output / f'{args.candidate}_metrics.json', metrics)
    write(args.output / f'{args.candidate}_predictions.json', records)
    comparison = {'completed': True, 'models': {}, f'transitions_to_{args.candidate}': {},
                  'primary_cases': 39, 'scored_questions': 101, 'grounded_na': 16,
                  'base_v3_reused': True, 'independent_held': False,
                  'reference_provenance': manifest['reference_provenance'],
                  'warning': 'Regression evaluation: these errors informed development. No checkpoint selection here.',
                  'elapsed_sec': time.monotonic() - started,
                  'max_gpu_allocated_gib': torch.cuda.max_memory_allocated() / 1024**3}
    for name in (*prior_models, args.candidate):
        rows = records if name == args.candidate else read(prior_models[name] / f'{name}_predictions.json')
        scores = metrics if name == args.candidate else read(prior_models[name] / f'{name}_metrics.json')
        failures = [r for r in rows if r['question'] == 'result_class' and r['target']['answer'] != 'correct']
        scores['strict_first_fail_correct'] = sum(r['schema_valid'] and json.loads(r['response_text'])['judge_status'] == 'ok'
                                                and r['first_fail_correct'] for r in failures)
        scores['strict_first_fail_count'] = len(failures)
        comparison['models'][name] = scores
        if name != args.candidate:
            comparison[f'transitions_to_{args.candidate}'][name] = {
                'new_correct': [{'review_id': a['review_id'], 'question': a['question']} for a, b in zip(rows, records, strict=True) if not a['answer_correct'] and b['answer_correct']],
                'new_wrong': [{'review_id': a['review_id'], 'question': a['question']} for a, b in zip(rows, records, strict=True) if a['answer_correct'] and not b['answer_correct']]}
    write(args.output / 'report.json', comparison)
    print(json.dumps(comparison, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
