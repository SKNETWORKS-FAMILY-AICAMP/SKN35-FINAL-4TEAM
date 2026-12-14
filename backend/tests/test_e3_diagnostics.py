from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from slotagent.api.eng_intake import read_comparison_summary
from slotagent.engine import advance
from slotagent.reports import build

BASE = ("A", "tool_bundle", "base")
E3 = ("A2", "tool_bundle", "base")


@pytest.mark.parametrize(("other", "kind"), [
    (("S", "tool_search", "search"), "tool"),
    (("P", "prompt", "prompt"), "prompt"),
    (("A2", "tool_bundle", "different"), "standard"),
    (E3, "e3"),
])
def test_kind_comes_from_experiment_candidates(other, kind):
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [BASE, other]
    assert advance.comparison_kind(conn, 10) == kind


def test_e3_completes_without_report(monkeypatch):
    conn = Mock()
    conn.execute.return_value.fetchone.side_effect = [(10, False, {}), ("running",), (0, 0)]
    conn.execute.return_value.fetchall.return_value = [BASE, E3]
    monkeypatch.setattr(advance.queue, "transaction", lambda _: nullcontext())
    monkeypatch.setattr(advance, "complete_analysis_ids", lambda *_: [20])
    monkeypatch.setattr(advance, "enqueue", Mock(side_effect=AssertionError("unexpected report job")))
    advance.on_analysis_done(conn, 20)
    conn.execute.assert_called_with("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (10,))


def test_previously_queued_e3_report_is_skipped():
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = (10, 2, 1, False, {}, False)
    conn.execute.return_value.fetchall.return_value = [BASE, E3]
    assert build(conn, 20, "unified") is None
    assert conn.execute.call_count == 2


def test_e3_view_reads_only_success_rate_summary(monkeypatch):
    conn = MagicMock()
    conn.execute.return_value.fetchone.side_effect = [(1,), (0.01, -0.02, 0.04, 0.95, 40, 5)]
    conn.execute.return_value.fetchall.return_value = [BASE, E3]
    conn.execute.return_value.__iter__.return_value = iter([(20,)])
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=lambda: nullcontext(conn))))
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    assert read_comparison_summary(request, 10) == {
        "kind": "e3",
        "summary": {"diff": 0.01, "ci_low": -0.02, "ci_high": 0.04, "ci_level": 0.95, "n_tasks": 40, "n_templates": 5},
    }
