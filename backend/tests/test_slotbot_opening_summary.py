from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi import Response

from slotagent.api import chat
from slotagent.common.checks import CheckError


def test_opening_summary_reads_only_final_result(monkeypatch):
    connection = object()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=lambda: nullcontext(connection))))
    monkeypatch.setattr(chat, "_user", lambda: 1)
    calls = []
    monkeypatch.setattr(chat.eng_limits, "check_result_access", lambda *args: calls.append(args))

    def stored(conn, experiment_id, user_id, question, **kwargs):
        assert calls == [(connection, 1, 7)]
        assert kwargs == {"aspects": ["concise_summary"], "candidates": []}
        return {"analysis_id": 12, "metrics": ["heading", "종합 판정: 판단 보류", "비용 차이 -1.00원"], "notes": ["유의사항"]}

    monkeypatch.setattr(chat.results, "answer", stored)
    response = Response()
    assert chat.experiment_summary(request, response, 7) == {
        "status": "ready", "analysis_id": 12, "message": "저장된 최종 분석 결과를 요약했어요.",
        "lines": ["종합 판정: 판단 보류", "비용 차이 -1.00원"], "notes": ["유의사항"],
    }
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("code", ["not_found", "subscription_required"])
def test_opening_summary_checks_access_before_reading(monkeypatch, code):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=lambda: nullcontext(object()))))
    monkeypatch.setattr(chat, "_user", lambda: 1)

    def blocked(*args):
        raise CheckError(code, ["blocked"])

    monkeypatch.setattr(chat.eng_limits, "check_result_access", blocked)
    monkeypatch.setattr(chat.results, "answer", lambda *args, **kwargs: pytest.fail("unauthorized read"))
    with pytest.raises(CheckError) as exc:
        chat.experiment_summary(request, Response(), 7)
    assert exc.value.code == code


def test_opening_summary_not_ready(monkeypatch):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=lambda: nullcontext(object()))))
    monkeypatch.setattr(chat, "_user", lambda: 1)
    monkeypatch.setattr(chat.eng_limits, "check_result_access", lambda *args: None)
    monkeypatch.setattr(chat.results, "answer", lambda *args, **kwargs: {"message": "아직 준비되지 않았어요."})
    assert chat.experiment_summary(request, Response(), 7) == {
        "status": "not_ready", "message": "아직 준비되지 않았어요.", "lines": [], "notes": [],
    }
