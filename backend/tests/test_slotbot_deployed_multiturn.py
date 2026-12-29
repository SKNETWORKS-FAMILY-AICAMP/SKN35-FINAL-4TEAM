"""Regressions from the 2026-12-27 deployed six-turn dialogs (offline)."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.api import chat
from slotagent.chatbot import guide_hybrid, router
from slotagent.chatbot.guide_embeddings import RuntimeScorer


@pytest.fixture
def conversation(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setattr(guide_hybrid, "runtime_scorer", lambda: RuntimeScorer(
        embed=lambda _: (_ for _ in ()).throw(TimeoutError("offline"))))
    calls = []

    def result(query):
        calls.append(query)
        return {"experiment_id": query["experiment_id"], "metrics": [], "report_ids": [1]}

    graph = router.build(readers=router.Readers(guide=chat._read_guide, result=result)).compile(
        checkpointer=InMemorySaver())

    def ask(question, experiment_id=None, thread_id="test"):
        context = {"experiment_id": experiment_id, "labels": ["A", "B"]} if experiment_id else None
        return router.ask(graph, question, user_id=1, context=context, thread_id=thread_id)

    return ask, calls


def headings(reply):
    assert reply["route"] == "guide", reply
    data = reply["sections"][0]["data"]
    assert data["found"], data
    return {item["heading"] for item in data["citations"]}


def test_runner_context(conversation):
    ask, _ = conversation
    assert "Runner 연결은 어떤 순서로 하나요?" in headings(ask("Runner 연결 방식이 뭐야?"))
    compared = ask("그럼 파일명세 방식과 어떤 차이가 있어?")
    assert "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?" in headings(compared)
    data = compared["sections"][0]["data"]
    assert data["authoritative_guide"] and data["generation_status"] == "extractive_comparison"
    assert "파일 명세:" in data["answer"] and "Runner:" in data["answer"]
    assert "외부 API" not in data["answer"]
    assert "Runner를 사용하려면 무엇을 준비해야 하나요?" in headings(ask("Runner를 사용하려면 무엇을 준비해야 해?"))
    check = ask("연결이 제대로 됐는지 어떻게 확인해?")
    assert "doctor 는 무엇을 확인하나요?" in headings(check)
    data = check["sections"][0]["data"]
    assert data["authoritative_guide"] and "PASS" in data["answer"] and "실행 중일 필요는 없어요" in data["answer"]
    auth = ask("그 과정에서 인증 오류가 발생하면 어떻게 해야 해?")
    assert "login 이 실패해요. (LINK_CODE_INVALID 등)" in headings(auth)
    data = auth["sections"][0]["data"]
    assert data["authoritative_guide"] and len(data["answer"]) < 450
    assert all(word in data["answer"] for word in ("login", "doctor", "MCP", "오류 코드"))
    assert all(word in data["answer"] for word in ("LINK_CODE_INVALID", "10분", "같은 프로필", "PASS"))
    assert "doctor 는 무엇을 확인하나요?" in headings(auth)
    recap = ask("지금까지 설명한 내용을 실행 순서대로 정리해줘.")
    assert {"Runner 연결은 어떤 순서로 하나요?", "Runner를 사용하려면 무엇을 준비해야 하나요?",
            "doctor 는 무엇을 확인하나요?", "login 이 실패해요. (LINK_CODE_INVALID 등)"} == headings(recap)
    data = recap["sections"][0]["data"]
    assert data["authoritative_guide"]
    answer = data["answer"]
    assert all(word in answer for word in ("설치 명령", "저장소 복제", "uv", "slotagent-runner agent", "slotagent-runner start", "MCP 설정 파일", "같은 서버 주소와 프로필", "LINK_CODE_INVALID", "PASS", "doctor를 다시 실행", "기존 run 명령"))
    assert [line[0] for line in answer.splitlines() if line[0].isdigit()] == list("123456")


def test_file_context(conversation):
    ask, _ = conversation
    assert "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?" in headings(ask("에이전트를 등록하는 방법에는 어떤 것들이 있어?"))
    assert "파일 명세를 어떻게 등록하나요?" in headings(ask("그중에서 파일명세 방식으로 등록하고 싶어."))
    github = ask("GitHub에 있는 파일도 사용할 수 있어?")
    assert "GitHub에서 파일 명세를 가져올 수 있나요?" in headings(github)
    answer = github["sections"][0]["data"]["answer"]
    assert len(answer) < 200 and "JSON/YAML" in answer and "비공개" in answer
    assert "Runner" not in answer and "experiment" not in answer
    assert "파일 명세 연결: JSON 또는 YAML만 올리면 되나요?" in headings(ask("JSON 말고 YAML도 가능해?"))
    assert "정식 실험 초안은 어떻게 만드나요?" in headings(ask("등록이 완료되면 바로 비교 실험을 할 수 있어?"))
    recap = ask("처음 사용하는 사람도 따라 할 수 있도록 전체 과정을 알려줘.")
    assert {"파일 명세를 어떻게 등록하나요?", "GitHub에서 파일 명세를 가져올 수 있나요?",
            "정식 실험 초안은 어떻게 만드나요?", "처음 사용한다면 어떤 순서로 진행하나요?"} == headings(recap)
    data = recap["sections"][0]["data"]
    assert data["authoritative_guide"]
    answer = data["answer"]
    assert all(word in answer for word in ("JSON 또는 YAML", "공개 GitHub", "비공개 저장소", "읽기/쓰기", "슬롯과 후보", "평가팩", "예산", "초안 저장만으로 실행되지 않아요", "리포트"))
    assert [line[0] for line in answer.splitlines() if line[0].isdigit()] == list("123456")
    assert answer.index("파일 업로드") < answer.index("등록하세요") < answer.index("초안을 저장") < answer.index("실행을 시작")


def test_unscoped_draft_retains_conditions_without_execution(conversation):
    ask, calls = conversation
    for question in ("IT 운영 에이전트의 도구 구성을 비교하고 싶어.", "기준 에이전트와 후보 에이전트 2개를 비교할래.",
                     "성공률과 비용을 중심으로 평가하고 싶어.", "지연시간도 평가 항목에 추가해줘.", "후보는 하나로 줄이고 싶어."):
        assert ask(question)["route"] == "prep"
    reply = ask("지금까지 설정한 조건으로 실험 초안을 만들어줘. 아직 실행하지는 마.")
    assert reply["route"] == "prep"
    assert "기준 1개 + 후보 1개" in reply["message"]
    assert "성공률, 성공 1건당 비용, 응답 지연시간" in reply["message"]
    assert "아직 저장하거나 실행하지 않았습니다" in reply["message"]
    assert "실험 준비 화면에서 이 조건을 이어받을 수 있어요" in reply["message"]
    assert not calls and "handoff" not in reply["sections"][0]
    assert reply["sections"][0]["draft"] == {
        "goal": "IT 운영 에이전트의 도구 구성을 비교하고 싶어.", "candidate_count": 1,
        "metrics": ["success_rate", "cost_per_success", "latency_p50"],
    }
    assert "IT 운영" not in ask("다음 실험 준비해줘", thread_id="new")["message"]


def test_latest_results_and_statistical_followups(conversation):
    ask, calls = conversation
    questions = ["내가 가장 최근에 완료한 실험 결과를 보여줘.", "기준 에이전트와 후보의 성공률 차이는 얼마야?",
                 "비용과 응답시간도 비교해줘.", "그 차이가 통계적으로 유의미해?", "판단 보류라면 그 이유가 뭐야?",
                 "이 결과를 바탕으로 추가 실험이 필요한지 알려줘."]
    for i, question in enumerate(questions):
        assert ask(question, experiment_id=7 if i == 0 else None)["route"] == "result", question
    assert [call["experiment_id"] for call in calls] == [7] * 6
    assert "success_rate" in calls[1]["aspects"]
    assert set(calls[3]["aspects"]) == {"cost_per_success", "latency_p50"}
    assert calls[5]["aspects"] == ["next_experiment"]


def test_report_keeps_same_experiment_and_general_guide(conversation):
    ask, calls = conversation
    ask("최근 완료한 실험을 알려줘.", experiment_id=7)
    assert calls[-1]["aspects"] == ["experiment_identity"]
    assert ask("그 실험의 핵심 결과를 요약해줘.")["route"] == "result"
    assert calls[-1]["aspects"] == ["concise_summary"]
    assert ask("해당 결과를 리포트로 만들 수 있어?")["route"] == "result"
    assert "정식 리포트에서 무엇을 확인할 수 있나요?" in headings(ask("리포트에는 어떤 항목이 들어가?"))
    assert ask("그 실험의 리포트를 만들어줘.")["route"] == "result"
    assert ask("생성된 리포트는 어디에서 다운로드할 수 있어?")["route"] == "result"
    assert calls[-1]["experiment_id"] == 7 and calls[-1]["aspects"] == ["report_download"]


def test_policy_period_and_plan_summary(conversation):
    ask, calls = conversation
    for question in ("무료 회원과 유료 회원은 어떤 차이가 있어?", "무료 회원은 실험 결과를 며칠 동안 볼 수 있어?",
                     "그 기간은 언제부터 계산되는 거야?", "챗봇 대화 이력도 같은 기간이 적용돼?"):
        assert "실험 결과와 리포트는 언제까지 조회할 수 있나요?" in headings(ask(question))
    history = ask("챗봇 대화 이력도 같은 기간이 적용돼?")["sections"][0]["data"]
    assert history["authoritative_guide"] and history["answer"].startswith("아니요.")
    assert "기간 제한 없이" in history["answer"] and "조회 권한" in history["answer"]
    reply = ask("외부 에이전트 평가도 무료로 이용할 수 있어?")
    assert "Plus 구독 회원만" in reply["sections"][0]["data"]["answer"]
    summary = ask("지금까지 설명한 무료와 유료 회원의 차이를 표로 정리해줘.")
    assert "실험 결과와 리포트는 언제까지 조회할 수 있나요?" in headings(summary)
    answer = summary["sections"][0]["data"]["answer"]
    assert "정식 외부 에이전트 평가 | 이용 불가 | 이용 가능" in answer and "최초 최종 분석 후 7일" in answer
    table = summary["sections"][0]["data"]["table"]
    assert table["headers"] == ["항목", "무료(Free)", "유료(Plus)"]
    assert len(table["rows"]) == 7 and all(len(row) == 3 for row in table["rows"])
    assert ["정식 외부 에이전트 평가", "이용 불가", "이용 가능"] in table["rows"]
    assert ["에이전트 간 비교(본인 소유 포함)", "이용 불가", "이용 가능"] in table["rows"]
    assert not calls


def test_connection_return_after_result(conversation):
    ask, calls = conversation
    start = ask("Runner 방식으로 에이전트를 연결하고 싶어.")
    assert {"Runner 연결은 어떤 순서로 하나요?", "연결 코드는 어디서 받고, 얼마나 쓸 수 있나요?",
            "doctor 는 무엇을 확인하나요?"} == headings(start)
    data = start["sections"][0]["data"]
    assert data["authoritative_guide"]
    assert all(word in data["answer"] for word in ("연결 코드 받기", "login", "doctor", "PASS"))
    assert data["answer"].index("연결 코드 받기") < data["answer"].index("slotagent-runner start") < data["answer"].index("doctor")
    assert "run을 별도로 실행할 필요가 없어요" in data["answer"]
    verification = ask("연결이 정상적인지 확인하는 방법을 알려줘.")
    assert "doctor 는 무엇을 확인하나요?" in headings(verification)
    assert "PASS" in verification["sections"][0]["data"]["answer"]
    assert verification["sections"][0]["query"]["text"].startswith("Runner doctor 점검:")
    # The same unspecified question in another thread must not inherit Runner.
    fresh = ask("연결이 정상적인지 확인하는 방법을 알려줘.", thread_id="other")
    assert not any("Runner doctor 점검:" in section.get("query", {}).get("text", "") for section in fresh["sections"])
    assert ask("그런데 내 최근 실험 결과는 어떻게 돼?", experiment_id=7)["route"] == "result"
    assert ask("해당 실험의 리포트도 확인할 수 있어?")["route"] == "result"
    assert "Runner 연결은 어떤 순서로 하나요?" in headings(ask("다시 아까 이야기했던 연결 방식으로 돌아가자."))
    assert "Runner를 사용하려면 무엇을 준비해야 하나요?" in headings(ask("처음 설명한 연결 방식의 준비사항과 검증 절차를 정리해줘."))
    assert [q["experiment_id"] for q in calls] == [7, 7]


def test_reopened_runner_thread_with_remembered_experiment(conversation):
    ask, calls = conversation
    assert ask("실험 #20 결과를 알려줘", experiment_id=20)["route"] == "result"
    assert headings(ask("Runner 방식으로 에이전트를 연결하고 싶어."))
    first = ask("그럼 연결이 정상인지 확인할 때 run까지 실행해야 해?")
    assert "doctor 는 무엇을 확인하나요?" in headings(first)
    followup = ask("그 단계에서 실패하면 무엇을 확인해야 해?")
    assert headings(followup)
    assert followup["sections"][0]["query"]["text"].startswith("Runner doctor 점검:")
    assert len(calls) == 1
    assert ask("그럼 실험 #20의 후보별 성공률을 비교해줘.")["route"] == "result"
    assert ask("그럼 결과가 판단 보류인 이유는 뭐야?")["route"] == "result"
    assert calls[-1]["aspects"] == ["verdict", "hold_reason"]
    assert headings(ask("아까 연결 방식으로 돌아가서 doctor와 run의 차이는 뭐야?"))
    assert len(calls) == 3


@pytest.mark.parametrize(("initial", "followup", "heading", "terms"), [
    ("파일 명세 등록 방법 알려줘", "그 과정에서 문제가 생기면 뭘 확인해?",
     "파일 명세 등록 오류는 어떻게 점검하나요?", ("JSON/YAML", "UTF-8", "MCP")),
    ("Runner 연결 방식이 뭐야?", "그 과정에서 문제가 생기면 뭘 확인해?",
     "Runner 연결 오류는 어떻게 점검하나요?", ("login", "doctor", "run")),
    ("외부 API로 두 에이전트를 비교하는 방법을 알려줘", "그 과정에서 문제가 생기면 뭘 확인해?",
     "외부 API 연결 및 A/B 비교 오류는 어떻게 점검하나요?", ("401", "timeout", "invalid_response")),
])
def test_mixed_thread_connection_troubleshooting_retrieves_evidence(conversation, initial, followup, heading, terms):
    ask, calls = conversation
    assert ask("실험 #20 결과를 알려줘", experiment_id=20)["route"] == "result"
    assert headings(ask(initial))
    answer = ask(followup)
    assert headings(answer) == {heading}
    assert all(term in "\n".join(answer["sections"][0]["data"]["lines"]) for term in terms)
    assert len(calls) == 1


def test_verdict_definition_does_not_read_saved_results(conversation):
    ask, calls = conversation
    assert ask("실험 #20 결과를 알려줘", experiment_id=20)["route"] == "result"
    reply = ask("판단 보류, 기각은 무엇인가요?")
    assert headings(reply) == {"채택, 조건부 채택, 판단 보류, 기각은 무엇인가요?"}
    assert len(reply["sections"][0]["data"]["table"]["rows"]) == 4 and len(calls) == 1
    assert ask("그 실험의 판단 보류 이유가 뭐야?")["route"] == "result"
    assert len(calls) == 2


def test_latest_query_uses_owner_and_final_analysis():
    class Conn:
        def execute(self, sql, params):
            assert "e.created_by=%s" in sql and "NOT a.is_interim" in sql and "e.status='done'" in sql
            assert params == (25,)
            return self

        def fetchone(self):
            return (7,)

    assert chat._latest_completed_experiment(Conn(), 25) == 7
    assert router.latest_result_request("최근 완료한 실험을 알려줘.")
    assert not router.latest_result_request("최근 실험 결과를 며칠 동안 조회할 수 있어?")


def test_latest_result_http_access_and_thread_scope(monkeypatch):
    from contextlib import nullcontext

    from fastapi.testclient import TestClient
    from test_slotbot_api import ExperimentStore

    from slotagent.api import eng_app
    from slotagent.common.checks import CheckError

    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    monkeypatch.setattr(chat, "_latest_completed_experiment", lambda conn, user: 7 if user == 1 else None)
    calls = []
    monkeypatch.setattr(chat.results, "answer", lambda conn, eid, uid, text, **kw: (
        calls.append((eid, uid)) or {"experiment_id": eid, "metrics": [], "report_ids": [1]}))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    first = client.post("/api/chat/ask", json={"text": "최근 완료한 실험을 알려줘"}).json()
    assert first["route"] == "result" and first["sections"][0]["data"]["experiment_id"] == 7
    follow = client.post("/api/chat/ask", json={"text": "그 실험의 핵심 결과를 요약해줘", "thread_id": first["thread_id"]}).json()
    assert follow["route"] == "result" and calls == [(7, 1), (7, 1)]

    def blocked(*args):
        raise CheckError("subscription_required", ["expired"])

    monkeypatch.setattr(chat.eng_limits, "check_result_access", blocked)
    denied = client.post("/api/chat/ask", json={"text": "최근 완료한 실험을 알려줘"}).json()
    assert denied["next_action"]["href"] == "/pricing" and denied["sections"] == []
    assert len(calls) == 2

@pytest.mark.parametrize("question,body,latest,expected_calls", [
    ("최근 실험 결과의 최종판정을 어떤 근거로 내렸어?", {"experiment_id": 7}, None, []),
    ("최근 실험 결과의 최종판정을 어떤 근거로 내렸어?", {"experiment_id": 7}, 99, []),
    ("시험 7번의 최종 판정을 어떤 근거로 내렸어?", {"experiment_id": 99}, None, []),
    ("최근 시험 결과의 최종판정을 어떤 근거로 내렸어?", {}, 7, [1]),
    ("최근 시험의 최종 판정을 어떤 근거로 내렸어?", {"experiment_id": 7}, None, []),
    ("시험 7번의 최종 판정을 어떤 근거로 내렸어?", {}, None, []),
    ("최근 실험 결과의 최종판정을 어떤 근거로 내렸어?", {}, 7, [1]),
])
def test_verdict_scope_http_request(monkeypatch, question, body, latest, expected_calls):
    from contextlib import nullcontext
    from fastapi.testclient import TestClient
    from test_slotbot_api import ExperimentStore
    from slotagent.api import eng_app

    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    latest_calls, result_calls = [], []
    monkeypatch.setattr(chat, "_latest_completed_experiment", lambda conn, uid: latest_calls.append(uid) or latest)
    monkeypatch.setattr(chat.results, "answer", lambda conn, eid, uid, text, **kw: (
        result_calls.append((eid, uid, kw["aspects"])) or {"experiment_id": eid, "metrics": [], "report_ids": [1]}))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    response = client.post("/api/chat/ask", json={"text": question, **body})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["route"] == "result", answer
    assert answer["sections"][0]["data"]["experiment_id"] == 7
    assert latest_calls == expected_calls
    assert result_calls == [(7, 1, ["concise_summary", "verdict"])]
    assert next(iter(store.audit_records.values()))[2]["experiment_id"] == body.get("experiment_id")
