"""Ten optimizer updates on the 80 longest v6 train rows plus one generation on the longest validation row.

Checks A40 memory at max_length 10240 before the full run. The smoke adapter is discarded; full training starts fresh.
"""
import argparse
import math
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.bundle))
    import run_judge_lora_train as core
    try:
        from run_judge_lora_train_v6 import SETTINGS
    except ModuleNotFoundError:  # inside the bundle the v6 recipe is named run_train.py
        from run_train import SETTINGS
    manifest, splits = core.validate_bundle(args.bundle, settings=SETTINGS)
    core.check_environment(manifest)
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from trl import SFTConfig, SFTTrainer
    args.output.mkdir(parents=True, exist_ok=False)
    tokenizer = core.load_tokenizer(manifest)
    model = core.load_base(manifest)
    settings = {**SETTINGS, 'max_steps': 10, 'save_strategy': 'no', 'eval_strategy': 'no',
                'load_best_model_at_end': False, 'metric_for_best_model': None}
    trainer = SFTTrainer(model=model, args=SFTConfig(output_dir=str(args.output / 'trainer'),
                         chat_template_path=str(args.bundle / 'training_chat_template.jinja'), **settings),
                         processing_class=tokenizer, peft_config=LoraConfig(**core.LORA),
                         train_dataset=Dataset.from_list(splits['train']), eval_dataset=Dataset.from_list(splits['validation']))
    core.validate_masks(trainer, splits, manifest, tokenizer)
    steps = settings['max_steps'] * settings['gradient_accumulation_steps']
    lengths = [len(r) for r in trainer.train_dataset['input_ids']]
    longest = sorted(range(len(lengths)), key=lambda i: -lengths[i])[:steps]
    trainer.train_dataset = trainer.train_dataset.select(longest)
    assert any(p.requires_grad for p in trainer.model.parameters())
    before = core.adapter_hash(trainer.model)
    trainer.model.config.use_cache = False
    result = trainer.train()
    after = core.adapter_hash(trainer.model)
    assert trainer.state.global_step == 10 and before != after and math.isfinite(result.training_loss)
    train_peak = torch.cuda.max_memory_allocated() / 1024**3
    torch.cuda.reset_peak_memory_stats()
    longest_val = max(splits['validation'], key=lambda e: len(e['messages'][1]['content']) + len(e['messages'][0]['content']))
    text = core.generate(trainer.model, tokenizer, [longest_val])[0]
    report = {'completed': True, 'optimizer_steps': 10, 'training_loss': result.training_loss,
              'train_rows_used': steps, 'min_tokens_in_smoke_rows': min(lengths[i] for i in longest),
              'max_tokens_in_smoke_rows': max(lengths[i] for i in longest), 'max_length': SETTINGS['max_length'],
              'masks_validated_on_gpu': True, 'lora_weights_changed': before != after,
              'longest_validation_generation_valid_format': core.check_output(text, 'result_class') or core.check_output(text, 'plan_steps') or core.check_output(text, 'grounded'),
              'bundle_manifest_sha256': core.digest(args.bundle / 'bundle_manifest.json'),
              'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
              'train_peak_allocated_gib': train_peak,
              'generation_peak_allocated_gib': torch.cuda.max_memory_allocated() / 1024**3,
              'gpu_total_gib': torch.cuda.get_device_properties(0).total_memory / 1024**3,
              'full_training_must_start_fresh': True}
    core.write_json(args.output / 'report.json', report)
    print(report, flush=True)


if __name__ == '__main__':
    main()
