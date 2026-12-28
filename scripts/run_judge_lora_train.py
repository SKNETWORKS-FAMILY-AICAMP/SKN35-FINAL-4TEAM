"""Train the frozen judge LoRA; evaluate diagnostic test data only on explicit request."""

import argparse
import gc
import importlib.metadata
import json
import math
import sys
import traceback
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from run_judge_lora_smoke import adapter_hash, check_output, digest

QUESTIONS = ('plan_steps', 'grounded', 'result_class')
CLASSES = {q: ('yes', 'no') for q in QUESTIONS[:2]}
CLASSES['result_class'] = ('correct', 'wrong_assertion', 'ask_or_giveup')
SETTINGS = {
    'num_train_epochs': 3, 'per_device_train_batch_size': 1, 'per_device_eval_batch_size': 1,
    'gradient_accumulation_steps': 8, 'learning_rate': 1e-4, 'lr_scheduler_type': 'cosine',
    'warmup_steps': 0.03, 'max_length': 5120, 'packing': False, 'assistant_only_loss': True,
    'bf16': True, 'fp16': False, 'activation_checkpointing': True,
    'activation_checkpointing_kwargs': {'use_reentrant': False}, 'optim': 'adamw_torch',
    'logging_steps': 1, 'save_strategy': 'epoch', 'eval_strategy': 'epoch',
    'save_total_limit': 3, 'load_best_model_at_end': True, 'metric_for_best_model': 'eval_loss',
    'greater_is_better': False, 'prediction_loss_only': True, 'report_to': 'none',
    'dataloader_num_workers': 0, 'seed': 42, 'data_seed': 42,
}
LORA = {'r': 16, 'lora_alpha': 32, 'lora_dropout': 0.0, 'target_modules': 'all-linear',
        'bias': 'none', 'task_type': 'CAUSAL_LM'}


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    temporary.replace(path)


def input_id(example):
    import hashlib
    text = json.dumps(example['messages'][:2], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(text.encode()).hexdigest()


def validate_bundle(root, include_test=False, settings=None):
    manifest = json.loads((root / 'bundle_manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files_sha256'].items():
        if Path(name).name != name or digest(root / name) != expected:
            raise ValueError(f'Bundle file changed: {name}')
    if manifest['settings'] != (settings or SETTINGS) or manifest['lora'] != LORA:
        raise ValueError('Training recipe differs from frozen bundle')
    splits, seen = {}, set()
    for split in ('train', 'validation', 'test') if include_test else ('train', 'validation'):
        rows = [json.loads(line) for line in (root / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        expected = manifest['examples'][split]
        if len(rows) != manifest['counts'][split] or len(rows) != len(expected):
            raise ValueError(f'Wrong example count: {split}')
        for row, indexed in zip(rows, expected, strict=True):
            messages = row['messages']
            if [m['role'] for m in messages] != ['system', 'user', 'assistant']:
                raise ValueError('Unexpected conversation roles')
            identity = input_id(row)
            if identity != indexed['example_id'] or identity in seen:
                raise ValueError('Changed or overlapping input identity')
            seen.add(identity)
            question = json.loads(messages[1]['content'])['question']
            if question != indexed['question_kind'] or not check_output(messages[-1]['content'], question):
                raise ValueError('Invalid question or target contract')
        splits[split] = rows
    return manifest, splits


def score_predictions(examples, texts):
    if len(examples) != len(texts):
        raise ValueError('Prediction count differs from dataset')
    records = []
    for example, text in zip(examples, texts, strict=True):
        question = json.loads(example['messages'][1]['content'])['question']
        target = json.loads(example['messages'][-1]['content'])
        valid = check_output(text, question)
        predicted = json.loads(text) if valid else {}
        fields = set(target) - {'quote'}
        records.append({'example_id': input_id(example), 'question': question, 'response_text': text,
                        'target': target, 'schema_valid': valid,
                        'answer_correct': valid and predicted.get('answer') == target['answer'],
                        'label_exact': valid and all(predicted.get(k) == target[k] for k in fields),
                        'first_fail_correct': valid and predicted.get('first_fail_type') == target.get('first_fail_type')})
    metrics = {}
    for question in QUESTIONS:
        group = [r for r in records if r['question'] == question]
        if not group:
            continue
        f1 = []
        for label in CLASSES[question]:
            tp = fp = fn = 0
            for row in group:
                predicted = json.loads(row['response_text']).get('answer') if row['schema_valid'] else None
                actual = row['target']['answer']
                tp += actual == predicted == label
                fp += actual != label and predicted == label
                fn += actual == label and predicted != label
            f1.append(2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0)
        failed = [r for r in group if r['target'].get('first_fail_type') is not None]
        metrics[question] = {
            'count': len(group), 'format_valid_count': sum(r['schema_valid'] for r in group),
            'answer_accuracy': sum(r['answer_correct'] for r in group) / len(group),
            'macro_f1_fixed_classes': sum(f1) / len(f1),
            'label_exact_accuracy_excluding_quote': sum(r['label_exact'] for r in group) / len(group),
            'first_fail_count': len(failed),
            'first_fail_accuracy': sum(r['first_fail_correct'] for r in failed) / len(failed) if failed else None,
        }
    return {'by_question': metrics, 'quote_correctness_measured': False}, records


def generate(model, tokenizer, examples):
    import torch
    model.eval()
    model.gradient_checkpointing_disable()
    model.config.use_cache = True
    texts = []
    with torch.inference_mode():
        for number, example in enumerate(examples, 1):
            inputs = tokenizer.apply_chat_template(example['messages'][:2], tokenize=True,
                                                   add_generation_prompt=True, return_dict=True, return_tensors='pt')
            inputs = {k: v.to(model.device) for k, v in inputs.items()}
            ids = model.generate(**inputs, do_sample=False, max_new_tokens=512,
                                 pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id)
            texts.append(tokenizer.decode(ids[0, inputs['input_ids'].shape[1]:], skip_special_tokens=True))
            print(f'Generated {number}/{len(examples)}', flush=True)
    model.config.use_cache = False
    return texts


def evaluate(model, tokenizer, examples, output, name):
    metrics, records = score_predictions(examples, generate(model, tokenizer, examples))
    write_json(output / f'{name}_predictions.json', records)
    write_json(output / f'{name}_metrics.json', metrics)
    return metrics


def check_environment(manifest):
    import torch
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError('Python 3.12 is required')
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1 or not torch.cuda.is_bf16_supported():
        raise RuntimeError('Exactly one CUDA GPU with BF16 support is required')
    for name, expected in manifest['package_versions'].items():
        actual = importlib.metadata.version(name)
        if actual.split('+')[0] != expected:
            raise RuntimeError(f'{name}: expected {expected}, got {actual}')
    torch.manual_seed(42)
    torch.cuda.manual_seed_all(42)


def load_base(manifest):
    import torch
    from transformers import AutoModelForCausalLM
    return AutoModelForCausalLM.from_pretrained(manifest['model_id'], revision=manifest['revision'],
                                               dtype=torch.bfloat16, device_map={'': 0},
                                               attn_implementation='sdpa', trust_remote_code=False)


def load_tokenizer(manifest):
    from huggingface_hub import hf_hub_download
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(manifest['model_id'], revision=manifest['revision'], trust_remote_code=False)
    for filename, expected in manifest['tokenizer_files_sha256'].items():
        path = hf_hub_download(manifest['model_id'], filename, revision=manifest['revision'])
        if digest(Path(path)) != expected:
            raise ValueError(f'Tokenizer asset differs: {filename}')
    return tokenizer


def validate_masks(trainer, splits, manifest, tokenizer):
    for split, dataset in [('train', trainer.train_dataset), ('validation', trainer.eval_dataset)]:
        if len(dataset) != len(splits[split]):
            raise ValueError('Examples dropped during preprocessing')
        for row, example, expected in zip(dataset, splits[split], manifest['examples'][split], strict=True):
            if len(row['input_ids']) != expected['total_tokens']:
                raise ValueError('Changed tokens or truncation')
            labels = row['labels']
            if any(v != -100 for v in labels[:expected['prompt_tokens']]):
                raise ValueError('Prompt leaked into loss labels')
            supervised = [v for v in labels if v != -100]
            if len(supervised) != expected['supervised_tokens']:
                raise ValueError('Supervision token count changed')
            if tokenizer.decode(supervised, skip_special_tokens=False).rstrip('\n') != example['messages'][-1]['content'] + tokenizer.eos_token:
                raise ValueError('Assistant supervision changed')
        pair = sorted(dataset, key=lambda row: len(row['input_ids']))
        features = [{k: row[k] for k in ('input_ids', 'labels')} for row in (pair[0], pair[-1])]
        batch = trainer.data_collator(features)
        for i, feature in enumerate(features):
            if batch['labels'][i, :len(feature['labels'])].tolist() != feature['labels']:
                raise ValueError('Collator changed supervision')
            if not (batch['labels'][i][batch['attention_mask'][i] == 0] == -100).all():
                raise ValueError('Padding leaked into loss labels')


def check_resume(root, output, checkpoint, settings=None):
    identity = {'bundle_manifest_sha256': digest(root / 'bundle_manifest.json'), 'settings': settings or SETTINGS, 'lora': LORA}
    if checkpoint is None:
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / 'run_identity.json', identity)
    else:
        if json.loads((output / 'run_identity.json').read_text(encoding='utf-8')) != identity:
            raise ValueError('Resume bundle or recipe changed')
        checkpoint = checkpoint.resolve()
        if checkpoint.parent != (output / 'trainer').resolve():
            raise ValueError('Resume checkpoint must belong to this run')
        for name in ('trainer_state.json', 'optimizer.pt', 'scheduler.pt', 'rng_state.pth', 'adapter_model.safetensors'):
            if not (checkpoint / name).is_file():
                raise ValueError(f'Incomplete resume checkpoint: {name}')
        if not (output / 'base_validation_metrics.json').is_file():
            raise ValueError('Baseline validation is missing')
    return str(checkpoint) if checkpoint else None


def train(root, output, resume, settings=None, callbacks_factory=None):
    settings = settings or SETTINGS
    manifest, splits = validate_bundle(root, settings=settings)
    check_environment(manifest)
    resume = check_resume(root, output, resume, settings=settings)
    if resume is None:
        write_json(output / 'bundle_manifest.json', manifest)
        write_json(output / 'environment.json', {
            'python': sys.version,
            'packages': {name: importlib.metadata.version(name) for name in manifest['package_versions']},
        })
    import torch
    from datasets import Dataset
    from peft import LoraConfig, PeftModel
    from trl import SFTConfig, SFTTrainer
    tokenizer = load_tokenizer(manifest)
    base = load_base(manifest)
    if resume is None:
        evaluate(base, tokenizer, splits['validation'], output, 'base_validation')
    args = SFTConfig(output_dir=str(output / 'trainer'),
                     chat_template_path=str(root / 'training_chat_template.jinja'), **settings)
    trainer = SFTTrainer(model=base, args=args, processing_class=tokenizer,
                         train_dataset=Dataset.from_list(splits['train']),
                         eval_dataset=Dataset.from_list(splits['validation']), peft_config=LoraConfig(**LORA),
                         callbacks=callbacks_factory(tokenizer, splits['validation'], output) if callbacks_factory else None)
    validate_masks(trainer, splits, manifest, tokenizer)
    model = trainer.model
    before = adapter_hash(model)
    model.config.use_cache = False
    torch.cuda.reset_peak_memory_stats()
    trained = trainer.train(resume_from_checkpoint=resume)
    if not math.isfinite(trained.training_loss) or trainer.state.epoch < 2.99:
        raise ValueError('Training did not complete three epochs with finite loss')
    if not trainer.state.best_model_checkpoint or not math.isfinite(trainer.state.best_metric):
        raise ValueError('No finite selection-metric checkpoint selected')
    after = adapter_hash(model)
    if after == before:
        raise ValueError('LoRA weights did not change')
    adapter = output / 'adapter'
    trainer.save_model(str(adapter))
    tokenizer.save_pretrained(adapter)
    write_json(output / 'training_metrics.json', trained.metrics)
    peak = torch.cuda.max_memory_allocated() / 1024**3
    validation = evaluate(model, tokenizer, splits['validation'], output, 'lora_validation')
    probes = [next(e for e in splits['validation'] if json.loads(e['messages'][1]['content'])['question'] == q) for q in QUESTIONS]
    expected = generate(model, tokenizer, probes)
    selected = str(Path(trainer.state.best_model_checkpoint).relative_to(output))
    steps = trainer.state.global_step
    best_metric = trainer.state.best_metric
    del trainer, model, base, trained
    gc.collect()
    torch.cuda.empty_cache()
    restored = PeftModel.from_pretrained(load_base(manifest), adapter, is_trainable=False)
    if expected != generate(restored, tokenizer, probes):
        raise ValueError('Saved adapter changes greedy outputs on reload')
    report = {'training_completed': True, 'counts': manifest['counts'], 'optimizer_steps': steps,
              'selection_rule': manifest.get('selection_rule', 'minimum validation eval_loss; test never used for selection'),
              'selection_metric': settings['metric_for_best_model'], 'best_selection_metric': best_metric,
              'best_checkpoint': selected, 'adapter_sha256': digest(adapter / 'adapter_model.safetensors'),
              'peak_training_allocated_gib': peak, 'reload_outputs_identical': True,
              'validation': validation, 'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
              'model_id': manifest['model_id'], 'revision': manifest['revision'],
              'test_evaluated': False, 'limitation': 'Dev-derived diagnostic data; quote correctness is not measured.'}
    write_json(output / 'report.json', report)
    return report


def evaluate_test(root, output, settings=None):
    manifest, splits = validate_bundle(root, include_test=True, settings=settings)
    check_environment(manifest)
    report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    if not report['training_completed']:
        raise ValueError('A completed selected training run is required')
    identity = json.loads((output / 'run_identity.json').read_text(encoding='utf-8'))
    if identity['bundle_manifest_sha256'] != digest(root / 'bundle_manifest.json'):
        raise ValueError('Evaluation bundle differs from training')
    if digest(output / 'adapter/adapter_model.safetensors') != report['adapter_sha256']:
        raise ValueError('Selected adapter changed')
    destination = output / 'diagnostic_test'
    destination.mkdir(exist_ok=False)
    from peft import PeftModel
    tokenizer = load_tokenizer(manifest)
    base = load_base(manifest)
    baseline = evaluate(base, tokenizer, splits['test'], destination, 'base_test')
    model = PeftModel.from_pretrained(base, output / 'adapter', is_trainable=False)
    tuned = evaluate(model, tokenizer, splits['test'], destination, 'lora_test')
    result = {'base': baseline, 'lora': tuned, 'independent_held': False,
              'warning': 'Do not tune hyperparameters or reselect checkpoints from these test results.'}
    write_json(destination / 'report.json', result)
    return result


def backup(output):
    if not (output / 'run_identity.json').is_file():
        raise ValueError('Not a training run directory')
    archive = output.parent / f'{output.name}_backup.zip'
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as stream:
        for path in sorted(output.rglob('*')):
            if path.is_file():
                stream.write(path, str(Path(output.name) / path.relative_to(output)))
    return {'archive': str(archive), 'bytes': archive.stat().st_size, 'sha256': digest(archive)}


def main(recipe_settings=None, callbacks_factory=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'train', 'test', 'backup'))
    parser.add_argument('--bundle-dir', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--run-dir', type=Path)
    parser.add_argument('--resume-from', type=Path)
    args = parser.parse_args()
    if args.action != 'check' and args.run_dir is None:
        parser.error('--run-dir is required')
    if args.resume_from and args.action != 'train':
        parser.error('--resume-from is only valid for train')
    output = args.run_dir.resolve() if args.run_dir else None
    try:
        if args.action == 'check':
            manifest, _ = validate_bundle(args.bundle_dir, include_test=True, settings=recipe_settings)
            result = {'bundle_valid': True, 'counts': manifest['counts'], 'downloads_or_training': False}
        elif args.action == 'backup':
            result = backup(output)
        elif args.action == 'test':
            result = evaluate_test(args.bundle_dir, output, settings=recipe_settings)
        else:
            result = train(args.bundle_dir, output, args.resume_from,
                           settings=recipe_settings, callbacks_factory=callbacks_factory)
    except Exception as exc:  # noqa: BLE001 -- preserve failures, never retry paid work.
        if output and output.is_dir():
            stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')
            write_json(output / f'failure_{stamp}.json', {'action': args.action, 'error': type(exc).__name__, 'message': str(exc)})
        traceback.print_exc()
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
