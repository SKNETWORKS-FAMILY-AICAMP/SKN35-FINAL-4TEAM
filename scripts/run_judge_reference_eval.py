"""Evaluate the frozen AI-assisted39-case reference; no training or checkpoint selection."""
import argparse
import hashlib
import importlib.metadata
import json
import shutil
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')


def load_release(root):
    manifest = read(root / 'manifest.json')
    for name, expected in manifest['file_sha256'].items():
        if Path(name).name != name or digest(root / name) != expected:
            raise ValueError(f'Frozen file changed: {name}')
    requests = [json.loads(x) for x in (root / 'requests.jsonl').read_text(encoding='utf-8').splitlines()]
    targets = [json.loads(x) for x in (root / 'reference_answers.jsonl').read_text(encoding='utf-8').splitlines()]
    if len(requests) != 101 or [x['example_id'] for x in requests] != [x['example_id'] for x in targets]:
        raise ValueError('Wrong IDs or question count')
    for request, target in zip(requests, targets, strict=True):
        if [m['role'] for m in request['messages']] != ['system', 'user']:
            raise ValueError('Reference answer must not be supplied to inference')
        if hashlib.sha256(encoded(request['messages']).encode()).hexdigest() != request['example_id']:
            raise ValueError('Changed input')
        if target['review_id'] == 'IND-024' or json.loads(request['messages'][1]['content'])['question'] != target['question_kind']:
            raise ValueError('Excluded record or question mismatch')
    if Counter(t['question_kind'] for t in targets) != {'plan_steps': 39, 'grounded': 23, 'result_class': 39}:
        raise ValueError('Incorrect N/A denominators')
    return manifest, requests, targets


def score(core, requests, targets, raw):
    if [r['example_id'] for r in raw] != [r['example_id'] for r in requests]:
        raise ValueError('Prediction IDs differ')
    examples = [{'messages': r['messages'] + [{'role': 'assistant', 'content': encoded(t['target'])}]}
                for r, t in zip(requests, targets, strict=True)]
    metrics, records = core.score_predictions(examples, [r['response_text'] for r in raw])
    for record, target in zip(records, targets, strict=True):
        record.update(review_id=target['review_id'], question_kind=target['question_kind'])
    correct = sum(r['answer_correct'] for r in records)
    result_rows = [r for r in records if r['question'] == 'result_class']
    decided = [(r, json.loads(r['response_text'])['answer']) for r in result_rows if r['schema_valid']]
    metrics.update(correct_count=correct, question_count=101, micro_accuracy=correct / 101,
                   question_mean_accuracy=sum(x['answer_accuracy'] for x in metrics['by_question'].values()) / 3,
                   format_valid_count=sum(r['schema_valid'] for r in records),
                   false_success=sum(r['target']['answer'] != 'correct' and p == 'correct' for r, p in decided),
                   false_failure=sum(r['target']['answer'] == 'correct' and p in {'wrong_assertion', 'ask_or_giveup'} for r, p in decided),
                   undecidable_or_invalid_result_count=sum(not r['schema_valid'] for r in result_rows) + sum(p == 'undecidable' for _, p in decided))
    return metrics, records


def infer(model, tokenizer, requests, expected_lengths, destination, name):
    import torch
    model.eval()
    model.gradient_checkpointing_disable()
    model.config.use_cache = True
    rows = []
    with (destination / f'{name}_raw.jsonl').open('x', encoding='utf-8', newline='\n') as stream, torch.inference_mode():
        for number, request in enumerate(requests, 1):
            started = time.monotonic()
            inputs = tokenizer.apply_chat_template(request['messages'], tokenize=True, add_generation_prompt=True,
                                                   return_dict=True, return_tensors='pt')
            length = inputs['input_ids'].shape[1]
            if length != expected_lengths[request['example_id']] or length + 512 > 8192:
                raise ValueError('Changed tokens, truncation or insufficient inference context')
            inputs = {key: value.to(model.device) for key, value in inputs.items()}
            output = model.generate(**inputs, do_sample=False, max_new_tokens=512,
                                    pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id)
            response = tokenizer.decode(output[0, length:], skip_special_tokens=True)
            row = {'example_id': request['example_id'], 'response_text': response,
                   'prompt_tokens': length, 'generated_tokens': output.shape[1] - length,
                   'reached_token_cap': output.shape[1] - length == 512,
                   'latency_sec': time.monotonic() - started}
            stream.write(encoded(row) + '\n')
            stream.flush()
            rows.append(row)
            print(f'{name} Generated {number}/{len(requests)}', flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--adapter', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(args.bundle))
    import run_judge_lora_train as core
    manifest, requests, targets = load_release(args.dataset)
    if args.self_test:
        raw = [{'example_id': r['example_id'], 'response_text': encoded(t['target'])}
               for r, t in zip(requests, targets, strict=True)]
        metrics, records = score(core, requests, targets, raw)
        assert metrics['correct_count'] == 101 and metrics['format_valid_count'] == 101
        assert metrics['by_question']['result_class']['first_fail_count'] == 18
        assert metrics['by_question']['grounded']['count'] == 23
        raw[0]['response_text'] = 'invalid JSON'
        metrics, _ = score(core, requests, targets, raw)
        assert metrics['correct_count'] == 100 and metrics['format_valid_count'] == 100
        print('Offline checks passed: frozen101 IDs, N/A denominators,18 failure stages, invalid JSON counted wrong')
        return
    if args.adapter is None or args.output is None:
        parser.error('--adapter and --output are required')
    if digest(args.adapter / 'adapter_model.safetensors') != manifest['fixed_v3_adapter_sha256']:
        raise ValueError('Selected v3 adapter differs')
    model_manifest = read(args.bundle / 'bundle_manifest.json')
    if (model_manifest['model_id'], model_manifest['revision']) != (manifest['fixed_model_id'], manifest['fixed_model_revision']):
        raise ValueError('Base model revision differs')
    core.check_environment(model_manifest)
    import torch
    from peft import PeftModel
    started = time.monotonic()
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(args.dataset, args.output / 'frozen_reference')
    shutil.copyfile(__file__, args.output / Path(__file__).name)
    write(args.output / 'run_identity.json', {'release_manifest_sha256': digest(args.dataset / 'manifest.json'),
          'adapter_sha256': manifest['fixed_v3_adapter_sha256'], 'model_id': manifest['fixed_model_id'],
          'revision': manifest['fixed_model_revision'], 'runner_sha256': digest(Path(__file__)),
          'generation': {'do_sample': False, 'max_new_tokens': 512, 'seed': 42, 'context_budget': 8192},
          'reference_kind': manifest['reference_provenance'], 'training_performed': False})
    write(args.output / 'environment.json', {'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
          'python': sys.version, 'packages': {n: importlib.metadata.version(n) for n in model_manifest['package_versions']}})
    tokenizer = core.load_tokenizer(model_manifest)
    lengths = {x['example_id']: x['prompt_tokens'] for x in read(args.dataset / 'token_length_report.json')['lengths']}
    # Validate every prompt before spending GPU time on generation.
    for r in requests:
        ids = tokenizer.apply_chat_template(r['messages'], tokenize=True, add_generation_prompt=True, return_dict=True)['input_ids']
        if len(ids) != lengths[r['example_id']]:
            raise ValueError('Tokenizer output differs from CPU-checked release')
    base = core.load_base(model_manifest)
    raw = infer(base, tokenizer, requests, lengths, args.output, 'base')
    baseline, base_records = score(core, requests, targets, raw)
    write(args.output / 'base_metrics.json', baseline)
    write(args.output / 'base_predictions.json', base_records)
    tuned = PeftModel.from_pretrained(base, args.adapter, is_trainable=False)
    if any(p.requires_grad for p in tuned.parameters()):
        raise ValueError('Evaluation must have no trainable parameters')
    raw = infer(tuned, tokenizer, requests, lengths, args.output, 'v3')
    metrics, v3_records = score(core, requests, targets, raw)
    write(args.output / 'v3_metrics.json', metrics)
    write(args.output / 'v3_predictions.json', v3_records)
    comparison = {'completed': True, 'base': baseline, 'v3': metrics,
          'transitions': {'new_correct': sum(not a['answer_correct'] and b['answer_correct'] for a, b in zip(base_records, v3_records, strict=True)),
                          'new_wrong': sum(a['answer_correct'] and not b['answer_correct'] for a, b in zip(base_records, v3_records, strict=True))},
          'primary_cases': 39, 'scored_questions': 101, 'grounded_na': 16, 'diagnostic_excluded': ['IND-024'],
          'elapsed_sec': time.monotonic() - started, 'quote_correctness_measured': False,
          'reference_provenance': manifest['reference_provenance'], 'trained_or_reselected': False,
          'max_gpu_allocated_gib': torch.cuda.max_memory_allocated() / 1024**3}
    write(args.output / 'report.json', comparison)
    print(json.dumps(comparison, ensure_ascii=False, indent=2), flush=True)
    archive = args.output.with_name(args.output.name + '_backup.zip')
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as stream:
        for path in sorted(args.output.rglob('*')):
            if path.is_file():
                stream.write(path, str(Path(args.output.name) / path.relative_to(args.output)))
    print(encoded({'backup': str(archive), 'bytes': archive.stat().st_size, 'sha256': digest(archive)}), flush=True)


if __name__ == '__main__':
    main()
