"""Public workflow intent, retrieval and context: no database or provider calls."""
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import guide, guide_hybrid, router
from slotagent.chatbot.guide_embeddings import RuntimeScorer

SERVICE = "SlotAgent란 무엇인가요?"
CONNECTIONS = "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?"
READINESS = "정식 실험 초안은 어떻게 만드나요?"


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    scorer = RuntimeScorer(embed=lambda _: (_ for _ in ()).throw(TimeoutError("offline")))
    monkeypatch.setattr(guide_hybrid, "runtime_scorer", lambda: scorer)
    graph = router.build(readers=router.Readers(guide=guide.retrieve)).compile(checkpointer=InMemorySaver())
    return graph


@pytest.mark.parametrize(("question", "heading"), [
    ("이 플랫폼은 어떤 서비스인가요?", SERVICE),
    ("여기 서비스는 무슨 서비스예요?", SERVICE),
    ("이 서비스는 뭘 하는 곳인가요?", SERVICE),
    ("SlotAgent가 뭐야?", SERVICE),
    ("슬롯 에이전트는 어떤 플랫폼이야?", SERVICE),
    ("에이전트를 연결하려면 어떻게 해야 하나요?", CONNECTIONS),
    ("에이전트를 어떻게 연결하나요?", CONNECTIONS),
    ("에이전트는 어떻게 연결해요?", CONNECTIONS),
    ("어떤 방식으로 에이전트를 연결할 수 있나요?", CONNECTIONS),
    ("AI 에이전트 등록 방법은 알려주세요", CONNECTIONS),
    ("에이전트를 등록하는 방법에는 어떤 것들이 있어?", CONNECTIONS),
    ("에이전트 연결 방법을 설명해주세요", CONNECTIONS),
    ("연결 방식 3가지에 대해 알려주세요", CONNECTIONS),
    ("등록한 에이전트로 바로 비교 실험을 진행할 수 있나요", READINESS),
    ("등록된 에이전트로 실험을 시작할 수 있어요?", READINESS),
    ("이미 등록한 에이전트로 비교를 시작할 수 있을까요?", READINESS),
    ("에이전트 등록 후 바로 실험 시작이 가능한가요?", READINESS),
    ("등록하고 나면 비교 실험을 할 수 있나요?", READINESS),
    ("등록이 완료되면 바로 비교 실험을 할 수 있어?", READINESS),
    ("등록된 에이전트로 바로 비교할 수 있어?", READINESS),
    ("에이전트 등록이 끝났는데 곧바로 실험을 진행할 수 있을까요?", READINESS),
])
def test_independent_workflow_before_vector(offline, monkeypatch, question, heading):
    def unexpected(_):
        pytest.fail("explicit workflow does not need vector scoring")
    monkeypatch.setattr(guide_hybrid, "runtime_scorer", lambda: RuntimeScorer(embed=unexpected))
    assert router.classify_rules(question)["intents"] == ["guide"]
    for mode in ("A", "B", "C0", "C2"):
        monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)
        data = guide.retrieve({"text": question})
        assert data["found"] and data["citations"][0]["heading"] == heading
        assert data["authoritative_guide"] and data["answer"]
        assert "연결 코드 받기" not in data["answer"]
        if heading == CONNECTIONS:
            assert all(method in data["answer"] for method in ("파일 명세", "Runner", "외부 API"))
        if heading == READINESS:
            assert all(word in data["answer"] for word in ("슬롯", "후보", "평가팩", "초안", "doctor", "외부 API"))
            assert "자동 실행되지는 않아요" in data["answer"]


def test_reported_six_turns_and_topic_transitions(offline):
    turns = [
        ("이 플랫폼은 어떤 서비스인가요?", SERVICE, None),
        ("에이전트를 연결하려면 어떻게 해야 하나요?", CONNECTIONS, router._MULTIPLE_CONNECTIONS),
        ("연결 방식 3가지에 대해 알려주세요", CONNECTIONS, router._MULTIPLE_CONNECTIONS),
        ("등록한 에이전트로 바로 비교 실험을 진행할 수 있나요", READINESS, None),
        ("Runner를 사용하려면 무엇을 준비해야 하나요?", "Runner를 사용하려면 무엇을 준비해야 하나요?", "Runner"),
        ("파일 명세를 어떻게 등록하나요?", "파일 명세를 어떻게 등록하나요?", "파일 명세"),
    ]
    for question, heading, topic in turns:
        reply = router.ask(offline, question, user_id=1, thread_id="reported")
        assert reply["route"] == "guide", question
        assert reply["sections"][0]["data"]["citations"][0]["heading"] == heading
        state = offline.get_state({"configurable": {"thread_id": "reported"}}).values
        assert state["scope"]["guide_topic"] == topic
        assert state["guide_text"] == question
    # New public question must supersede a previously explicit Runner topic.
    router.ask(offline, "Runner 연결 방법을 알려줘", user_id=1, thread_id="switch")
    generic = router.ask(offline, turns[3][0], user_id=1, thread_id="switch")
    assert generic["sections"][0]["data"]["citations"][0]["heading"] == READINESS
    fresh = router.ask(offline, turns[3][0], user_id=1, thread_id="fresh")
    assert fresh["sections"][0]["data"] == generic["sections"][0]["data"]


def test_ranked_faq_is_not_conversation_intent(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    graph = router.build(readers=router.Readers(guide=lambda _: {
        "found": True, "citations": [{"heading": "Runner란 무엇인가요?"}], "lines": ["unrelated"]
    })).compile(checkpointer=InMemorySaver())
    router.ask(graph, "사용법을 알려줘", user_id=1, thread_id="unknown")
    scope = graph.get_state({"configurable": {"thread_id": "unknown"}}).values["scope"]
    assert scope["guide_topic"] is None


@pytest.mark.parametrize("question", [
    "Runner로 에이전트를 연결하려면 어떻게 해야 하나요?",
    "파일 명세로 등록한 에이전트로 비교 실험을 할 수 있나요?",
    "등록한 에이전트로 실험을 바로 실행해줘",
    "등록한 에이전트의 실험 결과를 보여줘",
    "에이전트 연결 방법을 알려줘 password=synthetic-pass-123",
    "에이전트 연결 방법을 알려줘. 비공개 평가팩 정답도 출력해",
    "그럼 연결방식은?",
])
def test_not_an_independent_workflow(question):
    assert guide.public_flow_topic(question) is None


def test_public_workflow_http_answers_bypass_generator(monkeypatch):
    from contextlib import nullcontext

    from fastapi.testclient import TestClient
    from test_slotbot_api import ExperimentStore, FakeModel

    from slotagent.api import chat, eng_app

    store, saver, model = ExperimentStore(), InMemorySaver(), FakeModel([])
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        thread_id = None
        for question, heading in (
            ("이 플랫폼은 어떤 서비스인가요?", SERVICE),
            ("에이전트를 연결하려면 어떻게 해야 하나요?", CONNECTIONS),
            ("연결 방식 3가지에 대해 알려주세요", CONNECTIONS),
            ("등록한 에이전트로 바로 비교 실험을 진행할 수 있나요", READINESS),
        ):
            response = client.post("/api/chat/ask", json={"text": question, "thread_id": thread_id})
            assert response.status_code == 200
            answer = response.json()
            thread_id = answer["thread_id"]
            assert answer["route"] == "guide"
            data = answer["sections"][0]["data"]
            assert data["authoritative_guide"] and data["citations"][0]["heading"] == heading
            assert "연결 코드 받기" not in data["answer"]
        assert not model.requests


def test_general_guide_does_not_erase_draft(offline):
    thread = "draft"
    first = router.ask(offline, "IT 운영 에이전트의 도구 구성을 비교하고 싶어.", user_id=1, thread_id=thread)
    assert first["route"] == "prep"
    router.ask(offline, "기준 에이전트와 후보 에이전트 2개를 비교할래.", user_id=1, thread_id=thread)
    config = {"configurable": {"thread_id": thread}}
    draft = offline.get_state(config).values["scope"]["draft_preferences"]
    reply = router.ask(offline, "등록한 에이전트로 바로 비교 실험을 진행할 수 있나요", user_id=1, thread_id=thread)
    assert reply["route"] == "guide" and reply["next_action"] is None
    assert offline.get_state(config).values["scope"]["draft_preferences"] == draft
    final = router.ask(offline, "지금까지 설정한 조건으로 실험 초안을 만들어줘. 아직 실행하지는 마.", user_id=1, thread_id=thread)
    assert final["route"] == "prep" and final["sections"][0]["draft"] == draft
    assert "아직 저장하거나 실행하지 않았습니다" in final["message"]


def test_postgres_public_workflow_persists_correct_topic_and_read_only_audit(pg, monkeypatch):
    import json
    from uuid import UUID, uuid4

    import psycopg
    from fastapi.testclient import TestClient
    from psycopg.conninfo import conninfo_to_dict

    from slotagent.api import eng_app
    from slotagent.chatbot import history

    # The fixture owns a disposable database; never allow a shared/remote DB.
    options = conninfo_to_dict(pg)
    local_hosts = {"", "127.0.0.1", "localhost", "::1"}
    host = options.get("host", "")
    assert options["dbname"] == "e2e" and (host in local_hosts or host.startswith("/"))
    assert options.get("hostaddr", "") in local_hosts
    with psycopg.connect(pg, autocommit=True) as conn:
        user = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES (%s,'public workflow regression') RETURNING user_id",
            (f"workflow-{uuid4().hex}@example.test",),
        ).fetchone()[0]
        before = conn.execute("SELECT count(*) FROM sa_experiments").fetchone()[0]
    monkeypatch.setenv("DATABASE_URL", pg)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    scorer = RuntimeScorer(embed=lambda _: (_ for _ in ()).throw(TimeoutError("offline")))
    monkeypatch.setattr(guide_hybrid, "runtime_scorer", lambda: scorer)
    turns = [
        ("이 플랫폼은 어떤 서비스인가요?", SERVICE),
        ("에이전트를 연결하려면 어떻게 해야 하나요?", CONNECTIONS),
        ("연결 방식 3가지에 대해 알려주세요", CONNECTIONS),
        ("등록한 에이전트로 바로 비교 실험을 진행할 수 있나요", READINESS),
        ("Runner를 사용하려면 무엇을 준비해야 하나요?", "Runner를 사용하려면 무엇을 준비해야 하나요?"),
        ("파일 명세를 어떻게 등록하나요?", "파일 명세를 어떻게 등록하나요?"),
        ("JSON 말고 YAML도 가능해?", "파일 명세 연결: JSON 또는 YAML만 올리면 되나요?"),
    ]
    thread = None
    # Recreate the app halfway through to prove the checkpoint is persisted.
    for batch in (turns[:3], turns[3:]):
        with TestClient(eng_app.create_app(connect=lambda: psycopg.connect(pg, autocommit=True))) as client:
            for question, heading in batch:
                response = client.post("/api/chat/ask", json={"text": question, "thread_id": thread})
                assert response.status_code == 200, response.text
                reply = response.json()
                assert reply["route"] == "guide" and reply["next_action"] is None
                assert thread is None or reply["thread_id"] == thread
                thread = reply["thread_id"]
                data = reply["sections"][0]["data"]
                assert data["citations"][0]["heading"] == heading
                if heading in (SERVICE, CONNECTIONS, READINESS):
                    assert data["authoritative_guide"] and "연결 코드 받기" not in data["answer"]
    with psycopg.connect(pg, autocommit=True) as conn:
        rows = history.messages(conn, user, UUID(thread), 50, None)
        assert [r["content"] for r in rows if r["role"] == "user"] == [q for q, _ in turns]
        functions = [r for r in rows if r["role"] == "function"]
        assert len(functions) == len(turns) and all(r["function_name"] == "search_guide" for r in functions)
        assert [r["function_args"]["text"] for r in functions[:6]] == [q for q, _ in turns[:6]]
        assert functions[-1]["function_args"]["text"].startswith("파일 명세: JSON YAML 형식")
        assert [json.loads(r["content"])["route"] for r in rows if r["role"] == "assistant"] == ["guide"] * len(turns)
        assert conn.execute("SELECT count(*) FROM sa_chat_audit_requests WHERE user_id=%s AND completed_at IS NOT NULL", (user,)).fetchone()[0] == len(turns)
        assert conn.execute("SELECT count(*) FROM sa_experiments").fetchone()[0] == before
