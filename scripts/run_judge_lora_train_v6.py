"""Train v6 data with the v4/v5 result-accuracy selection recipe; only max_length changes (5120 → 10240).

Real main-run traces with pack conditions are 6–9k tokens (2026-12-25 decision: raise the limit, do not compact inputs).
"""
import sys

import run_judge_lora_train as core
from run_judge_lora_train_v4 import SELECTION_RULE, callbacks
from run_judge_lora_train_v4 import SETTINGS as V4_SETTINGS

SETTINGS = {**V4_SETTINGS, 'max_length': 10240}
__all__ = ['SELECTION_RULE', 'SETTINGS', 'callbacks']

if __name__ == '__main__':
    sys.exit(core.main(recipe_settings=SETTINGS, callbacks_factory=callbacks))
