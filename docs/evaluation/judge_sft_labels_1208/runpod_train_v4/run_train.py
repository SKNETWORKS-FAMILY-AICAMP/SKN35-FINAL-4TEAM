"""Select v4 by generated result-class accuracy, keeping the existing training loop."""
import sys

import run_judge_lora_train as core
import run_judge_lora_train_v2 as v2

SETTINGS = {**v2.SETTINGS, 'metric_for_best_model': 'eval_result_accuracy'}
SELECTION_RULE = ('maximum generated validation result_class answer accuracy; invalid/undecidable '
                  'is wrong; ties keep earliest epoch; other questions and first-failure reported; '
                  'no held/test data used for selection')


def selection_metrics(metrics):
    return {**v2.selection_metrics(metrics),
            'eval_result_accuracy': metrics['by_question']['result_class']['answer_accuracy']}


def callbacks(tokenizer, validation, output):
    return v2.callbacks(tokenizer, validation, output, metric_function=selection_metrics)


if __name__ == '__main__':
    sys.exit(core.main(recipe_settings=SETTINGS, callbacks_factory=callbacks))
