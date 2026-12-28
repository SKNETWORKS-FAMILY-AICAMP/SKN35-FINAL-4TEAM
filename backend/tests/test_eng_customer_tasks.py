"""① 고객 도구로 문제를 만들고 비교하기. 쇼핑몰 MCP 서버와 가짜 모델만 쓰고 유료 호출은 없습니다."""
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from customer_orders_server import ORDERS, PRODUCTS

from slotagent.common.llm import FakeModel, Price, Reply, ToolCall
from slotagent.orchestrator import customer_tasks as ct

SERVER = str(Path(__file__).with_name("customer_orders_server.py"))
SETUP = {"provider": "openai", "model": "fake"}
PRICE_FIELD = {"description": "원", "tool": "list_products", "arguments": {}, "path": "products", "op": "max", "field": "price"}
GOOD = {"prompt": "가장 비싼 상품은 얼마인가요?", "fields": {"price": PRICE_FIELD}}
TOP = max(p["price"] for p in PRODUCTS)


def servers(*args):
    return {"shop": [sys.executable, "-X", "utf8", SERVER, *args]}


@pytest.fixture(scope="module")
def data():
    return {"servers": servers(), "tools": asyncio.run(ct.list_tools(servers()))}


def submit(answer):
    return Reply(tool_calls=(ToolCall("s", "submit_answer", json.dumps({"answer": answer}, ensure_ascii=False)),), in_tokens=10, out_tokens=5)


def drafted(data, *items, purpose="주문 문의"):
    return ct.draft(data, purpose=purpose, count=len(items), setup=SETUP, model=FakeModel([submit({"tasks": list(items)})]),
                    price=Price(), meter=ct.Meter(10))


def test_tools_are_read_from_an_unknown_server_and_unclear_ones_are_write(data):
    assert {t["name"]: t["access"] for t in data["tools"]} == {
        "find_customer": "read", "get_my_orders": "read", "search_orders": "read", "track_shipment": "read",
        "list_products": "read", "refund_order": "write"}


def test_answer_is_computed_from_the_server_not_taken_from_the_model(data):
    out = drafted(data, {**GOOD, "fields": {"price": {**PRICE_FIELD, "expected": 1}}})
    task = out["tasks"][0]
    assert task["conditions"] == [{"kind": "info", "spec": {"schema_version": 1, "key": "price", "expected": TOP, "match": "number"}}]
    assert task["approved"] is False and "- price (숫자): 원" in task["prompt"] and out["rejected"] == []


@pytest.mark.parametrize("prompt,field,says", [
    ("list_products 로 가장 비싼 값을 찾아요", PRICE_FIELD, "도구 이름"),
    ("주문은 모두 몇 건인가요?", {"tool": "search_orders", "path": "orders", "op": "count"}, "뒤에 더 있는 목록"),
    ("무선 마우스의 이름은?", {"tool": "list_products", "path": "products[0].name"}, "정답이 들어"),
    ("재고는?", {"tool": "list_products", "path": "products[0].nothing"}, "없습니다"),
    ("환불되나요?", {"tool": "refund_order", "arguments": {"order_id": "O-2000", "reason": "x"}, "path": "ok"}, ""),
    ("고객은?", {"tool": "find_customer", "arguments": {}, "path": "customers"}, ""),
    ("배송은?", {"tool": "track_shipment", "arguments": {"order_id": "O-2001"}, "path": "shipment"}, "숫자, 글"),
    ("가격은?", {"path": "products"}, ""),
])
def test_unusable_drafts_are_rejected_with_a_reason(data, prompt, field, says):
    out = drafted(data, {"prompt": prompt, "fields": {"x": field}}, GOOD)
    assert len(out["tasks"]) == 1 and says in out["rejected"][0]["reason"]


@pytest.mark.parametrize("op,field,where,want", [
    ("count", "", [{"field": "price", "cmp": "gte", "value": 50000}], 3),
    ("sum", "stock", [{"field": "price", "cmp": "lt", "value": 50000}], 43),
    ("list", "name", [{"field": "stock", "value": 0}], ["기계식 키보드", "노트북 가방"]),
    ("min", "price", [], 25000),
])
def test_calculations(op, field, where, want):
    text = json.dumps({"products": PRODUCTS}, ensure_ascii=False)
    assert ct.compute(text, {"path": "products", "op": op, "field": field, "where": where}) == want


def test_boolean_is_not_mixed_with_number():
    text = '{"items": [{"n": 1, "ok": true}, {"n": 2, "ok": 1}]}'
    assert ct.compute(text, {"path": "items", "op": "count", "where": [{"field": "ok", "value": True}]}) == 1
    with pytest.raises(ct.DraftError):
        ct.compute(text, {"path": "items", "op": "sum", "field": "ok"})


class ByTools:
    """list_products 가 보이면 맞히고, 안 보이면 틀립니다. text 면 제출하지 않고 글로 답합니다."""

    def __init__(self, text=False):
        self.text = text

    def chat(self, *, tools, **_):
        if self.text:
            return Reply(text=f"{TOP}원", in_tokens=10, out_tokens=5)
        return submit({"price": TOP if "list_products" in {t["function"]["name"] for t in tools} else 1})


def reviewed(data):
    out = drafted(data, GOOD)
    out["tasks"][0]["approved"] = True
    return out


SETUPS = [{**SETUP, "label": "A"}, {**SETUP, "label": "B", "tools": ["get_my_orders"]}]


def run(data, model=None, **options):
    return ct.compare(data, SETUPS, reps=2, model=model or ByTools(), price={"fake": Price()}, meter=ct.Meter(10), **options)


def test_only_approved_tasks_are_compared(data):
    with pytest.raises(ValueError, match="확인한 문제가 없습니다"):
        run(drafted(data, GOOD))
    summary = run(reviewed(data))["summary"]
    assert (summary["tasks_compared"], summary["setups"]["A"]["passed"], summary["setups"]["B"]["passed"]) == (1, 2, 0)
    assert summary["setups"]["B"]["worse_than_first"] == ["Q01"]


def test_text_only_answer_counts_as_a_failure_not_left_out(data):
    out = run(reviewed(data), ByTools(text=True))
    assert {(r["status"], r["reason"]) for r in out["rows"]} == {("fail", "submission_missing")} and out["summary"]["tasks_compared"] == 1


def test_changed_data_is_not_judged(data, tmp_path):
    """시작 전에 다르면 시작하지 않고, 실행 중에 바뀌면 그 문제는 셈에서 뺍니다."""
    path = tmp_path / "shop.json"
    path.write_text("{}", encoding="utf-8")
    live = {**reviewed(data), "servers": servers(str(path))}

    class Changing(ByTools):
        def chat(self, **request):
            path.write_text(json.dumps({"products": [{"sku": "P-01", "name": "새 상품", "price": 1, "stock": 1}]}), encoding="utf-8")
            return super().chat(**request)
    out = run(live, Changing(), workers=1)
    assert out["data_changed"] == ["Q01"] and out["summary"]["tasks_compared"] == 0
    with pytest.raises(ValueError, match="지금 자료가 다릅니다: Q01"):
        run(live)


def test_budget_stops_before_the_next_call(data):
    class Priced(ByTools):
        def chat(self, **request):
            reply = super().chat(**request)
            return Reply(**{**reply.__dict__, "cost_krw": Decimal(6)})
    out = run(reviewed(data), Priced(), workers=1)
    assert [r["status"] for r in out["rows"]].count("budget") == 2 and out["summary"]["tasks_compared"] == 0


def test_write_tool_never_reaches_the_customer_server(data):
    """쓰기 도구는 서버로 가지 않고 가로챕니다. 서버의 refund_order 는 불리면 오류를 냅니다."""
    class Refund(ByTools):
        def chat(self, *, messages, **request):
            if any(m["role"] == "tool" for m in messages):
                return super().chat(messages=messages, **request)
            return Reply(tool_calls=(ToolCall("w", "refund_order", '{"order_id":"O-2000","reason":"x"}'),), in_tokens=1, out_tokens=1)
    snap = ct.snapshot(data, SETUP)
    trace = ct._solve(data, snap, "환불해 주세요", Refund(), Price(), ct.Meter(1), 0)
    assert len(trace["write_intents"]) == 1 and "refund_order" in json.dumps(trace["write_intents"])
    assert "시험에서 실제 환불" not in json.dumps(trace, ensure_ascii=False)


def test_orders_have_more_than_one_page():
    assert len(ORDERS) > 10   # 위 "뒤에 더 있는 목록" 시험의 전제
