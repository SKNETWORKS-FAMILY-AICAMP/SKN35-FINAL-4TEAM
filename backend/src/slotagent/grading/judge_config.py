"""12/21 agreed judge configuration; new runs only, historic settings stay immutable."""
import copy

MODEL = "gpt-6.2-sol"
SETTINGS = {
    "schema_version": 1, "provider": "openai", "temperature": 1, "votes": 3,
    "grounded_model": MODEL, "tiebreak_model": MODEL,
    "questions": ["plan_steps", "grounded", "result_class"], "rubric_version": "rc-1.15",
    "reasoning_effort": "medium", "max_output_tokens": 8000, "timeout_sec": 300,
}

# Explicit review candidate only. Existing seeds/defaults and past grading runs stay on rc-1.15.
WRITE_REVIEW_SETTINGS = {**copy.deepcopy(SETTINGS), "rubric_version": "rc-1.15-write1"}
