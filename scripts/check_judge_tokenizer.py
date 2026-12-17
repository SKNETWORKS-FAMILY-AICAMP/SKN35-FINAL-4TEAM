"""Check pinned local Qwen tokenization and actual CPU SFTTrainer labels without training."""

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_labels(ids, labels, assistant_mask, prefix_ids):
    if not (len(ids) == len(labels) == len(assistant_mask)):
        raise ValueError('Input, labels and mask lengths differ')
    if ids[:len(prefix_ids)] != prefix_ids:
        raise ValueError('Generation prompt is not a token prefix of the full example')
    if any(assistant_mask[:len(prefix_ids)]):
        raise ValueError('System/user/assistant header leaked into supervision')
    if not any(assistant_mask):
        raise ValueError('No supervised assistant tokens')
    if labels != [token if bit else -100 for token, bit in zip(ids, assistant_mask, strict=True)]:
        raise ValueError('Trainer labels differ from assistant-only mask')
    if not all(label == -100 for label in labels[:len(prefix_ids)]):
        raise ValueError('Prompt labels must all be -100')


def length_summary(rows):
    values = sorted(r['total_tokens'] for r in rows)
    return {'examples': len(values), 'min': values[0],
            'median': (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2,
            'p95_nearest_rank': values[math.ceil(len(values) * .95) - 1], 'max': values[-1],
            'max_prompt_tokens': max(r['prompt_tokens'] for r in rows),
            'max_supervised_tokens': max(r['supervised_tokens'] for r in rows)}


def run(dataset_dir, lock_path, output_dir, scratch_dir):
    import torch
    from datasets import Dataset
    from transformers import AutoTokenizer, Qwen3Config, Qwen3ForCausalLM
    from trl import SFTConfig, SFTTrainer
    from trl.chat_template_utils import get_training_chat_template

    lock = json.loads(lock_path.read_text(encoding='utf-8'))
    if lock['repo_id'] != 'Qwen/Qwen3-4B-Instruct-2507' or lock['model_weights_downloaded'] is not False:
        raise ValueError('Expected tokenizer-only Qwen lock')
    tokenizer_dir = Path(lock['tokenizer_dir'])
    if list(tokenizer_dir.glob('*.safetensors')) or list(tokenizer_dir.glob('*.bin')):
        raise ValueError('Unexpected model weights in tokenizer directory')
    manifest = json.loads((dataset_dir / 'manifest.json').read_text(encoding='utf-8'))
    for filename, expected in manifest['file_sha256'].items():
        if sha256(dataset_dir / filename) != expected:
            raise ValueError(f'Frozen dataset changed: {filename}')
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_dir, local_files_only=True, trust_remote_code=False)
    native_template = tokenizer.chat_template
    training_template = get_training_chat_template(tokenizer, require_prefix_preservation=False)
    if not training_template or 'generation' not in training_template:
        raise ValueError('Official TRL assistant-mask template unavailable')
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'native_chat_template.jinja').write_bytes(native_template.encode('utf-8'))
    template_path = output_dir / 'training_chat_template.jinja'
    template_path.write_bytes(training_template.encode('utf-8'))

    original = {}
    tokenized = {}
    rows = []
    for split in ('train', 'validation', 'test'):
        original[split] = [json.loads(line) for line in (dataset_dir / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        tokenized[split] = []
        for line_no, example in enumerate(original[split], 1):
            messages = example['messages']
            if [m['role'] for m in messages] != ['system', 'user', 'assistant']:
                raise ValueError('Expected a single assistant response after system and user')
            native = tokenizer.apply_chat_template(messages, tokenize=False)
            rendered = tokenizer.apply_chat_template(messages, tokenize=False, chat_template=training_template)
            if native != rendered:
                raise ValueError('Mask template changed rendered content')
            native_ids = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True)['input_ids']
            encoded = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True,
                                                   return_assistant_tokens_mask=True, chat_template=training_template)
            prefix = tokenizer.apply_chat_template(messages[:2], tokenize=True, return_dict=True,
                                                   add_generation_prompt=True)['input_ids']
            if encoded['input_ids'] != native_ids:
                raise ValueError('Training template changed native token IDs')
            ids, mask = encoded['input_ids'], encoded['assistant_masks']
            decoded = tokenizer.decode([token for token, bit in zip(ids, mask, strict=True) if bit],
                                       skip_special_tokens=False, clean_up_tokenization_spaces=False)
            if decoded.rstrip('\n') != messages[2]['content'] + tokenizer.eos_token:
                raise ValueError('Supervised text is not exactly target JSON plus EOS')
            if tokenizer.eos_token_id not in [token for token, bit in zip(ids, mask, strict=True) if bit]:
                raise ValueError('EOS is not supervised')
            tokenized[split].append({'input_ids': ids, 'assistant_mask': mask, 'prefix_ids': prefix,
                                     'decoded_supervision': decoded})
            rows.append({'split': split, 'line': line_no,
                         'example_id': hashlib.sha256(json.dumps(messages[:2], ensure_ascii=False, sort_keys=True,
                                                                separators=(',', ':')).encode('utf-8')).hexdigest(),
                         'question_kind': json.loads(messages[1]['content'])['question'],
                         'prompt_tokens': len(prefix), 'supervised_tokens': sum(mask),
                         'total_tokens': len(ids), 'unmasked_non_prompt_tokens': len(ids) - len(prefix) - sum(mask)})

    # A small random model supplies the trainer API only. No candidate weights, forward pass or training.
    config = Qwen3Config(vocab_size=len(tokenizer), hidden_size=16, intermediate_size=32,
                        num_hidden_layers=1, num_attention_heads=2, num_key_value_heads=1,
                        head_dim=8, tie_word_embeddings=True, pad_token_id=tokenizer.pad_token_id,
                        eos_token_id=tokenizer.eos_token_id)
    config._attn_implementation = 'eager'
    torch.manual_seed(42)
    model = Qwen3ForCausalLM(config)
    args = SFTConfig(output_dir=str(scratch_dir / 'trainer_output'), use_cpu=True,
                     assistant_only_loss=True, chat_template_path=str(template_path.resolve()),
                     max_length=None, packing=False, bf16=False, fp16=False,
                     gradient_checkpointing=False, report_to='none', dataloader_num_workers=0,
                     per_device_train_batch_size=2, per_device_eval_batch_size=2, seed=42)
    trainer = SFTTrainer(model=model, args=args, processing_class=tokenizer,
                         train_dataset=Dataset.from_list(original['train']),
                         eval_dataset={s: Dataset.from_list(original[s]) for s in ('validation', 'test')})
    prepared = {'train': trainer.train_dataset, **trainer.eval_dataset}
    padding_tokens_checked = 0
    batch_rows_checked = 0
    for split, examples in original.items():
        dataset = prepared[split]
        if len(dataset) != len(examples):
            raise ValueError('Trainer dropped examples')
        for i, expected in enumerate(tokenized[split]):
            actual = dataset[i]
            if actual['input_ids'] != expected['input_ids']:
                raise ValueError('Trainer tokenization differs from audited template')
            verify_labels(actual['input_ids'], actual['labels'], expected['assistant_mask'], expected['prefix_ids'])
        # Pair short and long examples so padding is exercised as well as labels.
        order = sorted(range(len(dataset)), key=lambda i: len(dataset[i]['input_ids']))
        paired = []
        while order:
            paired.append(order.pop(0))
            if order:
                paired.append(order.pop())
        for start in range(0, len(paired), 2):
            selected = paired[start:start + 2]
            features = [{k: dataset[i][k] for k in ('input_ids', 'labels')} for i in selected]
            batch = trainer.data_collator(features)
            for j, feature in enumerate(features):
                n = len(feature['input_ids'])
                if batch['labels'][j, :n].tolist() != feature['labels']:
                    raise ValueError('Collator modified supervision')
                pad_mask = batch['attention_mask'][j] == 0
                if not torch.all(batch['labels'][j][pad_mask] == -100):
                    raise ValueError('Padding leaked into loss labels')
                padding_tokens_checked += int(pad_mask.sum())
                batch_rows_checked += 1
    if padding_tokens_checked == 0:
        raise ValueError('Padding path was not exercised')

    train_max = max(r['total_tokens'] for r in rows if r['split'] == 'train')
    recommended_length = math.ceil(train_max / 1024) * 1024
    summaries = {s: length_summary([r for r in rows if r['split'] == s]) for s in original}
    samples = []
    for question in ('plan_steps', 'grounded', 'result_class'):
        row = max((r for r in rows if r['split'] == 'train' and r['question_kind'] == question),
                  key=lambda r: r['total_tokens'])
        samples.append({**row, 'decoded_supervision': tokenized['train'][row['line'] - 1]['decoded_supervision']})
    report = {
        'model': lock, 'tokenizer_files_sha256': {p.name: sha256(p) for p in tokenizer_dir.iterdir() if p.is_file()},
        'dataset_manifest_sha256': sha256(dataset_dir / 'manifest.json'),
        'versions': {name: importlib.metadata.version(name) for name in
                     ('transformers', 'tokenizers', 'trl', 'torch', 'datasets', 'accelerate', 'jinja2', 'huggingface-hub')},
        'native_template_has_generation_markers': '{% generation' in native_template,
        'training_template_source': 'Installed TRL get_training_chat_template for Qwen3-Instruct-2507',
        'native_template_sha256': sha256(output_dir / 'native_chat_template.jinja'),
        'training_template_sha256': sha256(template_path),
        'lengths': summaries, 'recommended_max_length_from_train_only': recommended_length,
        'examples_over_recommended_length': {s: sum(r['total_tokens'] > recommended_length for r in rows if r['split'] == s)
                                              for s in original},
        'mask_checks': {'examples_checked': len(rows), 'native_render_and_tokens_unchanged': True,
                        'target_json_and_eos_exact': True, 'trainer_labels_match_assistant_mask': True,
                        'prompt_labels_all_minus_100': True, 'zero_supervision_examples': 0,
                        'batch_rows_checked': batch_rows_checked, 'padding_tokens_checked': padding_tokens_checked,
                        'padding_labels_all_minus_100': True, 'truncation_applied': False},
        'cpu_pipeline_fixture': {'model': 'random tiny Qwen3, 1 layer / hidden size 16',
                                 'purpose': 'SFTTrainer preprocessing and real data collator only',
                                 'train_called': False, 'forward_or_backward_called': False,
                                 'candidate_performance_measured': False},
        'runpod_settings': {'model_id': lock['repo_id'], 'revision': lock['revision'],
                            'assistant_only_loss': True, 'chat_template_path': 'training_chat_template.jinja',
                            'max_length': recommended_length, 'packing': False,
                            'note': 'Use the saved template and pinned versions; CUDA torch build and GPU memory require a later smoke check.'},
        'limits': ['No candidate model weights downloaded, no inference, no training, no GPU memory measurement.',
                   'CPU dependency versions are recorded; Linux/CUDA stack has not been verified.',
                   'Masks are verified for current non-packed single-assistant examples; recheck if packing/template/data changes.',
                   'The saved template preserves native rendering but supplies the assistant-mask markers the native template lacks.'],
    }
    (output_dir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    (output_dir / 'mask_samples.json').write_text(json.dumps(samples, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    with (output_dir / 'token_lengths.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-dir', type=Path, required=True)
    parser.add_argument('--tokenizer-lock', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--scratch-dir', type=Path, required=True)
    args = parser.parse_args()
    report = run(args.dataset_dir, args.tokenizer_lock, args.output_dir, args.scratch_dir)
    print(json.dumps({'lengths': report['lengths'], 'recommended_max_length': report['recommended_max_length_from_train_only'],
                      'mask_checks': report['mask_checks']}, ensure_ascii=False))
