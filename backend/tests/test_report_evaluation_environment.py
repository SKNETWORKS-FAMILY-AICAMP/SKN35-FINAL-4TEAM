from unittest.mock import Mock

import pytest
from conftest import load

from slotagent.common.contracts import validate
from slotagent.reports import _evaluation_environment_premises, pdf
from slotagent.reports.local_customer import build_customer_summary


def test_transport_premises_distinguish_platform_http_and_customer_stdio(monkeypatch):
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        ("A", {"mcp_servers": [{"transport": "stdio"}]}, ["platform"]),
        ("B", {"mcp_servers": [{"transport": "http"}], "tools": [{"access": "write"}]}, ["runner"]),
        ("C", {"mcp_servers": [{}]}, ["runner"]),
        ("D", {}, ["platform"]),
    ]
    premises = _evaluation_environment_premises(conn, 9)
    assert any("A · stdio MCP: 연습용 서버 기준" in line for line in premises)
    assert any("B · HTTP MCP 포함: 고정 자료 아님" in line for line in premises)
    assert any("B · 표시된 판정은 현재 채점 규칙의 결과" in line for line in premises)
    assert any("B · 가상 쓰기" in line for line in premises)
    assert any("C · stdio MCP: 고객 실행 환경" in line for line in premises)
    assert any("D · MCP 평가 환경" in line for line in premises)
    assert any("평가 한계(G0)" in line for line in premises)
    assert conn.execute.call_args.args[1] == (9,)
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = premises
    validate("report_content", content)
    texts = []
    original = pdf.Paragraph

    def capture(text, *args, **kwargs):
        texts.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    assert pdf.render_report_pdf({"report_id": 1, "experiment_id": 9, "content": content}).startswith(b"%PDF-")
    assert all(texts.count(note) == 1 for note in premises)
    evidence = content["evidence"][0]["text"]
    # The PDF retains the complete environment premises in the interpretation section.
    assert texts.index("결과 해석 시 유의사항") < texts.index(premises[0])
    if evidence in texts:
        assert texts.index(premises[-1]) < texts.index(evidence)


def row(rep=1, **kwargs):
    return {"practice_environment": "customer_http", "grading_mode": "dev_rules_only",
            "pack_sha256": "a" * 64, "candidate": "A", "task_code": "Q1", "rep": rep,
            "run_outcome": "completed", "rule_success": True, "failure_reason": None,
            "trace": {"final_answer": "PRIVATE"}, "conditions": {"1": True}, **kwargs}


def test_customer_summary_preserves_uncertainty_and_does_not_publish_raw_data():
    summary = build_customer_summary([
        row(), row(2, rule_success=False, failure_reason="rule_failed"),
        row(3, run_outcome="env_error", rule_success=False),
        row(4, rule_success=False, failure_reason="truth_judge_required"),
        row(5, practice_environment="customer_stdio"),
        row(6, rule_success=False, failure_reason="data_not_frozen"),
        row(7, rule_success=False, failure_reason="outside_tool_used"),
    ])
    http, stdio = summary["groups"]
    assert [http[k] for k in ("total", "passed", "failed", "environment_error", "unresolved", "data_not_frozen", "outside_tool_used")] == [6, 1, 1, 1, 2, 1, 1]
    assert "고정 자료 아님" in http["environment_note"]
    assert stdio["passed"] == 1 and "고객 stdio 서버 기준" in stdio["environment_note"]
    assert "PRIVATE" not in str(summary) and "conditions" not in str(summary) and "verdict" not in summary


@pytest.mark.parametrize("rows", [[], [row(), row()], [row(practice_environment="local_pack_source")]])
def test_customer_summary_rejects_empty_duplicate_or_wrong_environment(rows):
    with pytest.raises(ValueError):
        build_customer_summary(rows)


def test_customer_gateway_result_is_consumed_directly(tmp_path):
    from test_eng_stdio_pack import ANSWER, run, write

    from slotagent.engine.eng_stdio_pack import StdioPack

    async def solve(mcp):
        await mcp.call_tool("list_issues", {"repo": "a"})
        await mcp.call_tool("submit_answer", ANSWER)

    result = run(StdioPack(write(tmp_path)), solve)
    group, = build_customer_summary([result])["groups"]
    assert group["environment"] == "customer_stdio" and group["passed"] == 1


def test_actual_customer_http_hold_is_not_reported_as_wrong_answer(tmp_path):
    from test_eng_http_mcp import serve
    from test_eng_stdio_pack import ANSWER, run, write

    from slotagent.engine.eng_stdio_pack import StdioPack

    async def solve(mcp):
        await mcp.call_tool("list_issues", {"repo": "a"})
        await mcp.call_tool("submit_answer", ANSWER)

    with serve() as (url, _, calls):
        pack = StdioPack(write(tmp_path, change=lambda data: data["servers"].update(customer={"url": url})))
        result = run(pack, solve)
        assert calls == [{"repo": "a"}]
    assert result["failure_reason"] == "data_not_frozen" and result["rule_success"] is False
    summary = build_customer_summary([result])
    group, = summary["groups"]
    assert group["unresolved"] == group["data_not_frozen"] == 1
    assert group["passed"] == group["failed"] == group["outside_tool_used"] == 0
    assert url not in str(summary) and "conditions" not in str(summary)
