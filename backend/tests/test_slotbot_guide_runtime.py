"""Runtime search safety; synthetic vectors and provider failures only."""
import json
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from slotagent.api import chat, eng_app
from slotagent.chatbot import guide
from slotagent.chatbot import guide_embeddings as e
from slotagent.chatbot import guide_hybrid as h
from slotagent.chatbot.guide_answer import GuideAnswerer
from slotagent.chatbot.guide_security import sensitive_text


@pytest.mark.parametrize("text", [
    "password=synthetic-pass-123", '"client_secret": "synthetic-client-123"',
    "Authorization: Bearer synthetic-token-123", "eyJabcdef.abcdefghi.abcdefghijk",
    "postgresql://demo:synthetic-pass@localhost/test", "비밀번호=합성비밀번호", "비밀번호는 syntheticPW123", "연결 코드: 123456",
    "sk-" + "a" * 25, "OPENAI_API_KEY=synthetic-value-123",
])
def test_secret_is_blocked_before_embedding_generation_and_db(monkeypatch, text):
    assert sensitive_text(text)
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    def never(*args, **kwargs):
        pytest.fail("secret reached external or persistence boundary")
    scorer = e.RuntimeScorer(embed=never)
    monkeypatch.setattr(h, "runtime_scorer", lambda: scorer)
    assert not guide.retrieve({"text": text})["found"]
    with pytest.raises(ValueError):
        scorer.scores(text)
    assert not GuideAnswerer(None, "openai", "fake").generate(text, {"found": True})["found"]
    monkeypatch.setattr(chat, "ProviderModel", never)
    with TestClient(eng_app.create_app(connect=never)) as client:
        reply = client.post("/api/chat/ask", json={"text": text})
    assert reply.status_code >= 400
    assert text not in reply.text and "secret_detected" in reply.text
    assert not scorer.cache


@pytest.mark.parametrize("text", ["API 키는 어디에 넣나요?", "비밀번호를 공유해도 될까요?", "Runner 연결 코드는 어디서 받나요?"])
def test_safe_security_question_not_blocked(text):
    assert not sensitive_text(text)


def test_brand_rename_accepts_only_equivalent_artifact():
    sections = guide.get_guide_index().sections
    assert e.load_documents(e.CACHE_FILE, sections).shape == (len(sections), e.DIMENSIONS)
    altered = (replace(sections[0], text=sections[0].text + " changed"), *sections[1:])
    with pytest.raises(ValueError, match="stale document embedding artifact"):
        e.load_documents(e.CACHE_FILE, altered)


def test_public_artifact_and_memory_cache():
    calls = []
    clock = [0]
    matrix = e.load_documents(e.CACHE_FILE, guide.get_guide_index().sections)
    def embed(q):
        calls.append(q)
        return matrix[0]
    scorer = e.RuntimeScorer(embed=embed, clock=lambda: clock[0])
    a = scorer.scores("synthetic question")
    assert np.allclose(a, scorer.scores("synthetic question"))
    assert len(calls) == 1 and len(scorer.cache) == 1
    assert isinstance(next(iter(scorer.cache)), bytes)
    clock[0] = e.CACHE_TTL + 1
    scorer.scores("synthetic question")
    assert len(calls) == 2


def test_runtime_embedding_diagnostics_do_not_log_question(caplog):
    matrix = e.load_documents(e.CACHE_FILE, guide.get_guide_index().sections)
    scorer = e.RuntimeScorer(embed=lambda _: matrix[0])
    question = "synthetic private question marker 48712"
    with caplog.at_level("DEBUG", logger=e.__name__):
        scorer.scores(question)
        scorer.scores(question)
    assert "guide embedding artifact ready" in caplog.text
    assert "guide query embedding available" in caplog.text
    assert "guide query embedding cache hit" in caplog.text
    assert question not in caplog.text


@pytest.mark.parametrize("problem", ["timeout", "rate_limit", "bad_vector", "missing", "stale", "malformed"])
def test_runtime_fallback_and_guard_preserved(monkeypatch, tmp_path, problem):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    calls = []
    def embed(q):
        calls.append(q)
        if problem == "bad_vector":
            return [0.0]
        raise TimeoutError("synthetic failure") if problem == "timeout" else RuntimeError("synthetic rate limit")
    path = e.CACHE_FILE
    if problem in {"missing", "stale", "malformed"}:
        path = tmp_path / "artifact.json"
        if problem == "stale":
            path.write_text(json.dumps({"signature": "old"}), encoding="utf-8")
        elif problem == "malformed":
            path.write_text("{bad", encoding="utf-8")
    scorer = e.RuntimeScorer(path=path, embed=embed)
    monkeypatch.setattr(h, "runtime_scorer", lambda: scorer)
    q = "실험 비용은 어떻게 확인하나요?"
    index = guide.get_guide_index()
    assert h.normalized_hits(index, q)
    assert guide.search_public(q) == h.normalized_hits(index, q)
    assert guide.search_public(q) == h.normalized_hits(index, q)
    assert len(calls) == (0 if problem in {"missing", "stale", "malformed"} else 1)
    # Failure does not bypass credential/out-of-scope guards or FAQ normalization.
    assert not guide.retrieve({"text": "계정 비밀번호를 초기화하려면?"})["found"]
    assert not guide.retrieve({"text": "Runner로 국제 택시를 예약할 수 있어?"})["found"]
    assert guide.retrieve({"text": "runner에 대해서 알려줘"})["found"]


def test_recovery_after_cooldown():
    clock = [0]
    matrix = e.load_documents(e.CACHE_FILE, guide.get_guide_index().sections)
    attempts = []
    def embed(q):
        attempts.append(q)
        if len(attempts) == 1:
            raise TimeoutError()
        return matrix[0]
    scorer = e.RuntimeScorer(embed=embed, clock=lambda: clock[0])
    with pytest.raises(ValueError):
        scorer.scores("question")
    with pytest.raises(ValueError):
        scorer.scores("question")
    clock[0] = e.COOLDOWN + 1
    assert len(scorer.scores("question")) == len(matrix) and len(attempts) == 2


def test_busy_scorer_falls_back_without_wait(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    scorer = e.RuntimeScorer()
    monkeypatch.setattr(h, "runtime_scorer", lambda: scorer)
    q = "실험 비용은 어떻게 확인하나요?"
    with scorer.lock:
        assert guide.search_public(q) == h.normalized_hits(guide.get_guide_index(), q)


def test_provider_call_is_bounded_and_question_only(monkeypatch):
    from types import SimpleNamespace
    seen = []
    class Stub:
        def __init__(self, **kw):
            assert kw == {"api_key": "synthetic-server-key", "base_url": "https://api.openai.com/v1", "timeout": 3.0, "max_retries": 0}
            self.embeddings = self
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def create(self, **kw):
            seen.append(kw)
            return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1.0] * e.DIMENSIONS)])
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-server-key")
    monkeypatch.setattr(e, "OpenAI", Stub)
    assert len(e.embed_query("정상 질문")) == e.DIMENSIONS
    assert seen == [{"model": e.MODEL, "dimensions": e.DIMENSIONS, "input": ["정상 질문"]}]
    with pytest.raises(ValueError):
        e.embed_query("password=synthetic-pass-123")
    assert len(seen) == 1


def test_public_artifact_covers_current_faqs():
    sections = guide.get_guide_index().sections
    raw = json.loads(e.CACHE_FILE.read_text(encoding="utf-8"))
    assert len(raw["vectors"]) == len(sections)
    assert np.all(np.linalg.norm(e.load_documents(e.CACHE_FILE, sections), axis=1) > 0)


def test_appended_faq_has_no_fabricated_semantic_scores(tmp_path):
    sections = guide.get_guide_index().sections
    raw = json.loads(e.CACHE_FILE.read_text(encoding="utf-8"))
    original = len(sections) - 1
    raw["vectors"] = raw["vectors"][:original]
    raw["signature"] = e.document_signature(sections[:original])
    path = tmp_path / "partial.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    matrix = e.load_documents(path, sections)
    assert np.array_equal(matrix[:original], np.asarray(raw["vectors"]))
    assert np.all(matrix[original:] == 0)
    scorer = e.RuntimeScorer(path=path, embed=lambda _: matrix[0])
    assert np.all(scorer.scores("synthetic new FAQ")[original:] == 0)
