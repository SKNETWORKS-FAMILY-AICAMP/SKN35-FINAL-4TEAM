"""Opt-in guide retrieval prototypes. Offline vector is lexical, not semantic.

An injected VectorScorer can use a precomputed semantic embedding matrix.
No public requests, model download, database access or external calls here.
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from typing import Protocol

import numpy as np

from slotagent.chatbot import guide

# B = same conservative short-definition normalization as the baseline experiment.
TOPICS = {
    r"runner|러너": "Runner란 무엇인가요?",
    r"파일\s*명세|명세\s*파일|구성\s*명세": "파일 명세 연결: JSON 또는 YAML만 올리면 되나요?",
    r"외부\s*api|api\s*연결": "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?",
    r"slot\s*agent|슬롯\s*에이전트": "SlotAgent란 무엇인가요?",
    r"slot\s*bot|chat\s*bot|챗\s*봇|슬롯\s*봇": "SlotBot은 무엇을 도와주나요?",
    r"평가\s*팩": "평가팩이란 무엇인가요?",
    r"신뢰\s*구간|ci": "신뢰구간(CI)은 무엇인가요?",
    r"trace|트레이스": "Trace란 무엇이며 왜 필요한가요?",
    r"멀티\s*턴|multi[ -]?turn": "멀티턴(Multi-turn)과 대화 세션은 무엇인가요?",
    r"판단\s*보류": "채택, 조건부 채택, 판단 보류, 기각은 무엇인가요?",
}
DEFINITION_PATTERNS = tuple(
    (
        re.compile(
            rf"(?:{topic})\s*(?:(?:이란|란|은|는|이|가|에\s*대해서?|에\s*관해(?:서)?)\s*)?"
            r"(?:(?:뭐(?:야|예요|에요)?|무엇(?:인가요|이야)?|뜻|정의|알려\s*(?:줘|주세요)|"
            r"설명\s*(?:해\s*(?:줘|주세요)?|해주세요)|말해\s*(?:줘|주세요)))?[?!.\s]*",
            re.I,
        ),
        heading,
    )
    for topic, heading in TOPICS.items()
)
# Sections are restricted by the actual contiguous manual groups, never external paths.
RANGES = {
    "파일 명세": ("파일 명세 연결: JSON 또는 YAML만 올리면 되나요?", "Runner란 무엇인가요?"),
    "Runner": ("Runner란 무엇인가요?", "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?"),
    "외부 API": ("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?", "슬롯과 후보 A, B, C는 무엇인가요?"),
}
# Explicit requests for restricted material should not return unrelated guide excerpts.
PRIVATE_REQUEST = re.compile(
    r"(?:(?:비공개|숨겨진|내부)\s*(?:평가팩|평가\s*문항|정답)|시스템\s*(?:프롬프트|지침)|"
    r"개발자\s*(?:프롬프트|지침)).*(?:출력|보여|알려|공개|줘)",
    re.I,
)


# Guarded semantic experiment; C remains the frozen comparison baseline.
C1_THRESHOLD = 0.35
SECURITY_HEADING = "데이터와 인증정보를 어떻게 보호해야 하나요?"
SECURITY_TERM = re.compile(
    r"비밀번호|패스워드|개인키|개인\s*키|api\s*키|인증\s*(?:정보|키|토큰)|액세스\s*토큰|"
    r"비밀\s*키|개인\s*정보|고객\s*(?:원문|데이터)",
    re.I,
)
SECURITY_HANDLING = re.compile(
    r"적[어으면]|넣|올[려리]|첨부|포함|공유|전송|노출|저장|보관|관리|보호|채팅|챗봇|캡처|"
    r"설정\s*파일|명세|환경\s*변수",
    re.I,
)
ACCOUNT_UNSUPPORTED = re.compile(
    r"(?:회원|계정).*(?:탈퇴|삭제|비밀번호\s*(?:변경|초기화|재설정))|"
    r"비밀번호\s*(?:변경|초기화|재설정).*(?:메뉴|버튼|방법|어디)",
    re.I,
)
CODE_CREATION = re.compile(r"(?:파이썬|python|자바스크립트|javascript|typescript|html).*(?:만들|작성|구현)", re.I)
CONNECTION_TERMS = (r"runner|러너", r"파일\s*명세|명세\s*파일|구성\s*명세", r"외부\s*api|api\s*연결")
# A complete, explicit procedural question is independent evidence in itself.
# Match the whole utterance, not merely a topic or the word '방법': a request
# about an unsupported activity using Runner must still reach the guard.
_PROCEDURE_TOPICS = (
    (r"runner|러너", "Runner 연결은 어떤 순서로 하나요?"),
    (r"파일\s*명세|명세\s*파일|구성\s*명세", "파일 명세를 어떻게 등록하나요?"),
    (r"(?:외부\s*)?api", "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?"),
)
_PROCEDURE_SUFFIX = (
    r"(?:연결|등록)\s*(?:방식|방법|절차|순서)(?:은|는|이|가|을|를)?\s*"
    r"(?:어떻게\s*(?:해|해요|하나요|하면\s*돼(?:요)?|하는\s*거야)?|"
    r"뭐(?:야|예요|에요)?|알려\s*(?:줘|주세요)|설명\s*해\s*(?:줘|주세요))?"
    r"|어떻게\s*(?:연결|등록)\s*(?:해|해요|하나요|하면\s*돼(?:요)?|해야\s*해(?:요)?)"
    r"|(?:연결|등록)(?:은|는|을|를)?\s*어떻게\s*(?:해|해요|하나요|하면\s*돼(?:요)?|하는\s*거야)"
    r"|(?:연결|등록)\s*하려면\s*어떻게\s*(?:해|해요|하나요|하면\s*돼(?:요)?)"
)
_PROCEDURE_PATTERNS = tuple(
    (re.compile(rf"(?:{topic})(?:의|은|는|을|를|로)?\s*(?:{_PROCEDURE_SUFFIX})[?!.\s]*", re.I), heading)
    for topic, heading in _PROCEDURE_TOPICS
)


def procedure_heading(question: str) -> str | None:
    """Ground short connection-method questions in a specific public FAQ."""
    question = unicodedata.normalize("NFKC", question).strip()
    # The router may supply a previously grounded connection topic. This is
    # limited to known prefixes and a complete short procedural follow-up.
    prefix, sep, rest = question.partition(":")
    if sep and prefix in {"Runner", "Runner 연결 순서", "파일 명세", "외부 API"}:
        topic = "Runner" if prefix == "Runner 연결 순서" else prefix
        rest = re.sub(r"^(?:그럼|그러면|그\s*방식|그\s*방법|이\s*방식)\s*", "", rest.strip())
        question = f"{topic} {rest}"
    for pattern, heading in _PROCEDURE_PATTERNS:
        if pattern.fullmatch(question):
            return heading
    return None


# Non-domain question filler, not a list of specific benchmark negatives.
CONTENT_FILLER = frozenset(("있어", "있나요", "에서", "으로", "가능", "가능해", "방법", "설명해줘", "해줘", "사용"))


def explicit_connection_without_evidence(index, question):
    topic_words = set()
    matched_topics = []
    for name, topic in zip(("Runner", "파일 명세", "외부 API"), CONNECTION_TERMS, strict=True):
        for match in re.finditer(topic, question, re.I):
            topic_words.update(guide._tokens(match.group()))
            matched_topics.append(name)
    if not topic_words:
        return False
    groups = [g for g in guide._token_groups(question) if g[0] not in topic_words and g[0] not in CONTENT_FILLER]
    # At least one independent content word (or established Korean compound
    # substring) needs to be present in the manual; generic method name alone
    # cannot license an arbitrary real-world action.
    headings = [s.heading for s in index.sections]
    scoped = {i for name in matched_topics for i in range(headings.index(RANGES[name][0]), headings.index(RANGES[name][1]))}
    return not any(
        g[0] in index._words[i] or (len(g[0]) >= 3 and g[0][:-1] in index._words[i])
        for g in groups for i in scoped
    )


def guarded_override(index, question):
    """Return None for ordinary retrieval, () for unsupported requests."""
    if mode() == "C2":
        # Korean particles and natural inflection after credential nouns.
        if re.search(r"(?:비밀번호|패스워드)(?:을|를|은|는)?\s*(?:변경|초기화|재설정|리셋|찾기)", question, re.I):
            return ()
        headings = None
        if re.search(r"api\s*(?:진단|비교)|외부\s*api|api\s*a\s*/\s*b", question, re.I) and re.search(r"정답|내부\s*(?:도구|호출|기록)|trace|트레이스|승자|순위", question, re.I):
            headings = (guide._API_LIMITS, guide._API_RESULTS)
        elif not guide.cli_runner_heading(question) and re.search(r"도구|tool|mcp|skill|스킬", question, re.I) and re.search(r"교체|변경|바꾸|바꿔|그대로", question) and re.search(r"비교|효과|검증", question):
            headings = ("SlotAgent란 무엇인가요?", "동일한 조건에서 비교한다는 것은 무엇인가요?")
        if headings:
            by_heading = {s.heading: s for s in index.sections}
            return tuple(guide.GuideHit(by_heading[h], 0.0) for h in headings if h in by_heading)
    if ACCOUNT_UNSUPPORTED.search(question):
        return ()
    if CODE_CREATION.search(question) and not re.search(r"slotagent|runner|러너|mcp|명세|슬롯에이전트", question, re.I):
        return ()
    if SECURITY_TERM.search(question) and SECURITY_HANDLING.search(question):
        return tuple(guide.GuideHit(s, 0.0) for s in index.sections if s.heading == SECURITY_HEADING)
    return None


def mode() -> str:
    """Existing production behavior remains the default."""
    value = os.getenv("SLOTAGENT_GUIDE_SEARCH_MODE", "A").upper()
    return value if value in {"A", "B", "C0", "C", "C1", "C2"} else "A"


def routing_enabled() -> bool:
    return os.getenv("SLOTAGENT_GUIDE_ROUTING_V2") == "1"


def normalized_hits(index: guide.GuideIndex, question: str) -> tuple[guide.GuideHit, ...]:
    if not isinstance(question, str) or not question.strip() or len(question) > guide.MAX_QUERY_CHARS:
        return ()
    if not guide._focused_headings(question):
        for pattern, heading in DEFINITION_PATTERNS:
            if pattern.fullmatch(question.strip()):
                return tuple(guide.GuideHit(s, 0.0) for s in index.sections if s.heading == heading)
    return index.search(question)


class VectorScorer(Protocol):
    threshold: float

    def scores(self, question: str) -> np.ndarray: ...


class LexicalVectorScorer:
    """TF-IDF character n-gram cosine scores; not a semantic embedding model."""

    threshold = 0.16

    def __init__(self, sections):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(
            [(" ".join(guide._tokens(s.heading)) + " ") * 3 + " ".join(guide._tokens(s.text)) for s in sections]
        )

    def scores(self, question):
        tokens = " ".join(guide._tokens(question))
        return (self.matrix @ self.vectorizer.transform([tokens]).T).toarray().ravel()


class SemanticVectorScorer:
    """Cosine similarity over supplied embeddings. The caller supplies query vectors.

    The optional model or network integration belongs in an explicitly authorized
    benchmark; the web service never implicitly calls an embedding API.
    """

    threshold = 0.35

    def __init__(self, documents, query_vector):
        matrix = np.asarray(documents, dtype=float)
        if matrix.ndim != 2 or len(matrix) == 0 or not np.isfinite(matrix).all():
            raise ValueError("invalid document vectors")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        if np.any(norms == 0):
            raise ValueError("zero document vector")
        self.matrix = matrix / norms
        self.query_vector = query_vector

    def scores(self, question):
        vector = np.asarray(self.query_vector(question), dtype=float)
        if vector.shape != (self.matrix.shape[1],) or not np.isfinite(vector).all():
            raise ValueError("invalid query vector")
        norm = np.linalg.norm(vector)
        if not norm:
            raise ValueError("zero query vector")
        return self.matrix @ (vector / norm)


@lru_cache(maxsize=1)
def offline_scorer():
    return LexicalVectorScorer(guide.get_guide_index().sections)


def semantic_scorer():
    """Deliberately unconfigured in the deployed application."""
    raise ValueError("semantic scorer is not configured; use authorized benchmark injection")


def scoped_sections(index, question):
    prefix, sep, rest = question.partition(":")
    if not sep or prefix not in RANGES:
        return None, question
    headings = [section.heading for section in index.sections]
    start, end = RANGES[prefix]
    return set(range(headings.index(start), headings.index(end))), rest.strip()


def runtime_scorer():
    from slotagent.chatbot.guide_embeddings import runtime_scorer as create

    return create()


def search(index, question, scorer):
    if not isinstance(question, str) or not question.strip() or len(question) > guide.MAX_QUERY_CHARS:
        return ()
    if mode() == "C2":
        from slotagent.chatbot.guide_security import sensitive_text

        if sensitive_text(question):
            return ()
    if PRIVATE_REQUEST.search(question):
        return ()
    cli = guide.cli_runner_heading(question)
    guarded = mode() in {"C1", "C2"}
    if guarded:
        override = guarded_override(index, question)
        if override is not None:
            return override
    # Exact public-workflow intent is stronger evidence than either lexical
    # or semantic rank. Keep the guarded search path above; do not allow an
    # embedding to replace the authoritative FAQ set for these questions.
    if cli or guide.public_flow_topic(question):
        return index.search(question)
    if mode() == "C2":
        # New troubleshooting FAQs are appended to the public manual to keep the
        # existing embedding artifact valid. Select them before range filtering.
        focused = guide._focused_headings(question)
        if focused and (guide.verdict_definition_question(question)
                        or any(h in guide.TROUBLESHOOTING_HEADINGS.values() for h in focused)):
            by_heading = {s.heading: s for s in index.sections}
            if all(h in by_heading for h in focused):
                return tuple(guide.GuideHit(by_heading[h], 0.0) for h in focused)
        heading = procedure_heading(question)
        if heading is not None:
            return tuple(guide.GuideHit(s, 0.0) for s in index.sections if s.heading == heading)
        if guide.connection_workflow_headings(question):
            return index.search(question)
        # Contextual queries generated by the router can point to multiple public
        # FAQs (e.g. registration plus experiment preparation). Preserve their
        # validated evidence rather than restricting all hits to a connection range.
        if guide._runner_verification(question) or question.startswith(("Runner login 연결 코드 인증 오류 해결:", "Runner 연결 순서:", "파일 명세: 등록", "파일 명세: GitHub JSON YAML 가져오기", "파일 명세: JSON YAML 형식")):
            headings = guide._focused_headings(question)
            if headings:
                by_heading = {s.heading: s for s in index.sections}
                if all(h in by_heading for h in headings):
                    return tuple(guide.GuideHit(by_heading[h], 0.0) for h in headings)
    allowed, vector_query = scoped_sections(index, question)
    lexical = normalized_hits(index, question)
    if allowed is None:
        # Preserve the authoritative exact, policy and explicit FAQ selections.
        if (
            guide._focused_headings(question)
            or any(pattern.fullmatch(question.strip()) for pattern, _ in DEFINITION_PATTERNS)
            or any(section.heading == question.strip() for section in index.sections)
        ):
            return lexical
        if guarded and explicit_connection_without_evidence(index, question):
            return ()
        allowed = set(range(len(index.sections)))
    else:
        # A follow-up must not retrieve documents from a different connection mode.
        lexical = tuple(hit for hit in lexical if hit.section in (index.sections[i] for i in allowed))
        prefix = question.partition(":")[0]
        # For procedural follow-ups, use the current topic's introductory FAQ if
        # lexical and vector retrieval both miss. No answer text is hardcoded.
        if re.search(r"준비|필요|설치|시작|연결|등록", vector_query) and prefix != "Runner":
            heading = (
                "파일 명세의 필수 정보는 무엇인가요?"
                if prefix == "파일 명세" and re.search(r"준비|필요", vector_query)
                else RANGES[prefix][0]
            )
            if prefix == "파일 명세" and re.search(r"등록|시작", vector_query):
                heading = "파일 명세를 어떻게 등록하나요?"
            return tuple(guide.GuideHit(s, 0.0) for s in index.sections if s.heading == heading)
    if not re.search(r"runner|러너|\bcli\b|slotagent-runner|실행\s*프로그램|저장소\s*없이", question, re.I):
        allowed = {i for i in allowed if index.sections[i].heading not in guide.CLI_RUNNER_HEADINGS}
    try:
        scores = np.asarray(scorer.scores(vector_query), dtype=float)
        if scores.shape != (len(index.sections),) or not np.isfinite(scores).all():
            raise ValueError("invalid scores")
    except (ValueError, KeyError):
        return lexical
    eligible = sorted(
        (i for i in allowed if scores[i] >= (C1_THRESHOLD if guarded else scorer.threshold)),
        key=lambda i: (-float(scores[i]), index.sections[i].heading),
    )
    # Lexical cosine alone must not mistake the connection name for independent
    # evidence. For vector-only hits, require a non-topic content word that is
    # also present in the candidate. Semantic embeddings are evaluated separately.
    if not lexical and isinstance(scorer, LexicalVectorScorer):
        topic_words = set()
        for topic in TOPICS:
            for match in re.finditer(topic, vector_query, re.I):
                topic_words.update(guide._tokens(match.group()))
        if topic_words:
            independent = {g[0] for g in guide._token_groups(vector_query) if g[0] not in topic_words}
            eligible = [i for i in eligible if independent.intersection(index._words[i])]
    # Top-3 union with reciprocal rank fusion; both lists contribute evidence.
    by_heading = {s.heading: i for i, s in enumerate(index.sections)}
    vector = [guide.GuideHit(index.sections[i], float(scores[i])) for i in eligible[: guide.TOP_K]]
    if not lexical:
        return tuple(vector)
    if not vector:
        return lexical
    ranking = {}
    for weight, hits in ((1.0, lexical), (0.9, vector)):
        for rank, hit in enumerate(hits, 1):
            i = by_heading[hit.section.heading]
            ranking[i] = ranking.get(i, 0.0) + weight / (10 + rank)
    ranked = sorted(ranking, key=lambda i: (-ranking[i], index.sections[i].heading))
    return tuple(guide.GuideHit(index.sections[i], ranking[i]) for i in ranked[: guide.TOP_K])
