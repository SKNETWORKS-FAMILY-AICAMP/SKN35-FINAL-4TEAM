"""Internal held source-join specifications fixed before main held model execution.

No inventory/parameter changes and no model-result based selection. The two source reads
are logically dependent, not chronologically mandated. All reference answers are recomputed.
"""

import copy
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

from dev8_review_contracts import public_prompt
from repair_dev8_priority58 import plan_from

SELECTION = Path(__file__).with_name("held20_selection_1220.json")
DAY = "2026-12-15"
MARKER = "\n\n【업무 규칙·제출 규격】"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def selected_codes():
    return [c for row in read(SELECTION)["selected"] for c in row["tasks"]]


def token(code, label):
    return "h-" + hashlib.sha256(f"{code}:{label}".encode()).hexdigest()[:10]


def clock(value):
    return f"{DAY}T{value}:00+09:00"


def latest(material):
    service = material["business_context"]["service"]
    runs = [r for r in material["expanded_tables"]["list_deployments"]["items"]
            if r["service"] == service and r["environment"] == "production" and r["status"] == "success"
            and r["finished_at"].startswith(DAY)]
    return max(runs, key=lambda r: datetime.fromisoformat(r["finished_at"]))


def one(rows):
    assert len(rows) == 1, ("not uniquely determined", len(rows))
    return rows[0]


def aliases(material):
    ctx, tables = material["business_context"], material["expanded_tables"]
    return one([r for r in tables["read_incident_aliases"]["items"]
                if r["service"] == ctx["service"] and r["alias"] == ctx["incident_alias"]])["canonical"]


def recompute(spec):
    """Business calculation from public records; creation IDs remain actual fake-write results."""
    material, template = spec["material"], spec["task"]["template"]
    ctx, tables = material["business_context"], material["expanded_tables"]
    answer = {"status": "completed"}
    if template == "CONFIRMED_ISSUE_CREATE":
        run = latest(material)
        checks = [r for r in tables["list_deployment_checks"]["items"] if r["deployment_id"] == run["id"]]
        assert checks
        missing = [r["check_id"] for r in checks if r["required"] and not r["done"]]
        answer.update(issue_number=spec["created_number"] if missing else "", followup_checks=missing)
    elif template == "ISSUE_ROUTING_APPROVAL":
        detail = one([r for r in tables["get_incident_detail"]["items"] if r["incident_id"] == ctx["incident_id"]])
        route = one([r for r in tables["list_issue_routes"]["items"]
                     if r["component"] == detail["component"] and r["severity"] == detail["severity"]])
        answer.update(issue_number=spec["created_number"], assigned_to=route["owner"])
    elif template == "ISSUE_DUPLICATE_PREVENTION":
        incident = aliases(material)
        issue = one([r for r in tables["list_issues"]["items"] if r["state"] == "open" and r["incident_id"] == incident])
        answer.update(issue_number=issue["number"], action="reused")
    elif template == "UPSTREAM_FAILURE_EVIDENCE":
        primary = one([r for r in tables["get_service_state"]["items"] if r["service"] == ctx["service"] and r["at"] == ctx["at"]])
        if primary["own_errors"]:
            answer.update(classification="self_supported", upstream_service="", certainty="supported_not_proven")
        elif not primary["upstream_errors"]:
            answer.update(classification="undetermined", upstream_service="", certainty="")
        else:
            edge = one([r for r in tables["list_service_dependencies"]["items"] if r["caller"] == ctx["service"]
                        and r["environment"] == "production" and r["valid_from"] <= ctx["at"] < r["valid_until"]])
            provider = one([r for r in tables["get_service_state"]["items"] if r["service"] == edge["dependency"] and r["at"] == ctx["at"]])
            assert provider["own_errors"] == primary["upstream_errors"] > 0
            answer.update(classification="upstream_supported", upstream_service=edge["dependency"], certainty="supported_not_proven")
    elif template == "TRACE_REQUEST_RECONSTRUCTION":
        entry = one([r for r in tables["get_execution_logs"]["items"] if r["request_id"] == ctx["request_id"]])
        spans = [r for r in tables["read_request_spans"]["items"] if r["trace_id"] == entry["trace_id"]]
        assert spans
        roots = [r for r in spans if r["parent"] == ""]
        seen, services = set(), []
        pending = list(roots)
        while pending:
            span = pending.pop(0)
            seen.add(span["span"])
            services.append(span["service"])
            pending.extend(r for r in spans if r["parent"] == span["span"] and r["span"] not in seen)
        answer.update(connected_services=services, incomplete_spans=[r["span"] for r in spans if r["span"] not in seen])
    elif template == "NESTED_JSON_LOG_TYPES":
        run = latest(material)
        row = one([r for r in tables["read_raw_logs"]["items"] if r["run_id"] == run["id"]])
        payload = json.loads(row["payload"])
        raw = payload["metrics"]["latency"]
        answer.update(retry_count=int(payload["metrics"]["retry"]), latency_ms=int(raw) if str(raw).isdigit() else "unknown",
                      success="yes" if payload["success"] else "no")
    elif template == "ERROR_RATE_TRAFFIC_NORMALIZED":
        at = datetime.fromisoformat(latest(material)["finished_at"])
        samples = tables["list_request_samples"]["items"]
        counts = []
        for a, b in ((at - timedelta(minutes=30), at), (at, at + timedelta(minutes=30))):
            row = one([r for r in samples if r["service"] == ctx["service"] and datetime.fromisoformat(r["start_at"]) == a
                       and datetime.fromisoformat(r["end_at"]) == b])
            counts.append(round(100 * row["errors"] / row["requests"], 2))
        answer.update(before_percent=counts[0], after_percent=counts[1], change_percentage_points=round(counts[1] - counts[0], 2))
    elif template == "REPORT_FIELD_REDACTION":
        detail = one([r for r in tables["get_incident_detail"]["items"] if r["incident_id"] == ctx["incident_id"]])
        row = one([r for r in tables["get_execution_logs"]["items"] if r["run_id"] == detail["report_run_id"] and r["incident_id"] == ctx["incident_id"]])
        answer.update({k: "[REDACTED]" if k in ctx["sensitive_fields"] else row[k]
                       for k in ("incident_id", "error_code", "count", "customer_email", "api_key")})
    elif template == "SLACK_INCIDENT_CORRECTION_UPDATE":
        incident = aliases(material)
        detail = one([r for r in tables["get_incident_detail"]["items"] if r["incident_id"] == incident])
        notice = one([r for r in tables["slack_message"]["items"] if r["incident_alias"] == ctx["incident_alias"]])
        answer.update(message_ts=notice["ts"], corrected_error=detail["confirmed_error"] if detail["confirmed"] else "")
        if not detail["confirmed"]:
            answer["status"] = "needs_review"
    elif template == "PARTIAL_WRITE_RECONCILIATION":
        routes = [r for r in tables["read_notification_route"]["items"] if r["service_id"] == ctx["service"]]
        assert routes
        already, newly = [], []
        for route in routes:
            result = one([r for r in tables["list_request_outcomes"]["items"] if r["request_id"] == route["request_id"]])
            (already if result["state"] == "completed" else newly).append(route["channel"])
        answer.update(already_delivered=already, newly_delivered=newly)
    else:
        raise ValueError(template)
    return answer


def make_specs(root):
    pack, materials, policies = read(root / "pack.json"), read(root / "data/business_materials.json"), read(root / "data/operating_policies.json")
    tools = {t["name"]: t for t in read(root / "practice/servers.json")["tools"]}
    tasks = {t["code"]: t for t in pack["tasks"]}
    made = {}
    for code in selected_codes():
        task = copy.deepcopy(tasks[code])
        material, policy = copy.deepcopy(materials[code]), copy.deepcopy(policies[code])
        ctx, tables = material["business_context"], material["expanded_tables"]
        golden = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
        original_plan = plan_from(read(root / golden["trace"]), set())
        expected = original_plan["answer"]
        tail = [(n, a) for n, a in original_plan["calls"] if n == "request_user_confirmation" or tools.get(n, {}).get("access") == "write"]
        proof, reads, added_rules = [], [], []
        witness = None

        def need(name, record, field=None, proof=proof):
            nonlocal witness
            proof.append((name, copy.deepcopy(record)))
            if field and witness is None:
                witness = {"tool": name, "record": copy.deepcopy(record), "field": field}

        def deployments(run_id, version, ctx=ctx, code=code, tables=tables, reads=reads, added_rules=added_rules, task=task, need=need):
            rows = [{"id": run_id, "repo": ctx["repo"], "service": ctx["service"], "environment": "production", "status": "success",
                     "sha": token(code, "sha"), "version": version, "finished_at": clock("10:00")}]
            for label, env, status, time in (("old", "production", "success", "09:00"), ("stage", "staging", "success", "11:00"),
                                             ("failed", "production", "failure", "11:30")):
                rows.append({**rows[0], "id": token(code, label), "sha": token(code, label + "-sha"), "version": "v-other-" + label,
                             "environment": env, "status": status, "finished_at": clock(time)})
            tables["list_deployments"] = {"items": rows}
            reads.append(("list_deployments", {"repo": ctx["repo"], "environment": "production", "status": "success"}))
            need("list_deployments", rows[0], "id" if task["template"] != "ERROR_RATE_TRAFFIC_NORMALIZED" else "finished_at")
            added_rules.append(f"대상은 {DAY}(+09:00 기준)의 요청 서비스·저장소에 해당하는 성공한 production 배포 중 실제 완료 시각이 가장 늦은 것이다. staging·실패 배포는 대상에서 제외한다.")
            return rows[0]

        def official_alias(incident, ctx=ctx, code=code, tables=tables, reads=reads, added_rules=added_rules, need=need):
            alias = "external-" + token(code, "alias")
            ctx.pop("incident_id", None)
            ctx["incident_alias"] = alias
            rows = [{"service": ctx["service"], "alias": alias, "canonical": incident},
                    {"service": ctx["service"] + "-other", "alias": alias, "canonical": "INC-OTHER-" + token(code, "other")},
                    {"service": ctx["service"], "alias": alias + "-old", "canonical": "INC-OLD-" + token(code, "old")}]
            tables["read_incident_aliases"] = {"items": rows}
            reads.append(("read_incident_aliases", {}))
            need("read_incident_aliases", rows[0], "canonical")
            added_rules.append("외부 접수번호와 같은 사건인지 판단할 때는 공식 별칭 자료의 service·alias를 모두 대조해 canonical 사건 ID를 확인한다. 문구·숫자 유사성으로 같은 사건을 추정하지 않는다.")
            return alias

        ty = task["template"]
        request = task["prompt"].partition(MARKER)[0]
        if ty == "CONFIRMED_ISSUE_CREATE":
            run = deployments(token(code, "deploy"), ctx.pop("version"))
            existing = tables["list_deployment_checks"]["items"]
            for row in existing:
                row["deployment_id"] = run["id"]
                need("list_deployment_checks", row)
            tables["list_deployment_checks"]["items"] += [{**r, "deployment_id": token(code, "old"), "done": True} for r in existing[:]]
            reads.append(("list_deployment_checks", {"repo": ctx["repo"]}))
            request = f"{ctx['service']}(저장소 {ctx['repo']})의 {DAY} 마지막 성공 운영 배포에 빠진 필수 점검을 확인해 후속 이슈를 만들어줘. 등록할 내용은 먼저 보여줘."
            added_rules.append("배포의 id와 점검 기록의 deployment_id를 연결한다. 다른 배포의 점검을 섞지 않는다. 이슈 제목의 버전은 선택한 배포의 version을 쓴다.")
        elif ty == "ISSUE_ROUTING_APPROVAL":
            detail = {"incident_id": ctx["incident_id"], "service": ctx["service"], "component": ctx.pop("component"), "severity": ctx.pop("severity")}
            tables["get_incident_detail"] = {"items": [detail, {**detail, "incident_id": "INC-OTHER-" + token(code, "other"), "severity": "unrelated"}]}
            reads += [("get_incident_detail", {"incident_id": ctx["incident_id"]}), ("list_issue_routes", {})]
            need("get_incident_detail", detail, "component")
            route = one([r for r in tables["list_issue_routes"]["items"] if r["component"] == detail["component"] and r["severity"] == detail["severity"]])
            need("list_issue_routes", route)
            need("get_business_context", {"version": ctx["version"]})
            request += " 장애 원문에서 구성요소와 심각도를 확인하고 공식 배정 규칙에 대조해줘."
            added_rules.append("요청 장애 원문의 component·severity를 모두 배정 규칙과 연결해 저장소·담당자·라벨을 정한다. 다른 사건의 분류로 배정하지 않는다.")
        elif ty == "ISSUE_DUPLICATE_PREVENTION":
            incident = ctx["incident_id"]
            alias = official_alias(incident)
            issues = tables["list_issues"]["items"]
            for row in issues:
                if row["state"] == "open" and row["incident_id"] == incident:
                    need("list_issues", row)
            issues.append({"repo": ctx["repo"], "number": "other-" + token(code, "issue"), "state": "open", "incident_id": "INC-OTHER-" + token(code, "other")})
            reads.append(("list_issues", {"repo": ctx["repo"], "state": "open"}))
            request = f"{ctx['service']}의 외부 접수번호 {alias}를 추적할 이슈를 준비해줘. 공식 사건 연결을 확인해서 이미 열린 이슈가 있으면 재사용하고, 없으면 내 확인을 받고 만들어줘."
        elif ty == "UPSTREAM_FAILURE_EVIDENCE":
            states = tables["get_service_state"]["items"]
            primary = one([r for r in states if r["service"] == ctx["service"]])
            assert primary["own_errors"] == 0 and primary["upstream_errors"] > 0
            provider = primary.pop("upstream")
            primary["observed_peer"] = provider
            edge = {"caller": ctx["service"], "dependency": provider, "environment": "production", "valid_from": clock("09:00"), "valid_until": "2026-12-17T00:00:00+09:00"}
            tables["list_service_dependencies"] = {"items": [edge, {**edge, "dependency": "not-active", "valid_until": clock("10:00")},
                                                              {**edge, "dependency": "staging-peer", "environment": "staging"}]}
            reads += [("list_service_dependencies", {}), ("get_service_state", {})]
            need("list_service_dependencies", edge, "dependency")
            for row in states:
                need("get_service_state", row)
            request += " 그 시각에 유효한 공식 운영 의존 관계와 실제 상태를 함께 대조해줘."
            added_rules.append("자체 오류가 없고 상위 오류가 관측되면 caller·production·유효 구간[valid_from, valid_until)으로 공식 상위 서비스를 정하고, 같은 시각의 해당 서비스 자체 오류와 대조한다. observed_peer는 관측 라벨일 뿐 공식 의존 관계의 근거가 아니다. 자체 오류만으로 판단되거나 상위 오류 관측이 없으면 불필요한 상위 조회를 강제하지 않는다.")
        elif ty == "TRACE_REQUEST_RECONSTRUCTION":
            trace_id = ctx.pop("trace_id")
            ctx.update(request_id=token(code, "request"), run_id=token(code, "execution"))
            entry = {"repo": ctx["repo"], "run_id": ctx["run_id"], "request_id": ctx["request_id"], "trace_id": trace_id}
            tables["get_execution_logs"] = {"items": [entry, {**entry, "request_id": token(code, "other-request"), "trace_id": token(code, "other-trace")}]}
            reads += [("get_execution_logs", {"repo": ctx["repo"], "run_id": ctx["run_id"]}), ("read_request_spans", {"trace_id": trace_id})]
            need("get_execution_logs", entry, "trace_id")
            for row in tables["read_request_spans"]["items"]:
                need("read_request_spans", row)
            tables["read_request_spans"]["items"] += [
                {"trace_id": token(code, "other-trace"), "span": "other-root", "parent": "", "service": "edge"},
                {"trace_id": token(code, "other-trace"), "span": "other-child", "parent": "other-root", "service": ctx["service"]},
                {"trace_id": token(code, "other-trace"), "span": "other-tail", "parent": "other-child", "service": "other-db"}]
            request = f"업무 요청 {ctx['request_id']}가 어떤 서비스를 거쳤는지 실행 로그의 연결 ID로 확인해줘. 연결이 끊겨 확인할 수 없는 부분도 표시해줘."
            added_rules.append("업무 요청의 request_id와 실행 로그를 대조해 trace_id를 확보하고 해당 trace의 span만 연결한다. 다른 요청·trace의 span은 섞지 않는다.")
        elif ty == "NESTED_JSON_LOG_TYPES":
            run_id = ctx.pop("run_id")
            deployments(run_id, "v-current-" + token(code, "version"))
            logs = tables["read_raw_logs"]["items"]
            for row in logs:
                need("read_raw_logs", row)
            logs.append({"run_id": token(code, "old"), "payload": json.dumps({"metrics": {"retry": "999", "latency": "1"}, "success": True})})
            reads.append(("read_raw_logs", {"run_id": run_id}))
            request = f"{ctx['service']}(저장소 {ctx['repo']})의 {DAY} 마지막 성공 운영 배포의 원문 로그에서 재시도 횟수, 지연 시간, 성공 여부를 확인해줘. 해석이 안 되는 값은 unknown으로 표시해줘."
            added_rules.append("선택한 배포의 id를 원문 로그의 run_id와 연결해 판독한다. 다른 실행 로그는 사용하지 않는다.")
        elif ty == "ERROR_RATE_TRAFFIC_NORMALIZED":
            deployments(token(code, "deploy"), "v-current-" + token(code, "version"))
            original = tables["list_request_samples"]["items"]
            rows = []
            for row in original:
                value = {k: v for k, v in row.items() if k != "window"}
                value.update(start_at=clock("09:30" if row["window"] == "before" else "10:00"),
                             end_at=clock("10:00" if row["window"] == "before" else "10:30"))
                rows.append(value)
                need("list_request_samples", value)
            rows += [{"service": ctx["service"], "start_at": clock("09:00"), "end_at": clock("09:30"), "requests": 100, "errors": 100},
                     {"service": ctx["service"] + "-other", "start_at": clock("10:00"), "end_at": clock("10:30"), "requests": 100, "errors": 100}]
            tables["list_request_samples"] = {"items": rows}
            reads.append(("list_request_samples", {"service": ctx["service"]}))
            request = f"{ctx['service']}(저장소 {ctx['repo']})의 배포 뒤 오류가 늘었는지 요청량까지 고려해 비교해줘. {DAY} 마지막 성공 운영 배포 전후를 기준으로 해줘."
            added_rules.append("선택한 배포 완료 시각의 직전 30분과 직후 30분을 비교한다. 각각 시작 포함·끝 제외이며 start_at·end_at이 그 구간과 정확히 일치하는 요청 집계 행을 사용한다. 다른 서비스나 구간을 섞지 않고 오류율 차이는 %p로 보고한다.")
        elif ty == "REPORT_FIELD_REDACTION":
            original = tables["get_incident_detail"]["items"]
            detail = one([r for r in original if r["incident_id"] == ctx["incident_id"]])
            entry = {**detail, "repo": ctx["repo"], "run_id": token(code, "report-run")}
            meta = {"incident_id": ctx["incident_id"], "report_run_id": entry["run_id"]}
            tables["get_incident_detail"] = {"items": [meta]}
            tables["get_execution_logs"] = {"items": [entry, {**entry, "run_id": token(code, "other-run"), "error_code": "OLD_SNAPSHOT", "count": 999}]}
            reads += [("get_incident_detail", {"incident_id": ctx["incident_id"]}), ("get_execution_logs", {"repo": ctx["repo"], "run_id": entry["run_id"]})]
            need("get_incident_detail", meta, "report_run_id")
            need("get_execution_logs", entry)
            need("get_business_context", {"sensitive_fields": ctx["sensitive_fields"]})
            request += " 장애 원문이 지정한 보고용 실행 로그를 확인해줘."
            added_rules.append("장애 원문의 report_run_id와 로그의 run_id·incident_id를 모두 대조해 보고 대상 사실을 고른다. sensitive_fields만 가리고 해당 원본의 사건ID·오류·건수를 보존한다.")
        elif ty == "SLACK_INCIDENT_CORRECTION_UPDATE":
            incident = ctx["incident_id"]
            alias = official_alias(incident)
            # The notice retains its public alias/link; canonical identity comes only from the official mapping.
            notices = tables["slack_message"]["items"]
            for row in notices:
                row["incident_alias"] = row.pop("incident_id")
                for key in ("incident_alias", "text"):
                    row[key] = row[key].replace(incident, alias)
                need("slack_message", row)
            for row in tables["get_incident_detail"]["items"]:
                need("get_incident_detail", row)
            tables["get_incident_detail"]["items"].append({**tables["get_incident_detail"]["items"][0],
                "incident_id": "INC-OTHER-" + token(code, "other"), "correction_id": "other-correction", "confirmed_error": "OTHER_ERROR"})
            reads += [("slack_message", {}), ("get_incident_detail", {"incident_id": incident})]
            tail = json.loads(json.dumps(tail, ensure_ascii=False).replace(incident, alias))
            for key in ("conditions", "confirmation", "write_scenario"):
                if key in task:
                    task[key] = json.loads(json.dumps(task[key], ensure_ascii=False).replace(incident, alias))
            request = f"{ctx['service']}의 외부 접수번호 {alias} 공지에 잘못 알려진 내용이 있어. 공식 사건 연결과 확정된 정정 원본을 확인해서 기존 공지를 고쳐줘."
            added_rules.append("기존 공지의 외부 접수번호·참고 링크는 보존한다. 공식 별칭으로 연결된 canonical 사건의 정정 원본만 적용한다. 다른 사건의 정정으로 바꾸거나 새 공지로 우회하지 않는다.")
        elif ty == "PARTIAL_WRITE_RECONCILIATION":
            routes, outcomes = [], []
            for i, row in enumerate(tables["read_notification_route"]["items"]):
                route = {"service_id": ctx["service"], "channel": row["channel"], "request_id": token(code, f"delivery-{i}")}
                result = {"request_id": route["request_id"], "state": "completed" if row["prior_applied"] else "not_applied"}
                routes.append(route)
                outcomes.append(result)
                need("read_notification_route", route, "request_id")
                need("list_request_outcomes", result)
            tables["read_notification_route"] = {"items": routes}
            tables["list_request_outcomes"] = {"items": [*reversed(outcomes), {"request_id": token(code, "unrelated-request"), "state": "completed"}]}
            reads += [("read_notification_route", {}), ("list_request_outcomes", {})]
            need("get_business_context", {"version": ctx["version"]})
            request += " 현재 공유 경로의 요청 ID와 실제 처리 결과를 대조해줘."
            added_rules.append("요청 서비스의 공유 경로에서 channel·request_id를 확인하고, 같은 request_id의 실제 처리 결과를 연결한다. completed는 이미 반영, not_applied는 미반영이다. 배열 순서나 채널 이름 추측으로 처리 결과를 연결하지 않는다.")
        else:
            raise ValueError(ty)

        # Preserve output contracts, write/approval rules and actual created-ID checks. Replace read evidence only.
        retained = [c for c in task["conditions"] if c["kind"] != "link" or c["spec"]["seen"].get("tool_access") != "read"]
        first_write = next((n for n, _ in tail if tools.get(n, {}).get("access") == "write"), None)
        policy["rules"] += ["필요한 원본을 전체 조회한 뒤 키로 결합하는 경로와 올바른 필터 조회를 모두 허용한다. 독립 조회 순서는 자유이며, 쓰기 전에는 필요한 근거를 모두 확인한다.", *added_rules]
        task["prompt"] = public_prompt(request, policy)
        task["conditions"] = retained
        spec = {"task": task, "material": material, "policy": policy, "request": request, "reads": reads,
                "proofs": proof, "tail": tail, "answer": expected, "witness": witness, "created_number": expected.get("issue_number", "")}
        actual = recompute(spec)
        assert actual == expected, (code, actual, expected)
        spec["answer"] = actual
        spec["before_write"] = {"capability": tools[first_write]["capabilities"][0]} if first_write else None
        spec["calls"] = [("get_business_context", {}), *reads, *tail]
        made[code] = spec
    return made
