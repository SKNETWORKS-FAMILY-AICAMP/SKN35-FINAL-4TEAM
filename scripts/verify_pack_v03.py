"""Private authoring-only local MCP read checks. No model, DB, Docker, or write calls."""

import hashlib
import importlib.util
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.3"
sys.path.insert(0, str(ROOT / "backend/src"))
from pack_v03_cases import TYPES
from slotagent.engine.eng_stdio import StdioTools


def verify():
    manifest = json.loads((PACK / "practice/servers.json").read_text(encoding="utf-8"))
    plans = json.loads((PACK / "reference/plans.json").read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location("authoring_protocol_v03", PACK / "reference/runtime.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    definitions = {t["name"]: t for t in manifest["tools"] if t["access"] == "read"}
    expected = {k: manifest[k] for k in ("server_id", "version", "fixture_hash", "legacy_fixture_hash", "exercise_fixture_hash")}
    bindings, total = 0, 0
    for code, _, _ in TYPES:
        task_code = code + "-001"
        data = runtime.PracticeData(task_code, PACK)
        command = [sys.executable, "-X", "utf8", str(PACK / "practice/server.py"), "--task-code", task_code]
        with StdioTools(command, list(definitions.values()), timeout_sec=20, startup_timeout_sec=30, expect_manifest=expected) as call:
            for name, args in plans[task_code]["calls"]:
                if name not in definitions:
                    continue
                actual = json.loads(call(name, args, 20))
                if actual != data.call(name, args):
                    raise ValueError("Local MCP reply mismatch; private payload suppressed")
                total += 1
        bindings += 1
    report = {"status": "passed_local_stdio_reads_only", "bindings": bindings, "actual_mcp_reads": total,
              "model_calls": 0, "db_writes": 0, "write_calls": 0, "candidate_runs": 0,
              "manifest_sha256": hashlib.sha256((PACK / "practice/servers.json").read_bytes()).hexdigest(),
              "server_version": manifest["version"], "image_verified": False,
              "scope": "Scripted private authoring check of ten representative bindings. Not candidate evaluation, autonomous model solving, Docker verification, or independent semantic approval."}
    target = PACK / "practice/stdio_authoring_verification.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    review_path = PACK / "authoring_review.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    review["local_stdio"] = report
    review["generated_files"][target.relative_to(PACK).as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
    review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    public_path = ROOT / "packs/it_ops/v0.3.public.json"
    public = json.loads(public_path.read_text(encoding="utf-8"))
    public["local_stdio"] = report
    public_path.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"bindings": bindings, "actual_mcp_reads": total, "status": "passed"}


if __name__ == "__main__":
    try:
        print(json.dumps(verify()))
    except Exception as exc:  # noqa: BLE001 -- keep held payloads out of console diagnostics.
        (ROOT / "tmp/private_v03_stdio_failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__, "private_diagnostic_saved": True}))
        raise SystemExit(1) from None
