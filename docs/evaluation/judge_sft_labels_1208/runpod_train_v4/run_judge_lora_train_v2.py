"""Judge SFT v2: choose epoch checkpoints by generated validation answer accuracy."""

import sys

import run_judge_lora_train as core

SETTINGS = {**core.SETTINGS, 'metric_for_best_model': 'eval_answer_accuracy', 'greater_is_better': True}
SELECTION_RULE = ('maximum mean per-question validation answer accuracy; invalid JSON is wrong; '
                  'ties keep earliest epoch; macro-F1/format/loss reported; test never used')


def selection_metrics(metrics):
    groups = metrics['by_question']
    if set(groups) != set(core.QUESTIONS):
        raise ValueError('All three validation questions are required for model selection')
    total = sum(r['count'] for r in groups.values())
    return {'eval_answer_accuracy': sum(r['answer_accuracy'] for r in groups.values()) / 3,
            'eval_answer_macro_f1': sum(r['macro_f1_fixed_classes'] for r in groups.values()) / 3,
            'eval_format_rate': sum(r['format_valid_count'] for r in groups.values()) / total,
            'eval_label_exact_accuracy': sum(r['label_exact_accuracy_excluding_quote'] for r in groups.values()) / 3}


def callbacks(tokenizer, validation, output, metric_function=selection_metrics):
    from transformers import TrainerCallback

    class EpochJudging(TrainerCallback):
        def on_evaluate(self, args, state, control, model=None, metrics=None, **kwargs):
            directory = output / 'epoch_validation' / f'checkpoint-{state.global_step}'
            directory.mkdir(parents=True, exist_ok=True)
            checkpointing = model.is_gradient_checkpointing
            training = model.training
            cache = model.config.use_cache
            try:
                generated = core.evaluate(model, tokenizer, validation, directory, 'validation')
            finally:
                model.config.use_cache = cache
                if checkpointing:
                    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
                model.train(training)
            scores = metric_function(generated)
            metrics.update(scores)
            core.write_json(directory / 'selection_metrics.json', {'epoch': state.epoch, **scores})
            print(f'Epoch {state.epoch} generated validation: {scores}', flush=True)
            return control

    return [EpochJudging()]


if __name__ == '__main__':
    sys.exit(core.main(recipe_settings=SETTINGS, callbacks_factory=callbacks))
