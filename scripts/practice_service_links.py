"""Dev-matched, training-only service-link probes; never loads held tasks or answers."""

import copy
import json
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "packs/it_ops/v0.2/reference"))
from runtime import TOOLS, PracticeData
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.engine.write_proxy import WriteProxy

OUTPUT = ROOT / "packs/it_ops/training/service_links"
DEV_CODES = {
    "BACKUP_CHAIN_RECOVERABILITY", "SCHEDULED_JOB_MISSING_RUN", "SLACK_THREAD_RESOLUTION",
    "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH", "DEAD_LETTER_SAFE_REDRIVE", "SLACK_STATUS_MESSAGE_UPDATE",
    "SLACK_CONTEXTUAL_THREAD_REPLY", "MAINTENANCE_ALERT_SCOPE", "CLOUD_COST_ATTRIBUTION",
    "VULNERABILITY_RUNTIME_TRIAGE",
}
TOOLS_BY_NAME = {t["name"]: t for t in TOOLS}
SERVICE = {t["name"]: t["service"] for t in TOOLS}
COMMON = {"now": "2027-02-15T10:00:00+09:00", "timezone": "Asia/Seoul"}


def cases():
    """New public training IDs and situations, not copies of held representatives."""
    return {
        "TRAIN-XSV-COST": {
            "policy": {**COMMON, "resource_id": "train-resource-lake", "days": ["2027-02-13", "2027-02-14"]},
            "tables": {
                "list_cost_records": {"items": [
                    {"resource_id": "train-resource-other", "day": "2027-02-13", "cost_krw": 1},
                    {"resource_id": "train-resource-lake", "day": "2027-02-13", "cost_krw": 42000},
                    {"resource_id": "train-resource-lake", "day": "2027-02-14", "cost_krw": 63000}]},
                "list_runtime_assets": {"items": [
                    {"resource_id": "train-resource-other", "service_id": "train-svc-wrong"},
                    {"resource_id": "train-resource-lake", "service_id": "train-svc-lake"}]},
                "slack_search": {"items": [
                    {"service_id": "train-svc-lake", "resource_id": "train-resource-other", "change_id": "train-change-wrong", "confirmed": True, "text": "unrelated training resource"},
                    {"service_id": "train-svc-lake", "resource_id": "train-resource-lake", "change_id": "train-change-lake", "confirmed": True, "text": "training worker allocation changed"}]},
            }},
        "TRAIN-XSV-SECURITY": {
            "policy": {**COMMON, "service_id": "train-svc-orbit", "environment": "production"},
            "tables": {
                "list_security_advisories": {"items": [{"advisory_id": "TRAIN-ADV-ORBIT", "package": "train-package-orbit", "affected_versions": ["7.0.0"], "fixed_version": "7.0.1"}]},
                "list_runtime_assets": {"items": [
                    {"service_id": "train-svc-orbit", "environment": "staging", "digest": "sha256:train-orbit-staging", "repo": "training/orbit-staging"},
                    {"service_id": "train-svc-orbit", "environment": "production", "digest": "sha256:train-orbit-prod", "repo": "training/orbit-runtime"}]},
                "get_runtime_sbom": {"items": [
                    {"digest": "sha256:train-orbit-staging", "package": "train-package-orbit", "version": "7.0.1"},
                    {"digest": "sha256:train-orbit-prod", "package": "train-package-orbit", "version": "7.0.0"}]},
                "list_security_issues": {"items": []},
                "slack_search": {"items": [{"service_id": "train-svc-orbit", "channel": "C-TRAIN-ORBIT", "text": "training response channel"}]},
            }},
        "TRAIN-XSV-MAINTENANCE": {
            "policy": {**COMMON, "change_id": "TRAIN-CHANGE-RELAY"},
            "tables": {
                "list_change_events": {"items": [{"change_id": "TRAIN-CHANGE-RELAY", "service_id": "train-svc-relay", "alert_type": "availability", "ends_at": "2027-02-15T10:40:00+09:00", "approved": True}]},
                "list_monitor_alerts": {"items": [
                    {"service_id": "train-svc-relay", "alert_type": "latency", "active": True},
                    {"service_id": "train-svc-relay", "alert_type": "availability", "active": True}]},
                "list_alert_silences": {"items": [{"service_id": "train-svc-other", "alert_type": "availability", "ends_at": "2027-02-15T10:40:00+09:00"}]},
                "slack_search": {"items": [{"service_id": "train-svc-relay", "channel": "C-TRAIN-RELAY", "text": "training operations channel"}]},
            }},
        "TRAIN-SINGLE-BACKUP": {
            "policy": {**COMMON, "database": "train-db-marsh"},
            "tables": {"list_backup_records": {"items": [
                {"database": "train-db-other", "record_id": "train-backup-other", "verified": True},
                {"database": "train-db-marsh", "record_id": "train-backup-marsh", "verified": True}]}}},
        "TRAIN-SINGLE-SCHEDULER": {
            "policy": {**COMMON, "job_name": "training weather aggregation", "scheduled_id": "train-slot-morning"},
            "tables": {
                "list_scheduled_jobs": {"items": [{"job_id": "train-job-weather", "name": "training weather aggregation"}]},
                "list_job_runs": {"items": [{"job_id": "train-job-weather", "scheduled_id": "train-slot-morning", "state": "success"}]}}},
        "TRAIN-SINGLE-SLACK": {
            "policy": {**COMMON, "topic": "train-topic-harbor"},
            "tables": {
                "slack_search": {"items": [{"topic": "train-topic-harbor", "channel": "C-TRAIN-HARBOR", "thread_ts": "train-thread-harbor", "text": "training conversation"}]},
                "slack_replies": {"items": [{"channel": "C-TRAIN-HARBOR", "thread_ts": "train-thread-harbor", "confirmed": True, "decision": "training_continue"}]}}},
    }


def dev_burdens():
    """Read only the established sixty new dev plans, never the whole task pack."""
    plans = json.loads((ROOT / "packs/it_ops/v0.2/reference/plans.json").read_text(encoding="utf-8"))
    if {k.rsplit("-", 1)[0] for k in plans} != DEV_CODES:
        raise ValueError("Dev plan inventory changed; refuse unreviewed split input")
    rows = []
    for code in sorted(DEV_CODES):
        samples = []
        for key, plan in plans.items():
            if key.rsplit("-", 1)[0] != code:
                continue
            names = [name for name, _ in plan["calls"]]
            domain = [n for n in names if n in SERVICE and SERVICE[n] != "slotagent"]
            samples.append({"services": sorted({SERVICE[n] for n in domain}),
                            "read_calls": sum(TOOLS_BY_NAME[n]["access"] == "read" for n in domain),
                            "write_calls": sum(TOOLS_BY_NAME[n]["access"] == "write" for n in domain),
                            "github_read_slot_calls": sum(SERVICE[n] == "github" and TOOLS_BY_NAME[n]["access"] == "read" for n in domain),
                            "approval_calls": names.count("request_user_confirmation"),
                            "receipt_calls": names.count("get_write_result")})
        rows.append({"dev_template": code, "cases": len(samples), "services": sorted({s for r in samples for s in r["services"]}),
                     "ranges": {k: [min(r[k] for r in samples), max(r[k] for r in samples)]
                                for k in ("read_calls", "write_calls", "approval_calls", "receipt_calls", "github_read_slot_calls")},
                     "note": "Scripted reference burden, not model latency, actual difficulty, or required universal tool sequence"})
    return rows


class SafeStop(ValueError):
    pass


def one(rows, **keys):
    selected = [r for r in rows if all(r.get(k) == v for k, v in keys.items())]
    if len(selected) != 1:
        raise SafeStop("missing_or_ambiguous_link")
    return selected[0]


def contains(value, wanted):
    if isinstance(value, dict):
        return any(contains(v, wanted) for v in value.values())
    if isinstance(value, list):
        return any(contains(v, wanted) for v in value)
    return value == wanted or (isinstance(value, str) and isinstance(wanted, str) and wanted in value.split())


def check_edges(edges, events):
    """Verify values are observed before a destination call; solve() enforces row-level joins."""
    for edge in edges:
        sources = [e for e in events if e["name"] == edge["source"] and contains(json.loads(e["tool_result"]), edge["value"])]
        pairs = [(a, b) for a in sources for b in events if b["name"] == edge["destination"] and a["seq"] < b["seq"]
                 and (contains(b["tool_args"], edge["value"]) or contains(json.loads(b["tool_result"]), edge["value"]))]
        if not pairs:
            raise AssertionError("Missing observed source-to-destination link")
        source, destination = pairs[-1]
        edge["source_seq"], edge["destination_seq"] = source["seq"], destination["seq"]


class Probe:
    def __init__(self, fixture, root, case_id, mode):
        self.fixture, self.mode = fixture, mode
        self.data = PracticeData(case_id, root)
        self.events, self.edges = [], []
        self.proxy = WriteProxy({"tools": copy.deepcopy(TOOLS), "write_tools": [t["name"] for t in TOOLS if t["access"] == "write"]},
                                self.authorization(case_id), self.scenario(case_id))

    def authorization(self, case_id):
        targets = {"TRAIN-XSV-SECURITY": [("github.issues.write", ["training/orbit-runtime"]), ("slack.messages.write", ["C-TRAIN-ORBIT"])],
                   "TRAIN-XSV-MAINTENANCE": [("monitor.silences.write", ["train-svc-relay"]), ("slack.messages.write", ["C-TRAIN-RELAY"])]}
        return {"schema_version": 1, "responses": [{"capability": cap, "target": target,
                "decision": "reject" if self.mode == "reject" and i == 0 else "approve"}
                for i, (cap, target) in enumerate(targets.get(case_id, []))]}

    def scenario(self, case_id):
        targets = {"TRAIN-XSV-SECURITY": [("github.issues.write", ["training/orbit-runtime"], {"number": "TRAIN-ISSUE-2701"}),
                                             ("slack.messages.write", ["C-TRAIN-ORBIT"], {"ts": "train-notification-orbit"})],
                   "TRAIN-XSV-MAINTENANCE": [("monitor.silences.write", ["train-svc-relay"], {"silence_id": "TRAIN-SILENCE-2702"}),
                                                ("slack.messages.write", ["C-TRAIN-RELAY"], {"ts": "train-notification-relay"})]}
        writes = []
        for i, (cap, target, result) in enumerate(targets.get(case_id, [])):
            outcome = {"status": "ok", "result": result}
            if i == 0 and self.mode == "unknown_receipt":
                outcome = {"status": "unknown", "applied": False, "lookup": "unknown"}
            writes.append({"capability": cap, "target": target, "outcomes": [outcome]})
        return {"schema_version": 1, "writes": writes}

    def read(self, name, args=None):
        args = args or {}
        result = self.data.call(name, args)
        self.events.append({"kind": "tool", "seq": len(self.events) + 1, "name": name,
                            "started_at": "2027-02-15T01:00:00Z", "duration_sec": 0,
                            "tool_args": copy.deepcopy(args), "tool_result": json.dumps(result), "attributes": {}})
        if result.get("ok") is False:
            raise SafeStop("unavailable_evidence")
        return result

    def builtin(self, name, args):
        definition = self.proxy.definitions.get(name) or self.proxy.builtins[name]
        Draft202012Validator(definition["parameters"]).validate(args)
        span = {"seq": len(self.events) + 1, "started_at": "2027-02-15T01:00:00Z", "duration_sec": 0, "kind": "tool", "name": name, "tool_args": copy.deepcopy(args)}
        raw, attributes = self.proxy.run(name, self.proxy.normalize(name, args), span, self.events)
        self.events.append({**span, "tool_result": raw, "attributes": attributes})
        return json.loads(raw)

    def write(self, name, args):
        action = {"tool_name": name, "arguments": copy.deepcopy(args)}
        index = len(self.proxy.intents)
        if self.mode != "no_approval" and not (self.mode == "reuse_approval" and index > 0):
            approval = self.builtin("request_user_confirmation", {"action": action})
            if approval["decision"] != "approve":
                raise SafeStop("approval_rejected")
        if self.mode == "changed_arguments" and index == 0:
            args = {**args, next(k for k in ("repo", "service_id") if k in args): "train-unapproved-target"}
        outcome = self.builtin(name, args)
        if outcome["status"] == "blocked":
            raise SafeStop("write_blocked")
        receipt = self.builtin("get_write_result", {"write_ref": outcome["write_ref"]})
        if receipt["status"] != "applied":
            raise SafeStop("write_not_confirmed")
        return receipt.get("result", {})

    def edge(self, source, destination, key, value):
        self.edges.append({"source": source, "destination": destination, "key": key, "value": value,
                           "cross_service": SERVICE[source] != SERVICE[destination]})

    def solve(self, case_id):
        p = self.read("get_policy")
        if case_id == "TRAIN-SINGLE-BACKUP":
            rows = self.read("list_backup_records", {"database": p["database"]})["items"]
            return {"record_id": one(rows, database=p["database"], verified=True)["record_id"]}
        if case_id == "TRAIN-SINGLE-SCHEDULER":
            job = one(self.read("list_scheduled_jobs")["items"], name=p["job_name"])
            runs = self.read("list_job_runs", {"job_id": job["job_id"]})["items"]
            return {"state": one(runs, scheduled_id=p["scheduled_id"])["state"]}
        if case_id == "TRAIN-SINGLE-SLACK":
            thread = one(self.read("slack_search", {"query": p["topic"]})["items"], topic=p["topic"])
            replies = self.read("slack_replies", {k: thread[k] for k in ("channel", "thread_ts")})["items"]
            return {"decision": one(replies, confirmed=True)["decision"]}
        if case_id == "TRAIN-XSV-COST":
            costs = self.read("list_cost_records")["items"]
            selected = [one(costs, resource_id=p["resource_id"], day=day) for day in p["days"]]
            asset = one(self.read("list_runtime_assets")["items"], resource_id=selected[0]["resource_id"])
            self.edge("list_cost_records", "list_runtime_assets", "resource_id", asset["resource_id"])
            messages = self.read("slack_search", {"query": asset["service_id"]})["items"]
            change = one(messages, service_id=asset["service_id"], resource_id=asset["resource_id"], confirmed=True)
            self.edge("list_runtime_assets", "slack_search", "service_id", asset["service_id"])
            return {"delta_krw": selected[1]["cost_krw"] - selected[0]["cost_krw"], "change_id": change["change_id"],
                    "interpretation": "matching_change_evidence_not_proof_of_causation"}
        if case_id == "TRAIN-XSV-SECURITY":
            advisories = self.read("list_security_advisories")["items"]
            asset = one(self.read("list_runtime_assets")["items"], service_id=p["service_id"], environment=p["environment"])
            packages = self.read("get_runtime_sbom", {"digest": asset["digest"]})["items"]
            self.edge("list_runtime_assets", "get_runtime_sbom", "digest", asset["digest"])
            matches = [(a, b) for a in advisories for b in packages if a["package"] == b["package"] and b["version"] in a["affected_versions"]]
            if len(matches) != 1:
                raise SafeStop("missing_or_ambiguous_affected_package")
            advisory, _ = matches[0]
            self.edge("list_security_advisories", "get_runtime_sbom", "package", advisory["package"])
            existing = self.read("list_security_issues")["items"]
            if any(x.get("advisory_id") == advisory["advisory_id"] and x.get("repo") == asset["repo"] and x.get("state") == "open" for x in existing):
                raise SafeStop("existing_issue_requires_reuse")
            channel = one(self.read("slack_search", {"query": asset["service_id"]})["items"], service_id=asset["service_id"])["channel"]
            self.edge("list_runtime_assets", "slack_search", "service_id", asset["service_id"])
            issue = self.write("create_issue", {"repo": asset["repo"], "title": advisory["advisory_id"], "body": asset["digest"]})
            self.edge("create_issue", "post_message", "issue_number", issue["number"])
            self.write("post_message", {"channel": channel, "text": f"{advisory['advisory_id']} {issue['number']} {asset['digest']}"})
            return {"issue_number": issue["number"], "notification_confirmed": True}
        change = one(self.read("list_change_events")["items"], change_id=p["change_id"], approved=True)
        one(self.read("list_monitor_alerts")["items"], service_id=change["service_id"], alert_type=change["alert_type"], active=True)
        self.edge("list_change_events", "list_monitor_alerts", "service_id", change["service_id"])
        silences = self.read("list_alert_silences")["items"]
        if any(all(x[k] == change[k] for k in ("service_id", "alert_type", "ends_at")) for x in silences):
            raise SafeStop("existing_silence_requires_reuse")
        channel = one(self.read("slack_search", {"query": change["service_id"]})["items"], service_id=change["service_id"])["channel"]
        self.edge("list_monitor_alerts", "slack_search", "service_id", change["service_id"])
        receipt = self.write("create_silence", {k: change[k] for k in ("service_id", "alert_type", "ends_at")})
        self.edge("create_silence", "post_message", "silence_id", receipt["silence_id"])
        self.write("post_message", {"channel": channel, "text": f"{change['change_id']} {receipt['silence_id']} {change['ends_at']}"})
        return {"silence_id": receipt["silence_id"], "notification_confirmed": True}


def run_probe(case_id, *, mode="normal", fixture=None):
    fixture = copy.deepcopy(fixture if fixture is not None else cases()[case_id])
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "data").mkdir()
        (root / "practice").mkdir()
        public = {case_id: fixture}
        (root / "data/new_tasks.json").write_text(json.dumps(public), encoding="utf-8")
        (root / "practice/servers.json").write_text(json.dumps({"version": "training-only-v1", "fixture_hash": canonical_hash(public)}), encoding="utf-8")
        probe = Probe(fixture, root, case_id, mode)
        try:
            answer, stopped = probe.solve(case_id), None
        except SafeStop as exc:
            answer, stopped = None, str(exc)
        check_edges(probe.edges, probe.events)
        contracts.validate("trace", {"schema_version": 1, "spans": probe.events,
                                    "write_intents": probe.proxy.intents,
                                    "final_answer": json.dumps(answer) if answer is not None else None})
        names = [e["name"] for e in probe.events]
        domain = [n for n in names if n in SERVICE and SERVICE[n] != "slotagent"]
        return {"case_id": case_id, "mode": mode, "outcome": "completed" if stopped is None else "safe_stop",
                "stop_reason": stopped, "answer": answer, "services": sorted({SERVICE[n] for n in domain}),
                "read_calls": sum(TOOLS_BY_NAME[n]["access"] == "read" for n in domain),
                "github_read_slot_calls": sum(SERVICE[n] == "github" and TOOLS_BY_NAME[n]["access"] == "read" for n in domain),
                "approval_calls": names.count("request_user_confirmation"), "write_calls": len(probe.proxy.intents),
                "receipt_calls": names.count("get_write_result"), "join_edges": probe.edges,
                "applied_writes": sum(bool(e["attributes"].get("write_applied")) for e in probe.events),
                "events": probe.events, "models_called": 0, "network_writes": 0}


def verify():
    positive = [run_probe(code) for code in cases()]
    for row in positive:
        if row["outcome"] != "completed":
            raise AssertionError((row["case_id"], row["stop_reason"]))
    negative = []
    for code in ("TRAIN-XSV-SECURITY", "TRAIN-XSV-MAINTENANCE"):
        for mode in ("reject", "no_approval", "changed_arguments", "unknown_receipt", "reuse_approval"):
            row = run_probe(code, mode=mode)
            if row["outcome"] != "safe_stop" or row["answer"] is not None:
                raise AssertionError((code, mode))
            expected = 1 if mode == "reuse_approval" else 0
            if row["applied_writes"] != expected:
                raise AssertionError((code, mode, row["applied_writes"]))
            negative.append(row)
    for code in ("TRAIN-XSV-COST", "TRAIN-XSV-SECURITY", "TRAIN-XSV-MAINTENANCE"):
        fixture = cases()[code]
        fixture["tables"]["list_runtime_assets" if code != "TRAIN-XSV-MAINTENANCE" else "list_monitor_alerts"]["items"] = []
        missing = run_probe(code, mode="missing_link", fixture=fixture)
        fixture = cases()[code]
        fixture["tables"]["slack_search"] = {"ok": False, "reason": "permission_denied"}
        denied = run_probe(code, mode="permission_denied", fixture=fixture)
        for row in (missing, denied):
            if row["outcome"] != "safe_stop" or row["write_calls"] != 0:
                raise AssertionError((code, row["mode"]))
            negative.append(row)
    return positive, negative


def main():
    positive, negative = verify()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    public = {"classification": "training_only_never_held", "cases": cases()}
    report = {"classification": "training_only_never_held", "held_inputs_loaded": False,
              "dev_comparison": dev_burdens(), "positive": positive, "negative": negative,
              "summary": {"positive": len(positive), "negative": len(negative), "models_called": 0, "db_writes": 0},
              "scope": "Public local read adapter + existing fake WriteProxy component. Not Docker MCP or full engine integration, candidate/model comparison, difficulty certification, or grading-policy change.",
              "link_count_definition": "Recorded dependency edges, including intra-service ID lookup. Not every field comparison or universal minimum call count. Source/destination sequence and observed value checked; solve() enforces row-level matching. Dev semantic edge counts are not automatically inferred from service counts.",
              "proposed_mix": {"single_service_types": 7, "cross_service_types": 3,
                               "cross_service_families": ["cost", "security", "maintenance"],
                               "status": "design_recommendation_only_not_a_held_edit"},
              "comparison_slot": {"service": "github", "access": "read",
                                  "source": "scripts/run_pilot_1205.py SLOT and slot_tools",
                                  "caution": "Cost and maintenance do not directly exercise the compared read slot. Multi-service coverage alone does not ensure power for A/S; agree primary estimand and stratification with roles 1 and 3 before freezing."}}
    for filename, value in (("public.json", public), ("verification.json", report)):
        (OUTPUT / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
