import json
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import router
from slotagent.common.llm import FakeModel, ModelError, Reply

GOLDEN = json.loads(
    (Path(__file__).parent / "data" / "slotbot_router_golden.json").read_text(encoding="utf-8")
)["cases"]
BASE = {"experiment_id": 7, "labels": ["A", "B", "C"]}


class FakeClassifier:
    def __init__(self, found=None, error=None):
        self.found = found or {}
        self.error = error
        self.seen = []

    def classify(self, text, *, context=None):
        self.seen.append(text)
        if self.error is not None:
            raise self.error
        return self.found


def _readers(calls):
    def result(query):
        calls.append(query)
        return {
            "experiment_id": query["experiment_id"],
            "analysis_id": 11,
            "report_ids": [21],
            "verdict": "판단 보류",
            "metrics": [],
            "notes": [],
            "trials": [],
        }

    return router.Readers(result=result)


def _ask(text, context, calls):
    graph = router.build(readers=_readers(calls)).compile()
    return router.ask(graph, text, user_id=1, context=context)


@pytest.mark.parametrize("case", GOLDEN, ids=[case["id"] for case in GOLDEN])
def test_golden_route_and_slots(case):
    calls = []
    context = {**BASE, **case.get("context", {})}
    reply = _ask(case["text"], context, calls)
    assert reply["route"] == case["route"], reply
    if "intents" in case:
        assert reply["intents"] == case["intents"]
    assert reply["candidates"] == case.get("candidates", [])
    if case["route"] != "result":
        assert calls == []
        return
    assert set(case["aspects"]) <= set(reply["aspects"])
    assert len(calls) == 1
    assert calls[0]["experiment_id"] == context["experiment_id"]
    assert calls[0]["candidates"] == case.get("candidates", [])
    kinds = [section["kind"] for section in reply["sections"]]
    assert kinds[0] == "result"
    if len(case["intents"]) > 1:
        assert len(kinds) > 1


def test_rules_run_before_llm_and_llm_only_fills_unknown_questions():
    classifier = FakeClassifier({"intents": ["result"], "aspects": ["verdict"]})
    calls = []
    graph = router.build(classifier=classifier, readers=_readers(calls)).compile()

    router.ask(graph, "성공률 알려줘", user_id=1, context=BASE)
    assert classifier.seen == []

    reply = router.ask(graph, "이거 좀 봐줘", user_id=1, context=BASE)
    assert classifier.seen == ["이거 좀 봐줘"]
    assert reply["route"] == "result"
    assert reply["source"] == "llm"


@pytest.mark.parametrize(("question", "route"), [
    ("무료 회원인데 실험 #7의 결과를 보여줘", "result"),
    ("실험 #7의 결과 조회 기간은 언제까지인가요?", "result"),
    ("이 실험 결과를 언제까지 조회할 수 있나요?", "result"),
    ("무료 회원인데 이 실험의 성공률과 비용을 알려줘", "result"),
    ("후보 A의 풀이 시간과 비용을 알려줘", "result"),
    ("내가 진행한 최근 실험 목록을 보여줘", "experiments"),
    ("무료 사용자는 실험 결과를 언제까지 조회할 수 있나요?", "guide"),
    ("실험 결과 조회 기간은 얼마나 되나요?", "guide"),
    ("무료면 결과 얼마나 볼 수 있어?", "guide"),
    ("무료로 쓰면 레포트가 언제까지 남아?", "guide"),
    ("무료 플랜에서 결과 확인 가능한 기간은?", "guide"),
    ("플러스 구독 만료 후 채팅 기록은 삭제돼?", "guide"),
    ("이 실험 결과를 얼마나 볼 수 있어?", "result"),
    ("Plus 구독이 만료되면 이전 실험 결과를 볼 수 있나요?", "guide"),
    ("그럼 구독이 끝난 뒤 다시 구독하면 이전 결과를 다시 볼 수 있어?", "guide"),
    ("구독이 끝났는데 실험 #7의 결과를 보여줘", "result"),
])
def test_subscription_policy_distinct_from_experiment_queries(question, route):
    calls = []
    reply = _ask(question, BASE, calls)
    assert reply["route"] == route
    assert len(calls) == (1 if route == "result" else 0)


def test_llm_output_is_clamped_to_allowed_values():
    classifier = FakeClassifier({
        "intents": ["admin", "result"], "aspects": ["sql", "verdict"], "candidates": ["Z"],
    })
    calls = []
    graph = router.build(classifier=classifier, readers=_readers(calls)).compile()
    reply = router.ask(graph, "이거 좀 봐줘", user_id=1, context=BASE)
    assert reply["route"] == "result"
    assert reply["aspects"] == ["verdict"]
    assert reply["candidates"] == []


def test_llm_failure_is_answered_as_out_of_scope():
    classifier = FakeClassifier(error=ModelError("bad_reply"))
    graph = router.build(classifier=classifier).compile()
    reply = router.ask(graph, "이거 좀 봐줘", user_id=1, context=BASE)
    assert reply["route"] == "out_of_scope"
    assert reply["source"] == "llm_failed"
    assert "다시" in reply["message"]


def test_result_from_another_experiment_is_hidden():
    graph = router.build(readers=router.Readers(result=lambda query: {"experiment_id": 99, "verdict": "채택"})).compile()
    reply = router.ask(graph, "이 실험 판정이 뭐야?", user_id=1, context=BASE)
    section = reply["sections"][0]
    assert (section["available"], section["reason"]) == (False, "scope_mismatch")
    assert "조회하지 못했" in reply["message"]


def test_prep_hands_off_without_reading_results():
    calls = []
    reply = _ask("도구 바꾸는 비교 실험 준비해줘", BASE, calls)
    assert reply["route"] == "prep"
    assert reply["next_action"] == {"label": "실험 준비 화면", "href": "/live"}
    assert calls == []


def test_status_uses_injected_reader_and_scoped_link():
    calls = []

    def status(query):
        calls.append(query)
        return {"status": "running"}

    graph = router.build(readers=router.Readers(status=status)).compile()
    reply = router.ask(graph, "지금 상태 알려줘", user_id=1, context=BASE)
    assert reply["route"] == "status"
    assert calls == [{"experiment_id": 7, "user_id": 1, "text": "지금 상태 알려줘", "aspects": [], "candidates": []}]
    assert reply["next_action"] == {"label": "실험 실행 화면", "href": "/?experiment=7"}


def test_pointer_reads_candidates_from_context():
    calls = []
    reply = _ask("그 후보는 왜 보류야?", {**BASE, "candidates": ["C"]}, calls)
    assert reply["candidates"] == ["C"]
    assert calls[0]["candidates"] == ["C"]


def test_missing_experiment_asks_a_clarifying_question():
    calls = []
    reply = _ask("판정 알려줘", {"experiment_id": None, "labels": ["A"]}, calls)
    assert reply["route"] == "clarify"
    assert calls == []
    assert "어느 실험" in reply["message"]


def test_thread_keeps_experiment_and_candidate_between_turns():
    calls = []
    compiled = router.build(readers=_readers(calls)).compile(checkpointer=InMemorySaver())
    first = router.ask(compiled, "후보 B 비용 알려줘", user_id=1, context=BASE, thread_id="t1")
    assert (first["route"], first["candidates"]) == ("result", ["B"])
    second = router.ask(compiled, "그 후보는 왜 보류야?", user_id=1, thread_id="t1")
    assert (second["route"], second["candidates"]) == ("result", ["B"])
    assert calls[-1]["experiment_id"] == 7


def test_multiturn_llm_receives_structured_context_and_new_priority():
    model = FakeModel([Reply(text='{"intents":["result"],"aspects":["verdict"]}')])
    classifier = router.LLMRouter(model, "openai", "fake")
    calls = []
    graph = router.build(classifier=classifier, readers=_readers(calls)).compile(checkpointer=InMemorySaver())
    def ask(text, thread="t1", context=BASE):
        return router.ask(graph, text, user_id=1, context=context, thread_id=thread)

    ask("후보 B 비용 우선")
    ask("후보 B 성공률 우선")
    assert not model.requests
    answer = ask("그럼 어떨까?")
    payload = json.loads(model.requests[0]["messages"][-1]["content"])
    assert payload == {"text": "그럼 어떨까?", "conversation_context": {
        "previous_intent": "result", "candidates": ["B"], "aspects": ["success_rate"],
        "priority": "success_rate",
        "recent_turns": [
            {"intent": "result", "aspects": ["cost_per_success"]},
            {"intent": "result", "aspects": ["success_rate"]},
        ],
    }}
    assert answer["candidates"] == ["B"]
    assert calls[-1]["aspects"] == ["verdict"]
    assert model.requests[0]["tools"] == []


def test_multiturn_ellipsis_candidate_change_and_experiment_reset():
    calls = []
    graph = router.build(readers=_readers(calls)).compile(checkpointer=InMemorySaver())
    def ask(text, thread="t1", context=BASE):
        return router.ask(graph, text, user_id=1, context=context, thread_id=thread)

    ask("후보 B 비용 알려줘")
    assert ask("응답 시간은?")["candidates"] == ["B"]
    assert calls[-1]["aspects"] == ["latency_p50"]
    assert ask("그럼 C 후보는?")["candidates"] == ["C"]
    assert calls[-1]["aspects"] == ["latency_p50"]
    assert ask("전체 후보 비용은?")["candidates"] == []
    ask("후보 B 비용 알려줘")
    assert ask("실험 #8 결과", context={**BASE, "experiment_id": 8})["candidates"] == []
    assert calls[-1]["experiment_id"] == 8
    assert ask("그 후보는?", thread="new")["route"] == "clarify"


def test_multiturn_llm_cannot_receive_context_from_another_experiment_or_thread():
    model = FakeModel([Reply(text='{"intents":["result"],"aspects":["verdict"]}'), ModelError("bad_reply")])
    graph = router.build(classifier=router.LLMRouter(model, "openai", "fake"), readers=_readers([])).compile(
        checkpointer=InMemorySaver(),
    )
    router.ask(graph, "후보 B 비용 우선", user_id=1, context=BASE, thread_id="old")
    router.ask(graph, "이거 좀 봐줘", user_id=1, context={**BASE, "experiment_id": 8}, thread_id="old")
    assert json.loads(model.requests[0]["messages"][-1]["content"])["conversation_context"] == {
        "previous_intent": None, "candidates": [], "aspects": [], "priority": None,
    }
    reply = router.ask(graph, "이거 좀 봐줘", user_id=1, context=BASE, thread_id="new")
    assert reply["source"] == "llm_failed" and reply["sections"] == []
    assert json.loads(model.requests[1]["messages"][-1]["content"])["conversation_context"]["candidates"] == []


def test_prep_goal_is_not_copied_to_another_experiment_or_thread():
    graph = router.build(readers=_readers([])).compile(checkpointer=InMemorySaver())
    router.ask(graph, "후보 B 비용 우선, 성공률 유지", user_id=1, context=BASE, thread_id="old")
    same = router.ask(graph, "그 기준으로 다음 실험을 설계해 줘", user_id=1, context=BASE, thread_id="old")
    assert same["sections"][0]["handoff"]["goal"] == "후보 B 비용 우선, 성공률 유지"
    for thread, context in (("old", {**BASE, "experiment_id": 8}), ("new", BASE)):
        answer = router.ask(graph, "다음 실험 준비해줘", user_id=1, context=context, thread_id=thread)
        handoff = answer["sections"][0]["handoff"]
        assert handoff["goal"] is None and handoff["priority"] is None
        assert handoff["candidates"] == [] and handoff["aspects"] == []


@pytest.mark.parametrize("question", [
    "이 실험의 PDF 리포트를 내려받고 싶어",
    "실험 #7의 리포트를 작성해 줘",
    "PDF 다운로드",
    "보고서 파일로 만들어 줘",
])
def test_report_request_reads_existing_report_without_llm(question):
    calls = []
    classifier = FakeClassifier()
    graph = router.build(classifier=classifier, readers=_readers(calls)).compile()
    reply = router.ask(graph, question, user_id=1, context=BASE)
    assert reply["route"] == "result"
    assert calls[0]["aspects"] == ["report_download"]
    assert calls[0]["experiment_id"] == 7 and not classifier.seen


def test_report_download_policy_remains_guide():
    assert router.classify_rules("무료 회원은 PDF를 언제까지 다운로드할 수 있나요?")["intents"] == ["guide"]


def test_impossible_minimum_difference_is_not_displayed_as_a_target():
    from slotagent.reports.public_view import public_content
    evidence = {"comparison_id": 1, "text": "최소 차이 (근사) · 우월성 280.2%p · 비열등성 275.2%p"}
    content = {"kind": "unified", "evidence": [evidence, {"text": "최소 차이 (실측) · 우월성 12%p"}]}
    projected = public_content(content)
    assert "현실적으로 구별 가능한 차이" in projected["evidence"][0]["text"]
    assert "280.2" not in projected["evidence"][0]["text"]
    assert projected["evidence"][1] == content["evidence"][1]
    assert content["evidence"][0] == evidence and "280.2" in evidence["text"]


def test_unsaved_draft_follows_user_preferences_and_recommends_pack(monkeypatch):
    from slotagent.chatbot import guide, guide_hybrid

    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    def unavailable():
        raise ValueError("no external embeddings in regression")
    # C2 constructs its scorer before the exact FAQ lookup, but must not query it.
    class NoExternalScorer:
        threshold = 0.35

        def scores(self, question):
            return unavailable()

    monkeypatch.setattr(guide_hybrid, "runtime_scorer", NoExternalScorer)
    # The public FAQ and structured preferences must work without embeddings or an LLM.
    calls = []
    def reader(query):
        calls.append(query["text"])
        return guide.retrieve(query)
    graph = router.build(readers=router.Readers(guide=reader)).compile(checkpointer=InMemorySaver())
    def ask(text):
        return router.ask(graph, text, user_id=1, context={}, thread_id="manual-draft-test")
    first = ask("비교 목적 설정 등록한 IT 운영 도우미의 기존 도구 구성과 도구 검색 방식을 비교하고 싶어.")
    assert first["route"] == "prep"
    assert first["sections"][0]["draft"]["goal"].startswith("등록한 IT 운영 도우미")
    assert first["next_action"] is None and not first["sections"][0]["handed_off"]
    assert first["message"].endswith("비교하도록 설정했어요.")
    second = ask("성공률은 최대한 유지하면서 비용을 줄이는 게 목표야.")
    assert second["route"] == "prep"
    assert "비용을 줄이는" in second["sections"][0]["draft"]["goal"]
    assert second["next_action"] is None and "IT 운영 도우미" not in second["message"]
    third = ask("기준 1개와 도구 검색 후보 1개만 비교해줘.")
    assert third["route"] == "prep"
    assert third["sections"][0]["draft"]["candidate_count"] == 1
    assert third["next_action"] is None and third["message"] == "기준 1개와 후보 1개를 비교하도록 설정했어요."
    fourth = ask("성공률, 성공 1건당 비용, 응답 지연시간을 비교하고 싶어.")
    assert fourth["route"] == "prep"
    assert set(fourth["sections"][0]["draft"]["metrics"]) == {"success_rate", "cost_per_success", "latency_p50"}
    assert fourth["next_action"] is None and fourth["message"] == "평가 지표에 응답 지연시간도 추가했어요."
    repeat = ask("성공률, 성공 1건당 비용, 응답 지연시간을 비교하고 싶어.")
    assert repeat["next_action"] is None and "이미 반영된 조건" in repeat["message"]
    fifth = ask("어떤 시험 문제 세트를 고르면 될까?")
    assert fifth["route"] == "guide"
    assert "IT 운영 도우미" in calls[-1]
    data = fifth["sections"][0]["data"]
    assert data["found"] and "IT 운영(it_ops)" in data["lines"][0]
    assert "연습 문항" in data["lines"][0] and "최종 평가 문항" in data["lines"][0]
    sixth = ask("지금까지 설정한 조건으로 실험 초안을 만들어줘. 아직 실행하지는 마.")
    draft = sixth["sections"][0]["draft"]
    assert draft["candidate_count"] == 1 and "비용을 줄이는" in draft["goal"]
    assert set(draft["metrics"]) == {"success_rate", "cost_per_success", "latency_p50"}
    assert "아직 저장하거나 실행하지 않았습니다" in sixth["message"]
    assert sixth["next_action"] == {"label": "실험 준비 화면", "href": "/live"}
    assert sixth["sections"][0]["handed_off"]
    assert "비교 목표:" in sixth["message"] and "비교 구성:" in sixth["message"] and "평가 지표:" in sixth["message"]
    assert "handoff" not in sixth["sections"][0]
    assert len(calls) == 1
    changed = ask("후보 2개만 비교해줘.")
    assert changed["next_action"] is None
    assert changed["message"] == "기준 1개와 후보 2개를 비교하도록 설정했어요."
    assert changed["sections"][0]["draft"]["candidate_count"] == 2
    final_changed = ask("지금까지 전체 조건을 정리해줘.")
    assert final_changed["next_action"]["href"] == "/live"
    assert "기준 1개 + 후보 2개" in final_changed["message"]

def test_hybrid_conflict_refines_weak_rule_but_keeps_explicit_reads():
    classifier = FakeClassifier({"intents": ["result"], "aspects": ["overview"]})
    graph = router.build(classifier=classifier, readers=_readers([])).compile()
    assert router.ask(graph, "성공률 알려줘", user_id=1, context=BASE)["route"] == "result"
    assert not classifier.seen
    answer = router.ask(graph, "결과 어떻게 해석해?", user_id=1, context=BASE)
    assert answer["route"] == "result" and answer["source"] == "llm"
    assert classifier.seen == ["결과 어떻게 해석해?"]


def test_hybrid_conflict_failure_preserves_rule():
    graph = router.build(classifier=FakeClassifier(error=ModelError("bad_reply"))).compile()
    answer = router.ask(graph, "결과 어떻게 해석해?", user_id=1, context=BASE)
    assert answer["route"] == "guide" and answer["source"] == "rules"


def test_long_thread_recent_context_is_bounded_and_does_not_copy_raw_text():
    model = FakeModel([Reply(text='{"intents":["result"],"aspects":["verdict"]}')])
    graph = router.build(classifier=router.LLMRouter(model, "openai", "fake"),
                         readers=_readers([])).compile(checkpointer=InMemorySaver())
    for i in range(75):
        router.ask(graph, f"후보 B 비용 알려줘 개인메모{i}", user_id=1, context=BASE, thread_id="long")
    router.ask(graph, "이거 좀 봐줘", user_id=1, context=BASE, thread_id="long")
    payload = json.loads(model.requests[0]["messages"][-1]["content"])
    recent = payload["conversation_context"]["recent_turns"]
    assert len(recent) == 5
    assert all(t == {"intent": "result", "aspects": ["cost_per_success"]} for t in recent)
    assert "개인메모" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.parametrize(("initial", "topic", "followup"), [
    ("Runner 연결 순서를 알려줘", "Runner", "그 단계에서 실패하면 무엇을 확인해야 해?"),
    ("Runner doctor는 어떻게 사용해?", "Runner", "이 명령이 오류 나면 어떻게 해결해?"),
    ("파일 명세 등록 방법 알려줘", "파일 명세", "그 과정에서 문제가 생기면 뭘 확인해?"),
    ("외부 API 연결 방법을 알려줘", "외부 API", "그럼 실패하면 어디부터 점검해?"),
    ("파일 명세 등록 방법 알려줘", "파일 명세", "오류가 발생하면 어떻게 해결해야 해?"),
])
def test_contextual_operational_followup_does_not_read_stale_result(monkeypatch, initial, topic, followup):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    calls, guide_queries = [], []

    def guide(query):
        guide_queries.append(query["text"])
        return {"found": True, "lines": ["안내"], "citations": []}

    classifier = FakeClassifier({"intents": ["result"], "aspects": ["overview"]})
    graph = router.build(classifier=classifier, readers=router.Readers(
        result=_readers(calls).result, guide=guide)).compile(checkpointer=InMemorySaver())

    def ask(text):
        return router.ask(graph, text, user_id=1, context=BASE, thread_id="mixed")

    assert ask("후보 B 비용 알려줘")["route"] == "result"
    assert ask(initial)["route"] == "guide"
    answer = ask(followup)
    assert answer["route"] == "guide" and not answer["aspects"] and not answer["candidates"]
    assert len(calls) == 1 and guide_queries[-1].startswith(topic)
    assert followup in guide_queries[-1]
    # Explicit new result target must override the guide, despite reference words.
    comparison = ask("그럼 후보별 성공률 차이는 얼마야?")
    assert comparison["route"] == "result" and not comparison["candidates"]
    assert calls[-1]["experiment_id"] == 7 and "success_rate" in calls[-1]["aspects"]
    assert ask("그럼 판단 보류인 이유가 뭐야?")["route"] == "result"
    assert "hold_reason" in calls[-1]["aspects"]
    assert ask("외부 API 등록 실패 원인을 어떻게 확인해?")["route"] == "guide"
    assert ask("이 단계가 실패하면 뭘 점검해?")["route"] == "guide"
    assert guide_queries[-1].startswith("외부 API") and len(calls) == 3
    assert not classifier.seen


def test_llm_implicit_guide_query_is_grounded_in_immediate_topic(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    calls, queries = [], []

    def guide(query):
        queries.append(query["text"])
        return {"found": True, "lines": ["안내"], "citations": []}

    classifier = FakeClassifier({"intents": ["guide"]})
    graph = router.build(classifier=classifier, readers=router.Readers(
        result=_readers(calls).result, guide=guide)).compile(checkpointer=InMemorySaver())
    def ask(text):
        return router.ask(graph, text, user_id=1, context=BASE, thread_id="llm-mixed")

    assert ask("후보 B 비용 알려줘")["route"] == "result"
    assert ask("파일 명세 등록 방법 알려줘")["route"] == "guide"
    answer = ask("그럼 더 자세히?")
    assert answer["route"] == "guide" and answer["source"] == "llm"
    assert queries[-1] == "파일 명세: 그럼 더 자세히?" and len(calls) == 1


@pytest.mark.parametrize("question,intent,latest", [
    ("최근 비교 결과를 보여주세요.", "result", True),
    ("최근 비교 보여줘", "result", True),
    ("비교 목록 보여줘", "experiments", False),
    ("최근 비교 목록 보여줘", "experiments", False),
    ("비교 결과 설명해 줘", "result", False),
    ("후보별 비용 비교 보여줘", "result", False),
    ("최근 비교 최종판정 근거가 뭐야?", "result", True),
    ("최근 비교 월 비용 알려줘", "result", True),
])
def test_comparison_noun_alias(question, intent, latest):
    assert router.classify_rules(question, ["A", "B"])["intents"] == [intent]
    assert router.latest_result_request(question) is latest


def test_comparison_action_does_not_select_latest_or_list():
    question = "후보 A와 B를 비교해 줘"
    assert not router.latest_result_request(question)
    assert "experiments" not in router.classify_rules(question, ["A", "B"])["intents"]
    assert router.mentioned_experiment("비교 76번 결과 보여줘") == 76
    assert router.mentioned_experiment("비교 #76 최종판정 근거") == 76


@pytest.mark.parametrize("question", [
    "내가 한 실험 no 들은?",
    "아니 내가 했던 실험 번호 어떻게 돼",
    "제가 진행했던 비교 ID 알려주세요",
    "내 실험 번호는?",
])
def test_personal_experiment_ids_use_account_list_not_guide(question):
    calls, guides, results = [], [], []
    classifier = FakeClassifier({"intents": ["guide"]})

    def experiments(query):
        calls.append(query)
        return {"experiments": [{"experiment_id": 76}]}

    def guide(query):
        guides.append(query)
        return {"found": True, "lines": ["안내"], "citations": []}

    graph = router.build(classifier=classifier, readers=router.Readers(
        result=_readers(results).result, guide=guide, experiments=experiments,
    )).compile(checkpointer=InMemorySaver())
    router.ask(graph, "파일 명세 등록 방법 알려줘", user_id=41, context=BASE, thread_id="id-list")
    guide_count = len(guides)
    classifier.seen.clear()
    reply = router.ask(graph, question, user_id=41, context=BASE, thread_id="id-list")
    assert router.classify_rules(question)["intents"] == ["experiments"]
    assert reply["route"] == "experiments"
    assert calls == [{"user_id": 41}]
    assert len(guides) == guide_count and not results and not classifier.seen
    assert reply["sections"][0]["data"]["experiments"][0]["experiment_id"] == 76


@pytest.mark.parametrize("question", [
    "실험 번호는 어디서 확인하나요?",
    "내가 했던 실험 76번의 최종 판정은?",
    "내가 했던 실험 번호를 바꾸려면 어떻게 해?",
])
def test_personal_experiment_ids_do_not_capture_procedure_or_specific_result(question):
    assert not router._OWN_EXPERIMENT_IDS.fullmatch(question)
