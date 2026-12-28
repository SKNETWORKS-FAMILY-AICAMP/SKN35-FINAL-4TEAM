"""Inspect/apply agreed append-only judge seeds. Never lock a pack or run a model."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from slotagent.common import contracts, db
from slotagent.grading.judge_config import MODEL, SETTINGS
from slotagent.packs.loader import pack_readiness


def apply(conn, execute=False):
    contracts.validate("grading", SETTINGS, part="judge_settings")
    with conn.transaction():
        conn.execute("SET LOCAL statement_timeout='10s'")
        conn.execute("SELECT pg_advisory_xact_lock(1221, 62)")
        if execute:
            # Avoid changing the settings copied later by an already running experiment.
            conn.execute("LOCK TABLE sa_experiments IN SHARE MODE")
            if conn.execute("SELECT count(*) FROM sa_experiments WHERE status='running'").fetchone()[0]:
                raise ValueError("Active experiments exist; coordinate with role1 before applying judge settings")
            pack = conn.execute("SELECT pack_code,version FROM sa_pack_versions WHERE pack_version_id=9").fetchone()
            if not pack or pack != ("it_ops", "v0.5-350-1223-held20-draft"):
                raise ValueError("Configured database does not match the agreed held20 pack 9")
            has_hash = conn.execute("SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                                    "WHERE table_schema=current_schema() AND table_name='sa_pack_versions' "
                                    "AND column_name='content_hash')").fetchone()[0]
            if has_hash:
                content_hash = conn.execute("SELECT content_hash FROM sa_pack_versions WHERE pack_version_id=9").fetchone()[0]
                if content_hash != "sha256:9d2b599b452fc73e2f6b9b701d3efd18a0735e3d57bce17fc920db9d13ac62ce":
                    raise ValueError("Pack 9 content hash mismatch; no settings applied")
            else:
                # Legacy DB metadata uses a complete stored-content fingerprint instead.
                # Compare exactly with role1's 12/21 handoff; never infer identity from version alone.
                state = pack_readiness(conn, 9)
                if state["pack_fingerprint"] != "sha256:f2a2fa8a5845850cf4213774b7b3e81a65cef3eadb3ed4e44898146ac5088e6c":
                    raise ValueError("Stored pack fingerprint differs from role1 handoff; no settings applied")
            for filename in ("0012_openai_price_gpt62sol.sql", "0013_judge_gpt62sol.sql"):
                conn.execute((ROOT / "backend/db/seeds" / filename).read_text(encoding="utf-8"))
        rows = conn.execute("SELECT DISTINCT ON(key) key,value FROM sa_settings "
                            "WHERE ((scope='domain' AND scope_ref='it_ops' AND key IN ('judge.model','judge.settings')) "
                            "OR (scope='global' AND scope_ref='' AND key='price.gpt-6.2-sol')) "
                            "AND valid_from<=now() ORDER BY key,valid_from DESC,setting_id DESC").fetchall()
        current = dict(rows)
        matched = current.get("judge.model") == MODEL and current.get("judge.settings") == SETTINGS
        if execute and (not matched or "price.gpt-6.2-sol" not in current):
            raise ValueError("Post-apply configuration mismatch; transaction rolled back")
        return {"applied": execute, "agreed_settings_matched": matched, "current": current,
                "model_calls": 0, "historic_grading_runs_changed": False, "pack_locked": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        with db.connect() as conn:
            result = apply(conn, args.apply)
        print(json.dumps(result, ensure_ascii=False))
    except db.DatabaseConfigurationError:
        raise SystemExit("Database connection configuration is unavailable; no settings applied") from None
