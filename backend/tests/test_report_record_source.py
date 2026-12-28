from unittest.mock import Mock

import pytest
from conftest import load

from slotagent.common.contracts import validate
from slotagent.reports import _memo_usage_premises, _record_source_premises, _required_read_count, pdf


@pytest.mark.parametrize(("caps", "count"), [
    ([], 0),
    (["github.issues.read", "github.issues.write"], 1),
    (["filesystem.files.read", "logistics.orders.read", "slack.search.read", "logistics.orders.write"], 3),
    (["logistics.orders.write"], 0),
])
def test_required_read_count_is_domain_independent(caps, count):
    assert _required_read_count(caps) == count


def test_record_source_premises_distinguishes_actual_sources():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        ("A", "platform", 2), ("A", "runner", 3), ("B", "customer", 1),
    ]
    premises = _record_source_premises(conn, 42)
    assert premises[:3] == [
        "실행 기록 출처 (채점 완료 시행): A · 플랫폼 기록 2건",
        "실행 기록 출처 (채점 완료 시행): A · 러너 기록 3건",
        "실행 기록 출처 (채점 완료 시행): B · 고객 기록 1건",
    ]
    assert "측정 정확성을 보증하지 않습니다" in premises[3]
    sql, params = conn.execute.call_args.args
    assert params == (42,) and "t.record_source" in sql and "g.grade_status = 'graded'" in sql


def test_platform_only_and_no_grade_do_not_claim_runner():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("A", "platform", 2)]
    assert _record_source_premises(conn, 42) == ["실행 기록 출처 (채점 완료 시행): A · 플랫폼 기록 2건"]
    conn.execute.return_value.fetchall.return_value = []
    assert _record_source_premises(conn, 42) == []


def test_gateway_report_records_source_and_limits_without_changing_existing_labels():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("A", "runner", 2), ("C", "gateway", 3)]
    premises = _record_source_premises(conn, 42)
    assert premises[0] == "실행 기록 출처 (채점 완료 시행): A · 러너 기록 2건"
    assert premises[1] == "실행 기록 출처 (채점 완료 시행): C · 평가 관문 기록 3건"
    assert "고객 PC 실행 · 격리 확인 안 됨" in premises[-1]
    assert "미수집은 0이 아닙니다" in premises[-1]
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = premises
    validate("report_content", content)
    assert pdf.render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content}).startswith(b"%PDF-")


def test_record_source_premises_stay_schema_valid_and_are_printed_in_pdf(monkeypatch):
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("A", "runner", 2)]
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = _record_source_premises(conn, 42)
    validate("report_content", content)
    original = pdf.Paragraph
    texts = []

    def capture(text, *args, **kwargs):
        texts.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    result = pdf.render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content})
    assert result.startswith(b"%PDF-")
    assert all(premise in texts for premise in content["premises"])


def test_memo_usage_is_aggregated_per_candidate_and_printed_in_pdf(monkeypatch):
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        ("B", {"TodoWrite": 2, "ReadMemo": 1}), ("B", {"TodoWrite": 2}),
        ("A", {}), ("C", None), ("D", {"bad": -1}), ("E", {"bad": True}),
    ]
    premises = _memo_usage_premises(conn, 42)
    assert premises == [
        "A · 메모 도구 사용 0회 (채점 완료 시행 기록 기준)",
        "B · 메모 도구 사용 5회 (채점 완료 시행 기록 기준)",
    ]
    sql, params = conn.execute.call_args.args
    assert params == (42,)
    assert "s.attempt=t.attempt" in sql and "s.kind='plan'" in sql and "s.name='gateway'" in sql
    assert "g.grade_status='graded'" in sql and "gateway.memo_calls" in sql
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = premises
    validate("report_content", content)
    original = pdf.Paragraph
    texts = []

    def capture(text, *args, **kwargs):
        texts.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    assert pdf.render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content}).startswith(b"%PDF-")
    assert all(premise in texts for premise in premises)
    conn.execute.return_value.fetchall.return_value = []
    assert _memo_usage_premises(conn, 42) == []
