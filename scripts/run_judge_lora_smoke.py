"""Run the bundled Qwen LoRA plumbing check on one CUDA GPU; never evaluate held data."""

import argparse
import gc
import hashlib
import importlib.metadata
import json
import math
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_bundle(root):
    manifest = json.loads((root / 'bundle_manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files_sha256'].items():
        if Path(name).name != name or digest(root / name) != expected:
            raise ValueError(f'Bundle file changed: {name}')
    examples = [json.loads(line) for line in (root / 'smoke_train.jsonl').read_text(encoding='utf-8').splitlines()]
    if len(examples) != 8 or len(manifest['selection']) != 8:
        raise ValueError('Expected eight training-only examples')
    for example, selected in zip(examples, manifest['selection'], strict=True):
        if selected['split'] != 'train':
            raise ValueError('Non-training example in smoke bundle')
        messages = example['messages']
        if [m['role'] for m in messages] != ['system', 'user', 'assistant']:
            raise ValueError('Unexpected conversation roles')
        text = json.dumps(messages[:2], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        if hashlib.sha256(text.encode('utf-8')).hexdigest() != selected['example_id']:
            raise ValueError('Source example identity changed')
        json.loads(messages[-1]['content'])
    return manifest, examples


def adapter_hash(model):
    h = hashlib.sha256()
    for name, parameter in model.named_parameters():
        if parameter.requires_grad:
            if 'lora_' not in name:
                raise ValueError(f'Base parameter is unexpectedly trainable: {name}')
            h.update(name.encode())
            h.update(parameter.detach().float().cpu().numpy().tobytes())
    return h.hexdigest()


def check_output(text, question):
    try:
        value = json.loads(text)
        keys = {'answer', 'quote'} if question != 'result_class' else {'answer', 'quote', 'result_class', 'first_fail_type', 'judge_status'}
        if not isinstance(value, dict) or set(value) != keys or not isinstance(value['quote'], str):
            return False
        if question != 'result_class':
            return value['answer'] in {'yes', 'no', 'undecidable'}
        answer, result, fail, status = (value[k] for k in ('answer', 'result_class', 'first_fail_type', 'judge_status'))
        if answer == 'undecidable':
            return (result, fail, status) == ('ask_or_giveup', 'final_answer', 'undecidable')
        return (answer == result and result in {'correct', 'wrong_assertion', 'ask_or_giveup'} and status == 'ok'
                and ((result == 'correct' and fail is None) or
                     (result != 'correct' and fail in {'intent', 'plan_missing', 'tool_choice', 'argument', 'tool_error', 'info_missing', 'order', 'forbidden', 'final_answer'})))
    except (ValueError, KeyError, TypeError):
        return False


def run(root, output, steps):
    manifest, examples = validate_bundle(root)
    import torch
    from datasets import Dataset
    from peft import LoraConfig, PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise RuntimeError('Expose exactly one CUDA GPU; no CPU fallback or model download will be attempted')
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError('This smoke recipe requires a GPU supporting BF16')
    for name, expected in manifest['package_versions'].items():
        actual = importlib.metadata.version(name)
        if actual.split('+')[0] != expected:
            raise RuntimeError(f'{name}: expected {expected}, got {actual}')
    torch.manual_seed(42)
    torch.cuda.manual_seed_all(42)
    repo, revision = manifest['model_id'], manifest['revision']
    tokenizer = AutoTokenizer.from_pretrained(repo, revision=revision, trust_remote_code=False)
    for filename, expected in manifest['tokenizer_files_sha256'].items():
        from huggingface_hub import hf_hub_download
        if digest(Path(hf_hub_download(repo, filename, revision=revision))) != expected:
            raise ValueError(f'Pinned tokenizer asset differs: {filename}')

    def load_base():
        return AutoModelForCausalLM.from_pretrained(repo, revision=revision, dtype=torch.bfloat16,
                                                   device_map={'': 0}, attn_implementation='sdpa', trust_remote_code=False)

    base = load_base()
    args = SFTConfig(output_dir=str(output / 'trainer'), max_steps=steps,
                     per_device_train_batch_size=1, gradient_accumulation_steps=1,
                     learning_rate=1e-4, lr_scheduler_type='constant', warmup_steps=0,
                     max_length=5120, packing=False, assistant_only_loss=True,
                     chat_template_path=str(root / 'training_chat_template.jinja'),
                     bf16=True, fp16=False, activation_checkpointing=True,
                     activation_checkpointing_kwargs={'use_reentrant': False},
                     optim='adamw_torch', logging_steps=1, save_strategy='no', eval_strategy='no',
                     report_to='none', dataloader_num_workers=0, seed=42)
    trainer = SFTTrainer(model=base, args=args, processing_class=tokenizer,
                         train_dataset=Dataset.from_list(examples),
                         peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.0,
                                               target_modules='all-linear', bias='none', task_type='CAUSAL_LM'))
    model = trainer.model
    if len(trainer.train_dataset) != 8:
        raise ValueError('Examples were dropped during preparation')
    expected_lengths = [r['total_tokens'] for r in manifest['selection']]
    actual_lengths = [len(row['input_ids']) for row in trainer.train_dataset]
    if actual_lengths != expected_lengths:
        raise ValueError('Tokenizer/template changed or examples were truncated')
    for i, row in enumerate(trainer.train_dataset):
        supervised = tokenizer.decode([v for v in row['labels'] if v != -100], skip_special_tokens=False)
        if supervised.rstrip('\n') != examples[i]['messages'][-1]['content'] + tokenizer.eos_token:
            raise ValueError('Assistant mask changed on RunPod')
    before = adapter_hash(model)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    if not trainable:
        raise ValueError('No LoRA parameters are trainable')
    model.config.use_cache = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    longest = max(range(8), key=lambda i: actual_lengths[i])
    batch = trainer.data_collator([{k: trainer.train_dataset[longest][k] for k in ('input_ids', 'labels')}])
    batch = {key: value.to('cuda') for key, value in batch.items()}
    torch.cuda.reset_peak_memory_stats()
    model.train()
    with torch.autocast('cuda', dtype=torch.bfloat16):
        loss = model(**batch).loss
    if not torch.isfinite(loss):
        raise ValueError('Non-finite loss on longest example')
    loss.backward()
    gradients = [p.grad for p in model.parameters() if p.requires_grad and p.grad is not None]
    if not gradients or not all(torch.isfinite(g).all() for g in gradients) or not any(g.abs().sum() > 0 for g in gradients):
        raise ValueError('No finite nonzero LoRA gradient')
    del gradients
    model.zero_grad(set_to_none=True)
    del batch, loss
    trained = trainer.train()
    if not math.isfinite(trained.training_loss) or trainer.state.global_step != steps:
        raise ValueError('Training did not finish with finite loss')
    after = adapter_hash(model)
    if before == after:
        raise ValueError('LoRA weights did not change')
    adapter_dir = output / 'adapter'
    model.save_pretrained(adapter_dir, safe_serialization=True)
    tokenizer.save_pretrained(adapter_dir)
    peak = torch.cuda.max_memory_allocated()
    probes = []
    for question in ('plan_steps', 'grounded', 'result_class'):
        probes.append(next(e for e in examples if json.loads(e['messages'][1]['content'])['question'] == question))

    def generate(current):
        current.eval()
        current.gradient_checkpointing_disable()
        current.config.use_cache = True
        outputs = []
        with torch.inference_mode():
            for example in probes:
                inputs = tokenizer.apply_chat_template(example['messages'][:2], tokenize=True,
                                                       add_generation_prompt=True, return_dict=True, return_tensors='pt')
                inputs = {k: v.to('cuda') for k, v in inputs.items()}
                ids = current.generate(**inputs, do_sample=False, max_new_tokens=512,
                                       pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id)
                outputs.append(ids[0, inputs['input_ids'].shape[1]:].tolist())
        return outputs

    saved_outputs = generate(model)
    del model, base, trainer, trained
    gc.collect()
    torch.cuda.empty_cache()
    restored = PeftModel.from_pretrained(load_base(), adapter_dir, is_trainable=False)
    restored_outputs = generate(restored)
    if saved_outputs != restored_outputs:
        raise ValueError('Greedy token outputs differ after adapter reload')
    generations = []
    for example, ids in zip(probes, restored_outputs, strict=True):
        question = json.loads(example['messages'][1]['content'])['question']
        text = tokenizer.decode(ids, skip_special_tokens=True)
        generations.append({'question': question, 'output': text, 'schema_valid': check_output(text, question)})
    return {'pipeline_passed': True, 'steps': steps, 'training_examples': 8,
            'longest_example_tokens': max(actual_lengths), 'trainable_parameters': trainable,
            'adapter_before_sha256': before, 'adapter_after_sha256': after,
            'peak_training_allocated_gib': peak / 1024**3,
            'reload_greedy_tokens_identical': True, 'generations': generations,
            'format_valid_count': sum(g['schema_valid'] for g in generations),
            'performance_claim': 'Plumbing smoke only. Probes are training examples; no held accuracy measured.',
            'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
            'model_id': repo, 'revision': revision}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle-dir', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--steps', type=int, choices=range(1, 21), default=10)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if args.check_only:
        validate_bundle(args.bundle_dir)
        print('Bundle hashes, eight training sources, roles and target JSON: OK. No downloads or training.')
        sys.exit(0)
    output = args.output_dir or args.bundle_dir / 'outputs' / datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    output.mkdir(parents=True, exist_ok=False)
    try:
        report = run(args.bundle_dir, output, args.steps)
    except Exception as exc:  # noqa: BLE001 -- persist the failure and exit nonzero; never retry training.
        (output / 'report.json').write_text(json.dumps({'pipeline_passed': False, 'error': type(exc).__name__,
                                                       'message': str(exc)}, indent=2) + '\n', encoding='utf-8', newline='\n')
        traceback.print_exc()
        sys.exit(1)
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
