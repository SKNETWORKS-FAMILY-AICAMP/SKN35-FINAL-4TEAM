"""Evidence-indexed review alongside grading; never a success gate or score."""


def diagnose(mode, handoffs, trace, reviews=None):
    """Text meaning requires review; missing messages never prove a handoff defect."""
    items = {}
    for key in ("handoff_omission", "handoff_distortion", "cross_verification"):
        refs = [f"handoffs/{i}" for i in range(len(handoffs))]
        if mode == "single":
            item = {"status": "not_applicable", "label": "해당 없음", "reason": "단일 구성의 역할 간 협업 진단", "evidence": []}
        else:
            item = {"status": "unobservable", "label": "관측 불가",
                    "reason": "전달 기록 없음" if not refs else "공개 전달 기록 확보, 의미 검수 대기", "evidence": refs}
        review = (reviews or {}).get(key)
        if review and mode != "single":
            allowed = set(refs) | {f"trace/spans/{i}" for i in range(len(trace.get("spans", [])))}
            if review.get("status") not in ("observed", "problem_observed", "unobservable"):
                raise ValueError("Invalid diagnostic status")
            evidence = review.get("evidence", [])
            if not evidence or not set(evidence) <= allowed or not review.get("reason"):
                raise ValueError("Review requires existing public evidence and a reason")
            item = dict(review)
            item["label"] = {"observed": "관측됨", "problem_observed": "문제 관측", "unobservable": "관측 불가"}[item["status"]]
        items[key] = item
    return {"scored": False, "affects_success": False, "handoff_recorded": bool(handoffs), "items": items}
