"""Inspect judge configuration without API calls, DB writes or credential output."""

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))


def inspect(database=False):
    from slotagent.common import contracts

    settings = {"schema_version": 1, "provider": "openai", "temperature": 0, "votes": 3,
                "grounded_model": "gpt-4.1", "tiebreak_model": "gpt-4.1",
                "questions": ["plan_steps", "grounded", "result_class"], "rubric_version": "rc-1.15"}
    contracts.validate("grading", settings, part="judge_settings")
    code_path = ROOT / "backend/src/slotagent/grading/pack_judge.py"
    tree = ast.parse(code_path.read_text(encoding="utf-8"))
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "chat" and any(k.arg == "max_tokens" for k in n.keywords))
    constants = {k.arg: k.value.value for k in call.keywords if isinstance(k.value, ast.Constant)}
    for kw in call.keywords:
        if (isinstance(kw.value, ast.Call) and isinstance(kw.value.func, ast.Attribute) and kw.value.func.attr == "get"
                and len(kw.value.args) == 2 and isinstance(kw.value.args[1], ast.Constant)):
            constants[kw.arg] = kw.value.args[1].value
    from slotagent.grading.judge_config import MODEL, SETTINGS
    files = ["backend/db/seeds/0002_pack_it_ops_judge.sql", "backend/db/seeds/0011_judge_rc115.sql",
             "backend/src/slotagent/grading/pack_judge.py", "backend/src/slotagent/grading/pack_classify.py",
             "contracts/schemas/grading.schema.json", "docs/experiments/prereg_held_draft_1209.md",
             "backend/db/seeds/0013_judge_gpt62sol.sql", "backend/src/slotagent/grading/judge_config.py"]
    result = {"source_evidence": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in files},
              "documented_baseline": {"judge_model": "gpt-4.1-mini", "judge_settings": settings},
              "agreed_current": {"judge_model": MODEL, "judge_settings": SETTINGS},
              "runtime_call_constants": {k: constants[k] for k in ("max_tokens", "max_api_retries", "timeout_sec")},
              "vote_policy": "3 votes per question; any differing signatures trigger a fourth tiebreak vote (not just a count tie)",
              "vote_seeds": [1, 2, 3], "tiebreak_seed": 4,
              "lora_status": "No LoRA switch is authorized here; serving/README.md is a placeholder and training candidates are not evidence of deployment.",
              "database": {"status": "not_requested"}, "paid_model_calls": 0, "database_written": False}
    if database:
        import psycopg
        from slotagent.common.db import DatabaseConfigurationError, get_database_url

        allowed = set(settings) | set(SETTINGS) | {"tiebreak_provider"}
        try:
            with psycopg.connect(get_database_url(), connect_timeout=8, autocommit=True,
                                 options="-c default_transaction_read_only=on -c statement_timeout=8000") as conn, conn.transaction():
                    conn.execute("SET TRANSACTION READ ONLY")
                    readonly = conn.execute("SHOW transaction_read_only").fetchone()[0]
                    rows = conn.execute("SELECT DISTINCT ON (key) key,value,valid_from FROM sa_settings "
                                        "WHERE scope='domain' AND scope_ref='it_ops' AND key IN ('judge.model','judge.settings') "
                                        "AND valid_from<=now() ORDER BY key,valid_from DESC,setting_id DESC").fetchall()
                    recent = conn.execute("SELECT grading_run_id,grader_version,judge_model,judge_settings FROM sa_grading_runs "
                                          "ORDER BY grading_run_id DESC LIMIT 3").fetchall()
                    result["database"] = {"status": "read_only_verified", "transaction_read_only": readonly,
                        "settings": [{"key": k, "value": {a: b for a, b in v.items() if a in allowed} if isinstance(v, dict) else v,
                                      "valid_from": str(at)} for k, v, at in rows],
                        "recent_grading_runs": [{"grading_run_id": i, "grader_version": g, "judge_model": m,
                                                "judge_settings": {k: v for k, v in (s or {}).items() if k in allowed}}
                                               for i, g, m, s in recent]}
        except (psycopg.Error, DatabaseConfigurationError) as exc:
            result["database"] = {"status": "unavailable", "exception_type": type(exc).__name__,
                                  "meaning": "Current deployed DB settings are not verified; no connection URL or raw error is exposed."}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Choose a new output path; preserve previous evidence")
    value = inspect(args.database)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline='\n')
    print(json.dumps(value, ensure_ascii=False))
