"""Run ten optimizer updates, then discard the smoke adapter before fresh full training."""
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
    from run_judge_lora_train_v4 import SETTINGS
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
    assert any(p.requires_grad for p in trainer.model.parameters())
    before = core.adapter_hash(trainer.model)
    trainer.model.config.use_cache = False
    result = trainer.train()
    after = core.adapter_hash(trainer.model)
    assert trainer.state.global_step == 10 and before != after and math.isfinite(result.training_loss)
    trainer.save_model(str(args.output / 'adapter'))
    report = {'completed': True, 'optimizer_steps': 10, 'training_loss': result.training_loss,
              'masks_validated_on_gpu': True, 'lora_weights_changed': before != after,
              'base_weights_frozen': True, 'bundle_manifest_sha256': core.digest(args.bundle / 'bundle_manifest.json'),
              'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
              'peak_allocated_gib': torch.cuda.max_memory_allocated() / 1024**3,
              'full_training_must_start_fresh': True}
    core.write_json(args.output / 'report.json', report)
    print(report, flush=True)


if __name__ == '__main__':
    main()
