"""Train v5 data with the frozen v4 result-accuracy selection recipe."""
import sys

import run_judge_lora_train as core
from run_judge_lora_train_v4 import SETTINGS, callbacks

if __name__ == '__main__':
    sys.exit(core.main(recipe_settings=SETTINGS, callbacks_factory=callbacks))
