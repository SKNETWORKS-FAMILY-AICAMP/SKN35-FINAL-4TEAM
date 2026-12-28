"""고객 도구 평가 시험용 MCP 서버: 쇼핑몰 주문 문의. IT 운영 연습 서버와 도구·자료가 겹치지 않습니다. 모두 지어낸 자료입니다.

인자로 JSON 파일을 주면 그 자료를 씁니다(자료가 바뀌는 시험용).
"""
import json
import sys
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

CUSTOMERS = [{"customer_id": f"C-{100 + i}", "name": n, "grade": g} for i, (n, g) in enumerate(
    [("김서연", "VIP"), ("이준호", "일반"), ("박지우", "VIP"), ("최민수", "일반"), ("정하늘", "골드")])]
PRODUCTS = [{"sku": f"P-{i:02}", "name": n, "price": p, "stock": s} for i, (n, p, s) in enumerate(
    [("무선 마우스", 25000, 14), ("기계식 키보드", 89000, 0), ("모니터 받침대", 32000, 6), ("USB 허브", 41000, 23),
     ("웹캠", 67000, 3), ("노트북 가방", 54000, 0)], 1)]
ORDERS = [{"order_id": f"O-{2000 + i}", "customer_id": f"C-{100 + i * 3 % 5}", "sku": f"P-{i * 5 % 6 + 1:02}", "quantity": i % 3 + 1,
           "status": ("배송중", "배송완료", "지연", "취소", "배송완료")[i % 5 if i % 7 else 2], "ordered_at": f"2026-11-{i % 28 + 1:02}",
           "amount": (i % 3 + 1) * PRODUCTS[i * 5 % 6]["price"]} for i in range(24)]
SHIPMENTS = [{"order_id": o["order_id"], "carrier": ("한빛택배", "새벽배송", "우리로지스")[i % 3], "eta": f"2026-12-{i % 9 + 1:02}",
              "delay_reason": "물류센터 혼잡" if i % 2 else "주소 확인 필요"} for i, o in enumerate(ORDERS) if o["status"] in ("배송중", "지연")]
DATA = {"customers": CUSTOMERS, "products": PRODUCTS, "orders": ORDERS, "shipments": SHIPMENTS}

server = MCPServer("shop-orders")
READ = ToolAnnotations(read_only_hint=True)


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


@server.tool(annotations=READ, structured_output=False)
def find_customer(name: str) -> str:
    """고객 이름으로 고객 번호와 등급을 찾습니다."""
    return dump({"customers": [c for c in DATA["customers"] if c["name"] == name]})


@server.tool(annotations=READ, structured_output=False)
def get_my_orders(customer_id: str) -> str:
    """고객 한 명의 주문 전체를 봅니다."""
    return dump({"orders": [o for o in DATA["orders"] if o["customer_id"] == customer_id]})


@server.tool(annotations=READ, structured_output=False)
def search_orders(status: str = "", ordered_from: str = "", ordered_to: str = "", page: int = 1) -> str:
    """모든 고객의 주문을 상태와 주문일(YYYY-MM-DD)로 찾습니다. 한 번에 10건이고 다음 쪽이 있으면 next_page 가 있습니다."""
    found = [o for o in DATA["orders"] if (not status or o["status"] == status) and (not ordered_from or o["ordered_at"] >= ordered_from)
             and (not ordered_to or o["ordered_at"] <= ordered_to)]
    return dump({"orders": found[(page - 1) * 10:page * 10], "next_page": page + 1 if len(found) > page * 10 else None})


@server.tool(annotations=READ, structured_output=False)
def track_shipment(order_id: str) -> str:
    """주문 하나의 택배사, 도착 예정일, 지연 이유를 봅니다. 배송 중이거나 지연된 주문만 있습니다."""
    return dump({"shipment": next((s for s in DATA["shipments"] if s["order_id"] == order_id), None)})


@server.tool(annotations=READ, structured_output=False)
def list_products() -> str:
    """모든 상품의 번호, 이름, 가격(원), 재고를 봅니다."""
    return dump({"products": DATA["products"]})


@server.tool(annotations=ToolAnnotations(read_only_hint=False), structured_output=False)
def refund_order(order_id: str, reason: str) -> str:
    """주문을 환불합니다."""
    raise RuntimeError("시험에서 실제 환불이 불리면 안 됩니다.")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.update(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    server.run()
