"""Read-only BM25 retrieval for the explicitly allowlisted SlotAgent user guide.

Search returns verbatim sections and citations, not generated answers. No DB,
network, model or user-supplied file paths are involved.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from slotagent.chatbot.policy_questions import HEADING, TOPIC, is_access_policy_question, same_history_period_question

PUBLIC_MANUAL = "docs/chatbot/user-guide/slotagent_user_manual.md"
TOP_K = 3
MAX_SECTION_CHARS = 800
MAX_QUERY_CHARS = 500
MIN_SCORE = 2.5
MIN_COVERAGE = 0.30

# Normalize common conversational queries to the manual's topic vocabulary.
# These are retrieval queries, not canned answers; the public manual still supplies evidence.
_SERVICE_OVERVIEW = re.compile(r"(?:slot\s*agent|슬롯\s*에이전트).*(?:어떤\s*서비스|무슨\s*서비스|어떤\s*플랫폼|뭐하는|무엇을\s*하는)", re.I)
_CONNECTION_COMPARE = re.compile(r"차이|비교|선택|어떤\s*것|어떤\s*방식|차이점")
_EXTERNAL_API = re.compile(r"외부\s*api|api\s*a\s*/\s*b|api\s*비교", re.I)
_EXTERNAL_LIMIT = re.compile(r"trace|트레이스|내부\s*(?:기록|도구)|승자|순위|점수|성공률|정답률|정확도|판정|권고|확인\s*(?:할\s*수\s*없는|못)|볼\s*수\s*없는", re.I)
_EXTERNAL_METRICS = re.compile(r"결과|지표|응답\s*시간|응답\s*속도|오류|확인.*무엇|확인.*있", re.I)
_RUNNER_ORDINAL = re.compile(r"(?:[1-5]\s*(?:번\s*째|단계)|(?:첫|두|세|네|다섯)\s*번째)")
_RUNNER_FOURTH = re.compile(r"4\s*(?:번\s*째|단계)|네\s*번째")
_API_RESULTS = "API A/B 비교에서 어떤 결과를 볼 수 있나요?"
_API_LIMITS = "API 비교에서 왜 점수나 승자가 나오지 않나요?"
VERDICT_HEADING = "채택, 조건부 채택, 판단 보류, 기각은 무엇인가요?"
_VERDICT_TERM = r"(?:조건부\s*채택|판단\s*보류|채택|기각|보류)"
_VERDICT_DEFINITION = re.compile(
    rf"(?:판정\s*(?:종류|결과)\s*[:：]?\s*)?{_VERDICT_TERM}"
    rf"(?:\s*(?:[,·/와과]|및|이랑|랑)\s*{_VERDICT_TERM})*"
    r"\s*(?:이란|란|은|는|이|가|의)?\s*(?:각각\s*)?"
    r"(?:무엇(?:인가요|이야)?|뭐(?:야|예요|에요|죠)?|무슨\s*뜻(?:이야|인가요)?|"
    r"뜻(?:이|은)?\s*(?:뭐야|무엇인가요)?|의미(?:는|가)?\s*(?:뭐야|무엇인가요)?|"
    r"차이(?:는|가)?\s*(?:뭐야|무엇인가요|설명해\s*줘)?|"
    r"설명\s*(?:해\s*(?:줘|주세요)|해주세요)|알려\s*(?:줘|주세요))[?!.\s]*"
)
TROUBLESHOOTING_HEADINGS = {
    "파일 명세": "파일 명세 등록 오류는 어떻게 점검하나요?",
    "Runner": "Runner 연결 오류는 어떻게 점검하나요?",
    "외부 API": "외부 API 연결 및 A/B 비교 오류는 어떻게 점검하나요?",
}
_TROUBLESHOOTING_METHODS = {
    "파일 명세": re.compile(r"파일\s*명세|명세\s*파일|구성\s*명세|github.*(?:파일|명세)", re.I),
    "Runner": re.compile(r"runner|러너|\bdoctor\b|LINK_CODE_INVALID", re.I),
    "외부 API": re.compile(r"외부\s*api|api\s*(?:a\s*/\s*b|연결|진단|비교)", re.I),
}
_TROUBLESHOOTING_QUERY = re.compile(
    r"실패|오류\s*(?:가|가\s*발생|발생|해결|원인|대응|점검)|에러|문제\s*(?:가|생기|발생)|"
    r"안\s*(?:되|돼|됨)|막히|못\s*(?:해|하|가져|읽|올)|(?:등록|업로드|연결|인증|제출)\s*오류|"
    r"오류\s*코드|타임\s*아웃|timeout|invalid_response|authentication_failed|connection_error|"
    r"LINK_CODE_INVALID|(?<!\d)(?:HTTP\s*)?(?:401|403|404|429|5\d\d)(?!\d)|형식.*(?:다르|틀리)|조회\s*제한", re.I
)


def table_requested(question: str) -> bool:
    """Explicit output-format request, not a reference to a result table."""
    return bool(re.search(r"(?:표|테이블)\s*(?:로|형식|형태)|(?:표|테이블)\s*(?:를|을)?\s*(?:만들|작성)", question))


def verdict_definition_question(question: str) -> bool:
    """A public term definition, never the verdict of a recorded experiment."""
    return bool(_VERDICT_DEFINITION.fullmatch(question.strip()))


def troubleshooting_heading(question: str) -> str | None:
    """Select a public troubleshooting section for one identifiable method."""
    if not _TROUBLESHOOTING_QUERY.search(question):
        return None
    methods = [name for name, pattern in _TROUBLESHOOTING_METHODS.items() if pattern.search(question)]
    if not methods and re.search(r"json|yaml", question, re.I) and re.search(r"등록|업로드|가져오기", question):
        methods = ["파일 명세"]
    # A router-established prefix is authoritative for an implicit follow-up;
    # a question naming more than one connection method is not forced to either.
    return TROUBLESHOOTING_HEADINGS[methods[0]] if len(methods) == 1 else None


# Explicit, independent public-workflow requests. Match the whole question:
# a method-specific follow-up, credential issue or actual execution request
# must continue through the existing scoped routing/security gates.
_PUBLIC_FLOW_PATTERNS = {
    "service": re.compile(
        r"(?:(?:이|해당|여기)\s*(?:플랫폼|서비스)|slot\s*agent|슬롯\s*에이전트)(?:은|는|이|가)?\s*"
        r"(?:어떤\s*(?:서비스|플랫폼|기능)(?:인가요|이야|이에요|이죠|이니)?|무슨\s*(?:서비스|플랫폼)(?:인가요|야|예요)?|"
        r"(?:뭐|뭘|무엇을)\s*하는\s*(?:서비스|곳)(?:인가요|야|예요)?|무엇(?:을\s*하는\s*(?:서비스|플랫폼))?(?:인가요|이야)?|뭐(?:야|예요|에요)?)", re.I),
    "connections": re.compile(
        r"(?:(?:(?:이|해당)\s*(?:플랫폼|서비스)(?:에서|에선)|slot\s*agent(?:에서|에선))?\s*"
        r"(?:ai\s*)?에이전트(?:를|을|끼리|간)?\s*(?:비교|평가)(?:하려면|하려고\s*하면|하고\s*싶으면|할\s*때)\s*"
        r"(?:어떻게\s*(?:연결|등록)\s*(?:해야\s*(?:하나요|해(?:요)?|돼(?:요)?)|하나요|하면\s*돼(?:요)?|해(?:요)?)|"
        r"(?:연결|등록)\s*(?:방법|방식)(?:은|는|이|가)?\s*(?:뭐(?:야|예요)|무엇인가요|어떻게\s*되나요))|"
        r"(?:ai\s*)?에이전트(?:를|을|의|은|는)?\s*(?:연결|등록)(?:하려면|하려고\s*하면|하고\s*싶으면|하는\s*방법(?:에는|은|이)?|\s*(?:방법|방식|절차)(?:은|는|을|를|이)?|은|는)?\s*"
        r"(?:어떻게\s*(?:해야\s*(?:하나요|해(?:요)?|돼(?:요)?)|하나요|해(?:요)?|하면\s*(?:돼(?:요)?|되나요)|할\s*수\s*있나요)|"
        r"어떤\s*(?:것들이|방법이|방식이)\s*(?:있어(?:요)?|있나요)|뭐(?:야|예요|가\s*있어(?:요)?)|(?:알려|설명해)\s*(?:줘|주세요))|"
        r"(?:어떻게\s*)?(?:ai\s*)?에이전트(?:를|을|은|는)?\s*(?:어떻게\s*)?(?:연결|등록)\s*(?:하나요|해(?:요)?|하면\s*돼(?:요)?|하려면)|"
        r"어떤\s*(?:방식|방법)으로\s*(?:ai\s*)?에이전트(?:를|을)?\s*(?:연결|등록)할\s*수\s*있(?:나요|어(?:요)?)|"
        r"(?:에이전트\s*)?(?:연결|등록)\s*(?:방식|방법|종류)(?:은|는|이|가)?\s*(?:3\s*가지|세\s*가지)(?:에\s*대해)?\s*(?:알려\s*(?:줘|주세요)|설명\s*해\s*(?:줘|주세요))?)", re.I),
    "experiment_readiness": re.compile(
        r"(?:(?:이미\s*)?등록(?:한|된|해\s*둔|해\s*놓은)\s*(?:ai\s*)?에이전트(?:로|를|를\s*사용해|를\s*이용해)?|"
        r"(?:에이전트(?:를|의)?\s*)?등록(?:을\s*마친\s*후|\s*후|\s*하고\s*나면|하면|했는데|이\s*완료되면|이\s*끝났는데))\s*"
        r"(?:(?:바로|곧바로)\s*)?(?:(?:비교\s*)?실험(?:을|은|이)?\s*(?:진행|시작|실행|할|만들)(?:이|은|는)?|비교(?:를|는)?\s*(?:시작|진행|할))\s*"
        r"(?:할\s*수\s*(?:있나요|있어(?:요)?|있을까요)|수\s*(?:있나요|있어(?:요)?|있을까요)|(?:해도|해도\s*)\s*(?:되나요|돼(?:요)?)|가능(?:한가요|해(?:요)?|할까요|하나요)?|해도\s*괜찮나요)", re.I),
}
_PUBLIC_FLOW_HEADINGS = {
    "service": ("SlotAgent란 무엇인가요?",),
    "connections": ("파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?",),
    "experiment_readiness": (
        "정식 실험 초안은 어떻게 만드나요?",
        "처음 사용한다면 어떤 순서로 진행하나요?",
        "doctor 는 무엇을 확인하나요?",
    ),
}


def public_flow_topic(question: str) -> str | None:
    """Select a general workflow topic from the user's own explicit question."""
    body = unicodedata.normalize("NFKC", question).strip().rstrip(".?!？！ ")
    return next((topic for topic, pattern in _PUBLIC_FLOW_PATTERNS.items()
                 if pattern.fullmatch(body)), None)


_RUNNER_START_HEADINGS = (
    "Runner 연결은 어떤 순서로 하나요?",
    "연결 코드는 어디서 받고, 얼마나 쓸 수 있나요?",
    "doctor 는 무엇을 확인하나요?",
)
_RUNNER_RECAP_HEADINGS = (
    "Runner를 사용하려면 무엇을 준비해야 하나요?",
    "Runner 연결은 어떤 순서로 하나요?",
    "doctor 는 무엇을 확인하나요?",
    "login 이 실패해요. (LINK_CODE_INVALID 등)",
)
_FILE_RECAP_HEADINGS = (
    "파일 명세를 어떻게 등록하나요?",
    "GitHub에서 파일 명세를 가져올 수 있나요?",
    "정식 실험 초안은 어떻게 만드나요?",
    "처음 사용한다면 어떤 순서로 진행하나요?",
)


def _runner_start_request(question: str) -> bool:
    """Recognize a complete positive connection-start request, not a troubleshooting or execution request."""
    return bool(re.fullmatch(
        r"(?:runner|러너)\s*(?:방식으로|로|를\s*사용해(?:서)?)?\s*"
        r"(?:(?:내\s*|제\s*)?에이전트(?:를|을)?\s*)?연결\s*"
        r"(?:하고\s*싶(?:어(?:요)?|습니다|다)|하려고\s*해(?:요)?)"
        r"[.!?？\s]*",
        unicodedata.normalize("NFKC", question).strip(), re.I,
    ))


def _runner_verification(question: str) -> bool:
    return bool(
        re.search(r"runner|러너", question, re.I)
        and re.search(r"연결.*(?:정상|제대로|성공|됐|되었).*확인|연결\s*상태.*(?:확인|점검|검증)", question)
        and not re.search(r"오류|실패|인증|전체|정리", question)
    )


CLI_RUNNER_TOPIC = "CLI Runner"
CLI_RUNNER_HEADINGS = frozenset((
    "저장소 없이 CLI Runner를 설치하려면 어떻게 하나요?",
    "실행 프로그램을 CLI Runner에 어떻게 연결하나요?",
    "CLI Runner로 버전 또는 도구 구성을 비교할 수 있나요?",
    "CLI Runner에서 내 실제 도구로 시험하면 웹 리포트에 나오나요?",
))
_CLI_EXPLICIT = re.compile(r"\bcli\b|slotagent-runner|실행\s*프로그램(?:\s*방식)?", re.I)
_RUNNER_MENTION = re.compile(r"runner|러너", re.I)
_CLI_INSTALL = re.compile(r"설치|저장소|다운\s*로드|설치\s*명령")
_NO_LOCAL_INSTALL = re.compile(r"설치\s*(?:를\s*)?(?:없이|안\s*(?:하고|해도)|하지\s*(?:않고|않아도)|할\s*필요\s*없|가?\s*필요\s*없|하지\s*말고)")
_NO_INSTALL_HEADINGS = (
    "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?",
    "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?",
)
_CLI_PLAN = re.compile(r"무료|유료|free|plus|플러스|구독|요금제", re.I)
_CLI_OWN = re.compile(r"실제\s*도구|own-tasks|로컬\s*결과|내\s*도구", re.I)
_CLI_COMPARE = re.compile(r"버전|도구\s*구성|비교")
_CLI_PREPARE = re.compile(r"준비|필요|json|yaml|명세|준비물", re.I)
_CLI_CONNECTION = re.compile(r"연결|등록|실행|agent|터미널|확인|점검", re.I)
_CLI_PROGRAM_SCOPE = re.compile(r"\bcli\b|실행\s*프로그램", re.I)
_CLI_CONFIG_COMMAND = re.compile(r"\b(?:login|doctor|run)\b|닥터", re.I)
_COMMAND_APPLICABILITY = re.compile(r"필요|필수|해야|해도|생략|건너뛰|꼭|써야|사용하|실행하|실행해")


def cli_config_command_question(question: str) -> bool:
    """A method-specific command requirement outranks generic preparation words."""
    return bool(_CLI_PROGRAM_SCOPE.search(question) and _CLI_CONFIG_COMMAND.search(question)
                and _COMMAND_APPLICABILITY.search(question) and not _TROUBLESHOOTING_QUERY.search(question))


def no_install_connection_question(question: str, *, contextual: bool = False) -> bool:
    """Distinguish a request to avoid installation from a request to install Runner."""
    if not _NO_LOCAL_INSTALL.search(question) or _TROUBLESHOOTING_QUERY.search(question):
        return False
    # An explicit single-method question remains about that method, not API.
    methods = [name for name, pattern in _TROUBLESHOOTING_METHODS.items() if pattern.search(question)]
    if methods in (["Runner"], ["파일 명세"]) and not re.search(r"가장|제일|다른\s*(?:방법|방식)|대신|중에서", question):
        return False
    if _CLI_EXPLICIT.search(question) and not methods and not contextual:
        return False
    return bool(contextual or re.search(r"연결|등록|방식|방법|에이전트|api", question, re.I))


def cli_runner_heading(question: str, *, contextual: bool = False) -> str | None:
    """Public CLI-specific workflow, never an arbitrary result or tool request."""
    if no_install_connection_question(question):
        return None
    if contextual and not _CLI_EXPLICIT.search(question) and any(
            pattern.search(question) for name, pattern in _TROUBLESHOOTING_METHODS.items() if name != "Runner"):
        return None
    if cli_config_command_question(question):
        return "실행 프로그램을 CLI Runner에 어떻게 연결하나요?"
    if re.search(r"slotagent-runner\s+(?:login|doctor|run)\b", question, re.I):
        return None
    # A generic Runner conversation can ask whether a manifest is required without
    # naming CLI. The shared preparation FAQ explains both supported methods.
    if (_RUNNER_MENTION.search(question) and re.search(r"json|yaml", question, re.I)
            and re.search(r"없이|필요|필수|있어야|없어도", question)
            and not re.search(r"설정\s*파일형|MCP\s*설정|오류|실패", question, re.I)):
        return "Runner를 사용하려면 무엇을 준비해야 하나요?"
    if not (_CLI_EXPLICIT.search(question) or contextual or (
            _RUNNER_MENTION.search(question) and (_CLI_INSTALL.search(question) or _CLI_PLAN.search(question)))):
        return None
    if _CLI_PLAN.search(question):
        return "Runner를 사용하려면 무엇을 준비해야 하나요?"
    if _CLI_OWN.search(question):
        return "CLI Runner에서 내 실제 도구로 시험하면 웹 리포트에 나오나요?"
    if _CLI_INSTALL.search(question):
        return "저장소 없이 CLI Runner를 설치하려면 어떻게 하나요?"
    if _CLI_PREPARE.search(question):
        return "Runner를 사용하려면 무엇을 준비해야 하나요?"
    if _CLI_COMPARE.search(question) and (not contextual or re.search(r"버전|도구\s*구성|cli|runner|러너", question, re.I)):
        return "CLI Runner로 버전 또는 도구 구성을 비교할 수 있나요?"
    if _CLI_CONNECTION.search(question):
        return "실행 프로그램을 CLI Runner에 어떻게 연결하나요?"
    if _CLI_EXPLICIT.search(question) and re.search(r"뭐|무엇|사용법|가이드|설명", question):
        return "Runner란 무엇인가요?"
    return None



def connection_workflow_headings(question: str) -> tuple[str, ...]:
    """Resolve supported operations against one connection's public FAQ group."""
    # A genuine cross-method question must be handled by comparison rules.
    methods = [name for name, pattern in _TROUBLESHOOTING_METHODS.items() if pattern.search(question)]
    if len(methods) != 1:
        return ()
    method = methods[0]
    body = question.partition(":")[2] if question.startswith(f"{method}:") else question
    # Do not license arbitrary activities or credential/security requests.
    if re.search(r"비밀번호|개인키|시스템\s*프롬프트|숨겨진|비공개|코드\s*(?:작성|생성)|실패|오류|에러|안\s*(?:되|돼)|timeout", body, re.I):
        return ()
    confirm = re.search(r"(?:등록|연결).*(?:정상|제대로|성공|됐|되었).*확인|(?:등록|연결)\s*상태.*확인", body)
    if method == "파일 명세":
        if re.search(r"등록.*(?:완료|끝난|끝났|마친).*(?:다음|무엇|뭘|해야)", body):
            return ("파일 명세를 어떻게 등록하나요?", "정식 실험 초안은 어떻게 만드나요?")
        if confirm:
            return ("파일 명세를 어떻게 등록하나요?", TROUBLESHOOTING_HEADINGS[method])
        if re.search(r"정보|항목|필수|무엇|뭘|뭐를", body) and re.search(r"파일|명세|넣|작성|입력|준비", body):
            return ("파일 명세의 필수 정보는 무엇인가요?",)
        if re.search(r"등록.*(?:싶|하려|어떻게|방법|순서)|(?:어떻게|방법).*등록", body) and not re.search(r"차이|비교\s*실험", body):
            return ("파일 명세를 어떻게 등록하나요?", "파일 명세의 필수 정보는 무엇인가요?")
    elif method == "외부 API":
        if re.search(r"무료|유료|free|plus|플러스|구독|요금제", body, re.I) and re.search(r"비교|진단|사용|이용", body):
            return ("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?", _API_LIMITS)
        if _EXTERNAL_LIMIT.search(body) or re.search(r"왜.*(?:다르|점수|승자)|정식\s*(?:평가|비교)|(?:어느|어떤).*에이전트.*(?:더\s*좋|우수)|점수|승자|순위", body):
            return (_API_LIMITS, _API_RESULTS)
        if confirm:
            return (_API_RESULTS, "API A/B 비교에 실패했어요.")
        if re.search(r"연결(?:\s*(?:방식|방법|정보)|하려면|할\s*때)|등록.*(?:비교|하려|어떻게)|어떤\s*정보|비교.*(?:가능|수\s*있)|서로\s*비교|어떻게.*연결", body):
            return ("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?", _API_RESULTS)
    elif method == "Runner":
        if re.search(r"MCP.*(?:설정|파일)|(?:설정|파일).*MCP", body, re.I):
            return ("MCP 설정 파일은 어떻게 준비하나요?",)
        if re.search(r"연결\s*코드.*버튼.*(?:없|안\s*보)", body):
            return ('웹에서 "Runner로 연결"을 골라 등록했는데 연결 코드 받기 버튼이 없어요.',)
        if re.search(r"연결\s*코드.*(?:어디|발급|받|얼마나|유효|만료)", body):
            return ("연결 코드는 어디서 받고, 얼마나 쓸 수 있나요?",)
        if re.search(r"준비|필요|준비물", body) and not re.search(r"실험|보고서|리포트", body):
            return ("Runner를 사용하려면 무엇을 준비해야 하나요?",)
        if re.fullmatch(
                r"(?:그런데\s*|그럼\s*|그러면\s*)?(?:runner|러너)(?:의|로)?\s*"
                r"(?:(?:연결\s*(?:방식|방법|순서)(?:이|은|는|을)?\s*(?:무엇인가요|뭐야|뭔가요|뭐예요|알려\s*줘|알려주세요)?)"
                r"|(?:방식으로\s*)?연결(?:하려면|하려고\s*하면)?\s*어떻게\s*(?:해야\s*(?:하나요|해(?:요)?)|하나요|해(?:요)?))"
                r"[?!.\s]*", body.strip(), re.I):
            return ("Runner란 무엇인가요?", "Runner 연결은 어떤 순서로 하나요?")
    return ()

def _focused_headings(question: str) -> tuple[str, ...]:
    """Keep the applicable connection-specific evidence together, not generic result/Trace FAQs."""
    if no_install_connection_question(question):
        return _NO_INSTALL_HEADINGS
    topic = public_flow_topic(question)
    if topic:
        return _PUBLIC_FLOW_HEADINGS[topic]
    if question.startswith("시험 문제 세트 선택:") or re.search(
            r"(?:시험\s*문제\s*세트|평가팩).*(?:어떤|어느|무슨|추천|고르|골라|선택|뭘|뭐를|무엇을)", question):
        return ("어떤 시험 문제 세트를 고르면 되나요?", "연습 문항과 최종 평가 문항의 차이는 무엇인가요?")
    if question.startswith(f"{TOPIC}:") or is_access_policy_question(question):
        return (HEADING,)
    cli = cli_runner_heading(question)
    if cli:
        return (cli,)
    if re.search(r"slotagent-runner\s+login\b", question, re.I):
        return ("Runner 연결은 어떤 순서로 하나요?", "연결 코드는 어디서 받고, 얼마나 쓸 수 있나요?")
    if re.search(r"slotagent-runner\s+doctor\b", question, re.I):
        return ("doctor 는 무엇을 확인하나요?",)
    if re.search(r"slotagent-runner\s+run\b", question, re.I):
        return ("run 은 몇 번 실행해야 하나요?",)
    if (re.search(r"github|깃허브", question, re.I) and re.search(r"파일|명세", question)
            and re.search(r"가져|사용|가능|등록", question) and not troubleshooting_heading(question)):
        return ("GitHub에서 파일 명세를 가져올 수 있나요?", "파일 명세 연결: JSON 또는 YAML만 올리면 되나요?")
    if question.startswith("Runner와 파일 명세 비교:"):
        return ("파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?",)
    if question.startswith("정식 리포트 항목:"):
        return ("정식 리포트에서 무엇을 확인할 수 있나요?",)
    if question.startswith("Runner login 연결 코드 인증 오류 해결:"):
        return ("login 이 실패해요. (LINK_CODE_INVALID 등)", "doctor 는 무엇을 확인하나요?")
    if question.startswith("Runner 연결 순서:") and re.search(r"정리|전체", question.partition(":")[2]):
        return _RUNNER_RECAP_HEADINGS
    if question.startswith("Runner 연결 순서:") and re.search(r"정리|전체|처음|아까|돌아가", question):
        return ("Runner 연결은 어떤 순서로 하나요?", "Runner를 사용하려면 무엇을 준비해야 하나요?", "doctor 는 무엇을 확인하나요?")
    if question.startswith("파일 명세: GitHub JSON YAML 가져오기"):
        return ("GitHub에서 파일 명세를 가져올 수 있나요?", "파일 명세 연결: JSON 또는 YAML만 올리면 되나요?")
    if question.startswith("파일 명세: JSON YAML 형식"):
        return ("파일 명세 연결: JSON 또는 YAML만 올리면 되나요?",)
    if question.startswith("파일 명세: 등록부터 비교 실험까지 전체 순서"):
        return _FILE_RECAP_HEADINGS
    if question.startswith("파일 명세: 등록") and re.search(r"비교 실험", question):
        return ("파일 명세를 어떻게 등록하나요?", "정식 실험 초안은 어떻게 만드나요?", "처음 사용한다면 어떤 순서로 진행하나요?")
    if _runner_start_request(question):
        return _RUNNER_START_HEADINGS
    if question.startswith("Runner doctor 점검:") or _runner_verification(question):
        return ("doctor 는 무엇을 확인하나요?", "실행 프로그램을 CLI Runner에 어떻게 연결하나요?")
    if verdict_definition_question(question):
        return (VERDICT_HEADING,)
    troubleshooting = troubleshooting_heading(question)
    if troubleshooting:
        # Preserve the more specific, established login and doctor FAQs.
        if troubleshooting == TROUBLESHOOTING_HEADINGS["Runner"]:
            if re.search(r"\blogin\b|로그인|LINK_CODE_INVALID|PROFILE_EXISTS", question, re.I):
                return ("login 이 실패해요. (LINK_CODE_INVALID 등)",)
            if re.search(r"\bdoctor\b", question, re.I):
                return ("doctor 는 무엇을 확인하나요?",)
        if troubleshooting == TROUBLESHOOTING_HEADINGS["파일 명세"] and re.search(r"도구.*(?:호출|실행|실패)", question):
            return ("파일 명세로 등록했는데 도구가 실행되지 않아요.", troubleshooting)
        if troubleshooting == TROUBLESHOOTING_HEADINGS["외부 API"] and re.search(r"인증|401|403", question):
            return (troubleshooting, "API A/B 비교에 실패했어요.")
        return (troubleshooting,)
    workflow = connection_workflow_headings(question)
    if workflow:
        return workflow
    methods = sum(bool(re.search(pattern, question, re.I)) for pattern in (r"파일\s*명세|구성\s*명세", r"runner|러너", r"외부\s*api|api\s*연결"))
    if ((not methods and re.search(r"연결\s*(?:방법|방식|종류)", question))
            or (re.search(r"세\s*가지|3\s*가지", question) and re.search(r"연결|방식|비교", question))
            or (methods == 3 and _CONNECTION_COMPARE.search(question))):
        overview = ("파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?",)
        return (*overview, "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?") if _EXTERNAL_API.search(question) else overview
    if question.startswith("Runner 연결 순서:") and _RUNNER_ORDINAL.search(question):
        order = ("Runner 연결은 어떤 순서로 하나요?",)
        return (*order, "doctor 는 무엇을 확인하나요?") if _RUNNER_FOURTH.search(question) else order
    if _EXTERNAL_API.search(question) and not (
            re.search(r"파일\s*명세|runner|러너", question, re.I) and _CONNECTION_COMPARE.search(question)):
        if _EXTERNAL_LIMIT.search(question):
            return (_API_LIMITS, _API_RESULTS)
        if _EXTERNAL_METRICS.search(question):
            return (_API_RESULTS, _API_LIMITS)
    return ()


def _search_question(question: str) -> str:
    if (re.search(r"파일\s*명세|구성\s*명세", question)
            and re.search(r"runner|러너", question, re.I)
            and re.search(r"\bapi\b", question, re.I)
            and _CONNECTION_COMPARE.search(question)):
        return "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?"
    if _SERVICE_OVERVIEW.search(question) or re.search(r"(?:slot\s*agent|슬롯\s*에이전트)\s*(?:가|는|이)?\s*(?:뭐야|뭐예요|뭐에요|무엇인가요)", question, re.I):
        return "SlotAgent란 무엇인가요?"
    return question

# Spelling/loanword variants, not an answer lookup table.
_ALIASES = (
    (r"(?<=[a-z0-9])(?:이란|란)(?![가-힣])|(?<=[가-힣])이란(?![가-힣])", " 정의 "),
    (r"파일\s*명세|명세\s*파일|구성\s*명세", "파일 명세"),
    (r"레포트|보고서", "리포트"),
    (r"인증\\s*키|api\\s*key", "api 키"),
    (r"러너", "runner"),
    (r"트레이스", "trace"),
    (r"멀티\s*턴|multi[ -]?turn", "멀티턴"),
    (r"챗\s*봇", "챗봇"),
    (r"슬롯\s*봇|slotbot|chatbot", "챗봇"),
    (r"슬롯\s*에이전트", "slotagent"),
    (r"성공율", "성공률"),
    (r"신뢰\s*구간", "신뢰구간"),
    (r"비\s*열등", "비열등"),
    (r"응답\s*(?:속도|시간)|호출\s*경과\s*시간|소요\s*시간", "응답 시간"),
    (r"다운\s*로드", "다운로드"),
    (r"평가\s*팩", "평가팩"),
    (r"깃허브", "github"),
    (r"소스\s*코드", "소스 코드"),
    (r"올려(?:야|도|서)?|올리(?:면|는|기)?", "업로드"),
    (r"(?:돌아가|작동하)(?:고|지|는|면)?", "실행"),
    (r"연결하면", "연결"),
    (r"적은데|저렴한|저렴하면|저렴한데|싸지만|싸면|싸는데", "낮은"),
    (r"멈추(?:려면|기|는|고)?|중지|정지|중단", "멈추기"),
    (r"못\s*보는|볼\s*수\s*없는", "확인 불가"),
    (r"선택(?:할까|해야|하는|하면|해요)?", "선택"),
    (r"연결(?:해서|해요|하나요|하면)", "연결"),
    (r"비교(?:해요|해|하나요|한다는|해야|하는)", "비교"),
    (r"같은\s*조건|동일한\s*조건", "동일 조건"),
    (r"\ba\s*/\s*b\b", "ab"),
)
_STOP_WORDS = frozenset({
    "어떻게", "어떤", "무엇", "무슨", "왜", "뭐", "어디", "언제", "얼마나", "나요", "인가요", "할까요",
    "알려줘", "알려주세요", "알려", "설명해", "설명해주세요", "해주세요", "해줘", "주세요", "보여줘", "보여주세요",
    "궁금해", "궁금합니다", "말해줘", "좀", "제발", "이게", "그게", "그런데", "그럼", "또", "있나요", "되나요",
    "됩니다", "있어요", "없어요", "하나요", "인가", "이란", "란", "하는", "하고", "대한", "대해", "사용자",
    "차이는", "차이가", "가요", "있는", "해요", "싶어요", "싶어", "가능한가요", "가능해", "가능한지", "하나",
    "하는지", "없어", "없나요", "이유", "도중", "만들지", "뭐야", "뜻", "이런", "그런", "뭐를", "개를", "있나", "해야",
    "가이드", "사용법", "괜찮나요", "괜찮아요", "괜찮아",
    "the", "a", "an", "is", "what", "how", "why", "please", "can", "i", "to", "do", "does", "me", "about",
})
_SUFFIXES = re.compile(
    r"(에서는|으로는|에게는|으로도|에서|에게|으로|까지|부터|처럼|라는|이라면|이라도|이란|이랑|랑|는|은|이|가|을|를|의|와|과|도|에|로|만)$"
)


def _token_groups(text: str) -> list[list[str]]:
    text = unicodedata.normalize("NFKC", text).casefold()
    for pattern, replacement in _ALIASES:
        text = re.sub(pattern, replacement, text)
    groups = []
    for word in re.findall(r"[a-z0-9]+|[가-힣]+", text):
        if word in _STOP_WORDS or len(word) == 1:
            continue
        if word[0] >= "가":
            stem = _SUFFIXES.sub("", word)
            if len(stem) >= 2:
                word = stem
            if word in _STOP_WORDS:
                continue
            # Whole words plus overlapping Korean bigrams preserve compounds and particles.
            tokens = [word]
            if len(word) > 2:
                tokens.extend(word[i:i + 2] for i in range(len(word) - 1))
            groups.append(tokens)
        else:
            groups.append([word])
    return groups


def _tokens(text: str) -> list[str]:
    return [token for group in _token_groups(text) for token in group]


@dataclass(frozen=True)
class GuideSection:
    heading: str
    text: str
    path: str
    document_version: str
    content_sha256: str


@dataclass(frozen=True)
class GuideHit:
    section: GuideSection
    score: float


def _read_sections() -> tuple[GuideSection, ...]:
    # Only this checked-in, user-facing document is searchable. No glob or arbitrary path.
    root = Path(__file__).resolve().parents[4]
    path = root / PUBLIC_MANUAL
    if path.resolve() != path or not path.is_file():
        raise FileNotFoundError("Public SlotAgent guide is unavailable")
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    match = re.search(r"문서 버전:\s*([\d.]+)", text)
    if not match:
        raise ValueError("Public guide must declare its version")
    digest = hashlib.sha256(raw).hexdigest()
    sections = []
    seen = set()
    # Stop at any following H1/H2/H3 heading rather than attaching a different topic.
    for match_section in re.finditer(r"(?ms)^### ([^\n]+)\n(.*?)(?=^#{1,3} |\Z)", text):
        heading, body = (part.strip() for part in match_section.groups())
        if not heading or not body or heading in seen or len(heading) + len(body) + 1 > MAX_SECTION_CHARS:
            raise ValueError("Public guide has an empty, duplicated or oversized section")
        seen.add(heading)
        sections.append(GuideSection(heading, body, PUBLIC_MANUAL, match[1], digest))
    if not sections:
        raise ValueError("Public guide contains no searchable sections")
    return tuple(sections)


class GuideIndex:
    """Deterministic lexical search with a conservative no-match gate."""

    def __init__(self) -> None:
        self.sections = _read_sections()
        documents = [_tokens((section.heading + " ") * 3 + section.text) for section in self.sections]
        self._words = tuple(set(document) for document in documents)
        self._index = BM25Okapi(documents)
        self._unknown_weight = max(1.0, self._index.average_idf)

    def search(self, question: str) -> tuple[GuideHit, ...]:
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUERY_CHARS:
            return ()
        if _SERVICE_OVERVIEW.search(question) and re.search(r"사용|시작", question):
            overview = self.search("SlotAgent란 무엇인가요?")
            steps = self.search("처음 사용한다면 어떤 순서로 진행하나요?")
            return (*overview[:1], *steps[:1])
        # Exact section titles still rank their own section first. For ambiguous
        # connection-specific questions, include the authoritative sections only.
        cli = cli_runner_heading(question)
        if cli:
            matches = tuple(GuideHit(section, 0.0) for section in self.sections if section.heading == cli)
            if matches:
                return matches
        if not any(section.heading == question.strip() for section in self.sections):
            headings = _focused_headings(question)
            if headings:
                by_heading = {section.heading: section for section in self.sections}
                if all(heading in by_heading for heading in headings):
                    return tuple(GuideHit(by_heading[heading], 0.0) for heading in headings)
        groups = _token_groups(_search_question(question))
        words = list(dict.fromkeys(token for group in groups for token in group))
        if not words:
            return ()
        weights = {word: max(0.1, self._index.idf.get(word, self._unknown_weight)) for word in words}
        total_weight = sum(weights.values())
        scores = self._index.get_scores(words)
        ranked = []
        for section, own, score in zip(self.sections, self._words, scores, strict=True):
            if section.heading in CLI_RUNNER_HEADINGS and not (_CLI_EXPLICIT.search(question) or _RUNNER_MENTION.search(question)):
                continue
            shared = own.intersection(words)
            coverage = sum(weights[word] for word in shared) / total_weight
            # Several bigrams from a single word are not independent evidence.
            matched_groups = sum(bool(own.intersection(group)) for group in groups)
            if (len(shared) >= min(2, len(words)) and score >= MIN_SCORE and coverage >= MIN_COVERAGE
                    and (len(groups) < 3 or matched_groups >= 2)):
                ranked.append(GuideHit(section, float(score)))
        return tuple(sorted(ranked, key=lambda hit: (-hit.score, hit.section.heading))[:TOP_K])


@lru_cache(maxsize=1)
def get_guide_index() -> GuideIndex:
    return GuideIndex()


def search_public(question: str) -> tuple[GuideHit, ...]:
    # The prototype remains opt-in; lazy import leaves ordinary BM25 unchanged.
    from slotagent.chatbot import guide_hybrid

    index = get_guide_index()
    mode = guide_hybrid.mode()
    if mode == "A" or no_install_connection_question(question):
        return index.search(question)
    if mode == "B":
        return guide_hybrid.normalized_hits(index, question)
    if mode == "C2":
        scorer = guide_hybrid.runtime_scorer()
    else:
        scorer = guide_hybrid.offline_scorer() if mode == "C0" else guide_hybrid.semantic_scorer()
    return guide_hybrid.search(index, question, scorer)


def retrieve(query: dict) -> dict:
    """Reader-compatible payload for later router integration; no user IDs or paths used."""
    try:
        hits = search_public(query.get("text", ""))
    except (OSError, UnicodeError, ValueError):
        return {"lines": ["지금은 사용법 안내를 불러올 수 없어요. 잠시 후 다시 질문해 주세요."], "citations": [], "found": False}
    if not hits:
        return {"lines": ["질문에 맞는 사용법을 찾지 못했어요. 어떤 상황인지 조금 더 구체적으로 알려 주세요."],
                "citations": [], "found": False}
    data = {
        "lines": [f"{hit.section.heading}\n{hit.section.text}" for hit in hits],
        "citations": [{"path": hit.section.path, "heading": hit.section.heading,
                       "document_version": hit.section.document_version, "content_sha256": hit.section.content_sha256}
                      for hit in hits],
        "found": True,
    }
    if no_install_connection_question(query.get("text", "")) and {hit.section.heading for hit in hits} == set(_NO_INSTALL_HEADINGS):
        api_scope = next(hit.section.text for hit in hits if hit.section.heading == _NO_INSTALL_HEADINGS[0])
        return {**data, "authoritative_guide": True, "answer": (
            "이미 실행 가능한 외부 API 두 개가 준비되어 있다면 별도 Runner 설치 없이 웹에서 A/B 비교하는 방식이 간편합니다. "
            + api_scope + "\n파일 명세 방식도 PC에 Runner를 설치할 필요는 없지만 SlotAgent JSON/YAML 명세를 등록해야 합니다. "
            "Runner 방식은 내 PC에 Runner 설치가 필요합니다. 외부 API A/B 비교는 정식 평가·교체 판정과 구분됩니다.")}
    cli = cli_runner_heading(query.get("text", ""))
    if cli and len(hits) == 1 and hits[0].section.heading == cli:
        answer = hits[0].section.text
        # These details are enforced by eng_limits.check_register/check_runner_link
        # and displayed verbatim in local-agent.tsx, respectively.
        if cli == "Runner를 사용하려면 무엇을 준비해야 하나요?" and _CLI_PLAN.search(query.get("text", "")):
            answer = "무료 계정은 Runner 등록·연결 및 설치 명령 발급을 사용할 수 없습니다. " + answer
        if cli == "실행 프로그램을 CLI Runner에 어떻게 연결하나요?":
            connection_check = " 연결 화면에 **내 PC와 연결됐습니다**가 표시되면 연습 문항을 시작할 수 있습니다."
            if cli_config_command_question(query.get("text", "")):
                answer = ("실행 프로그램형은 login·doctor·run을 별도로 실행할 필요가 없습니다. "
                          "화면의 slotagent-runner agent 명령으로 연결하고 터미널을 유지하세요."
                          + connection_check + " 설정 파일형은 slotagent-runner start로 연결·점검·비교 대기를 한 번에 진행합니다. 기존 login → doctor → run도 사용할 수 있습니다. 이전 Runner는 배포 후 다시 설치하세요.")
            else:
                answer += connection_check + " 실행 프로그램형은 login이나 doctor 명령을 별도로 실행할 필요가 없습니다."
        return {**data, "authoritative_guide": True, "answer": answer}
    if verdict_definition_question(query.get("text", "")):
        section = next((hit.section for hit in hits if hit.section.heading == VERDICT_HEADING), None)
        if section:
            lines = section.text.splitlines()
            rows = [line.strip().strip("|").split("|") for line in lines if line.strip().startswith("|")]
            rows = [[cell.strip() for cell in row] for row in rows]
            if (len(rows) >= 3 and len(rows[0]) == 2 and all(len(row) == 2 for row in rows)
                    and all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in rows[1])):
                note = "\n".join(line for line in lines if not line.strip().startswith("|")).strip()
                return {**data, "authoritative_guide": True, "table": {
                    "headers": rows[0], "rows": rows[2:], "note": note}, "answer": section.text}
    # A two-way contextual comparison must not turn into the third connection method.
    # Extract both verbatim, from the retrieved public manual, rather than asking
    # a generative model to decide which subjects the user meant.
    if query.get("text", "").startswith("Runner와 파일 명세 비교:"):
        for hit in hits:
            if hit.section.heading != "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?":
                continue
            pair = [re.sub(r"^\d+\. ", "", line) for line in hit.section.text.splitlines()
                    if re.match(r"^\d+\. (?:파일 명세|Runner(?:\(Plus\))?):", line)]
            if len(pair) == 2 and any(line.startswith(("Runner:", "Runner(Plus):")) for line in pair):
                return {**data, "answer": "\n".join(line.replace("Runner(Plus):", "Runner: (Plus 전용)", 1) for line in pair), "generation_status": "extractive_comparison",
                        "authoritative_guide": True}
    text = query.get("text", "")
    headings = {hit.section.heading for hit in hits}
    topic = public_flow_topic(text)
    if topic and headings == set(_PUBLIC_FLOW_HEADINGS[topic]):
        # A validated explicit public workflow must not become an unrelated
        # FAQ when the generator is absent, times out or rejects its output.
        if topic == "experiment_readiness":
            answer = (
                "네, 필요한 조건을 충족하면 가능해요. 등록만으로 실험이 자동 실행되지는 않아요. 정식 비교는 비교 가능한 슬롯과 후보를 선택하고 "
                "평가팩·문항 수·반복 횟수·예산을 확인해 초안을 저장한 뒤 실행을 시작하세요. "
                "Runner 방식은 실행 전에 doctor 점검을 통과해야 하고, 외부 API는 정식 실험과 별도의 참고용 비교입니다. "
                "현재 등록 상태나 이용 권한은 실험 준비 화면에서 확인해 주세요."
            )
        else:
            answer = hits[0].section.text
        return {**data, "authoritative_guide": True, "answer": answer}
    # Preserve the full, retrieved procedure for a contextual recap. In particular,
    # the generator must not drop preparation, troubleshooting or an approval step.
    if text.startswith("Runner 연결 순서:") and headings == set(_RUNNER_RECAP_HEADINGS):
        return {**data, "authoritative_guide": True, "answer":
                "Runner 연결부터 실행까지의 순서예요.\n"
                "1. 준비: Plus 계정과 Python 또는 uv가 있는 PC에서 웹의 설치 명령을 10분 안에 실행하세요. 저장소 복제나 backend 폴더는 필요 없습니다. 인증정보는 Runner PC에만 두세요.\n"
                "2. 연결 코드: 웹의 내 에이전트에서 연결 코드 받기를 누르세요. 10분 내 한 번만 쓸 수 있어요.\n"
                "3. 방식 선택: 실행 프로그램형은 웹에 이름만 등록하고 slotagent-runner agent 명령을 PowerShell에서 실행해 프로그램 파일·모델 회사·필요한 키를 입력하세요. 버전 이름은 자동으로 붙습니다. 설정 파일형은 화면의 slotagent-runner start 명령으로 연결·모델 키 입력·점검·비교 대기를 진행하세요. 아래 단계는 기존 개별 명령으로도 가능합니다.\n"
                "4. 연결 검증: 같은 서버 주소와 프로필, MCP 설정 파일로 doctor를 실행해 모든 항목이 PASS인지 확인하세요.\n"
                "5. 오류 발생 시: LINK_CODE_INVALID는 새 연결 코드로 다시 login 하세요. doctor 실패 시 토큰·API 키·MCP 인증 환경을 점검하고 doctor를 다시 실행하세요.\n"
                "6. 실행: start 터미널을 유지하면 점검이 통과한 후 비교 작업을 기다렸다가 풀이·제출합니다. 기존 run 명령도 사용할 수 있습니다. 이전 Runner는 배포 후 다시 설치하세요."}
    if text.startswith("파일 명세: 등록부터 비교 실험까지 전체 순서") and headings == set(_FILE_RECAP_HEADINGS):
        return {**data, "authoritative_guide": True, "answer":
                "파일 명세 등록부터 결과 확인까지의 순서예요.\n"
                "1. 홈에서 새 비교를 시작하고 파일 업로드로 연결을 선택하세요.\n"
                "2. 명세 준비: JSON 또는 YAML 예시를 수정해 직접 업로드하거나 공개 GitHub의 명세 파일을 가져오세요. 비공개 저장소는 직접 업로드하고, 명세에는 API 키나 토큰을 넣지 마세요.\n"
                "3. 이름·업무 목적·모델·도구 정보와 읽기/쓰기 구분을 확인한 뒤 등록하세요.\n"
                "4. 비교 가능한 슬롯과 후보를 고르고 평가팩을 선택하세요. 화면의 비교 제한도 확인하세요.\n"
                "5. 실험 계획에서 문항 수·반복 횟수·예산을 확인한 뒤 초안을 저장하세요. 초안 저장만으로 실행되지 않아요.\n"
                "6. 실행 화면에서 확인 후 실행을 시작하고, 채점·통계 분석이 끝나면 결과와 리포트를 확인하세요."}
    if _runner_start_request(text) and {hit.section.heading for hit in hits} == set(_RUNNER_START_HEADINGS):
        # Ground the whole linking sequence in the three retrieved public FAQs,
        # rather than letting the generator stop after obtaining a connection code.
        return {**data, "authoritative_guide": True, "answer":
                "Plus 계정으로 웹에서 설치 명령을 받아 10분 안에 실행하세요. 저장소는 필요 없어요.\n실행 프로그램형은 웹에 이름만 등록하고 slotagent-runner agent 명령을 PowerShell에서 실행해 파일·모델 회사·필요한 키를 입력한 뒤 터미널을 유지하세요. 설정 파일형은 다음 순서로 연결합니다.\n"
                "1. 웹의 내 에이전트에서 Runner 방식으로 등록한 에이전트의 연결 코드 받기를 누르세요. "
                "코드는 10분 동안 한 번만 사용할 수 있어요.\n"
                "2. Runner PC의 PowerShell에서 화면의 slotagent-runner start 명령을 실행하고 요청되는 연결 코드와 본인의 모델 API 키를 입력하세요.\n"
                "3. start가 연결과 doctor 점검을 진행하고 비교를 기다립니다. 모든 점검이 PASS인지 확인하세요. 기존 login 및 doctor 명령으로도 직접 확인할 수 있습니다. "
                "연결 확인에는 기존 run을 별도로 실행할 필요가 없어요. 이전 Runner는 배포 후 다시 설치하세요. 인증정보는 채팅에 입력하지 마세요."}
    if _runner_verification(text) and any(hit.section.heading == "doctor 는 무엇을 확인하나요?" for hit in hits):
        return {**data, "authoritative_guide": True, "answer":
                "실행 프로그램형은 화면의 slotagent-runner agent 명령을 실행하고 터미널을 유지하세요. 웹에 내 PC와 연결됐습니다가 표시되면 연결 성공입니다. login·doctor는 필요하지 않습니다.\n설정 파일형은 Runner PC에서 slotagent-runner start의 점검 결과를 확인하세요. 기존 login을 완료한 뒤 doctor를 직접 실행해도 됩니다. "
                "프로필·서명 키, 서버 주소·연결, Runner 토큰, 모델 API 키와 MCP 설정의 점검 항목이 모두 PASS이면 연결 검증을 통과한 것입니다. "
                "doctor는 run 전에 실행하는 점검이므로 Runner가 작업을 실행 중일 필요는 없어요. "
                "실패 코드가 있으면 해결 후 doctor를 다시 실행하고, 모두 통과한 뒤 run을 진행하세요."}
    workflow = connection_workflow_headings(text)
    if workflow and headings == set(workflow):
        if text.startswith("파일 명세:") and re.search(r"등록.*(?:제대로|정상|성공|됐|되었).*확인", text):
            return {**data, "authoritative_guide": True, "answer":
                    "등록 완료 화면의 **에이전트를 등록했어요**와 **설정을 서버에 저장했어요** 문구를 확인하세요. "
                    "파일 명세 검증 및 등록이 성공하면 내 에이전트 목록에서 등록한 이름과 구성을 확인하세요. "
                    "등록 이후 비교 가능한 슬롯이 표시되는지도 확인하세요. 등록 성공과 실제 도구 실행 성공은 다릅니다. "
                    "등록 오류가 있다면 화면의 검증 메시지를 확인하세요."}
        if workflow == ("파일 명세를 어떻게 등록하나요?", "정식 실험 초안은 어떻게 만드나요?"):
            return {**data, "authoritative_guide": True, "answer":
                    "등록을 마쳤다면 내 에이전트 목록에서 비교할 에이전트를 선택하고 비교 만들기로 이동하세요. "
                    "비교 가능한 슬롯에서 같은 슬롯의 후보를 선택하고 시험 문제 세트와 반복 횟수 등 조건을 설정한 뒤 실험 초안을 검토하세요."}
        if workflow == ("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?", _API_LIMITS):
            return {**data, "authoritative_guide": True, "answer":
                    "로그인 후 무료 회원도 운영자가 서버에 설정한 두 API의 참고용 A/B 진단은 이용할 수 있습니다. "
                    "다만 서버에 대상이 설정되어 있어야 하며 정식 평가나 순위를 제공하지 않습니다. "
                    "다른 에이전트와의 정식 비교 및 외부 에이전트 평가는 Plus 전용입니다."}
        if workflow == ("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?", _API_RESULTS) and re.search(r"어떤\s*정보|무슨\s*정보|필요|준비", text):
            # Keep the supported connection modes grounded in the retrieved
            # manual, so a later release can change the documented scope without
            # leaving an outdated restriction in this response template.
            scope = next(hit.section.text for hit in hits if hit.section.heading == workflow[0])
            return {**data, "authoritative_guide": True, "answer":
                    "서버 지정 방식에서는 운영자가 API URL과 인증 정보를 준비하며, "
                    "A/B 비교에는 서로 다른 API A·B가 필요합니다.\n" + scope + "\n"
                    "사용자는 로그인 후 API A/B 비교 화면에서 읽기 전용 질문(최대 5개)을 입력하고 실행에 동의하세요. "
                    "API 키나 비밀값은 챗봇에 입력하지 마세요. 참고용 진단은 정식 평가와 별개이며 "
                    "정식 외부 에이전트 평가는 Plus 전용입니다."}
        return {**data, "authoritative_guide": True, "answer": "\n\n".join(hit.section.text for hit in hits)}
    if same_history_period_question(text) and any(hit.section.heading == HEADING for hit in hits):
        return {**data, "authoritative_guide": True, "answer":
                "아니요. 일반 챗봇 대화 이력은 기간 제한 없이 유지됩니다. "
                "다만 조회 권한이 없는 실험 데이터를 인용한 과거 답변은 보호됩니다."}
    # Short availability questions should not expand into an unrelated registration tutorial.
    if (re.search(r"github|깃허브", text, re.I)
            and re.search(r"사용할\s*수|가능|지원|쓸\s*수", text)
            and not re.search(r"어떻게|방법|절차|순서|상세|자세", text)):
        for hit in hits:
            if hit.section.heading == "GitHub에서 파일 명세를 가져올 수 있나요?":
                return {**data, "authoritative_guide": True, "answer":
                        "네. 파일 명세 등록 화면의 GitHub 파일 가져오기에서 공개 저장소의 JSON/YAML 파일을 가져올 수 있어요. "
                        "비공개 저장소는 직접 파일 업로드를 이용해 주세요. 저장소 전체 가져오기는 지원하지 않아요."}
    # An unspecified authentication error after connection checks is not necessarily login.
    if text.startswith("Runner login 연결 코드 인증 오류 해결:"):
        original = text.partition(":")[2]
        if not re.search(r"LINK_CODE_INVALID|PROFILE_EXISTS|SERVER_URL_INVALID|LOGIN_API_UNAVAILABLE|"
                         r"LOGIN_INPUT_UNAVAILABLE|login|로그인|doctor|MCP|API\s*키|토큰", original, re.I):
            headings = {hit.section.heading for hit in hits}
            if "login 이 실패해요. (LINK_CODE_INVALID 등)" in headings:
                # Attach the exact manual sections supporting the stage distinction.
                evidence = [hit.section for hit in hits if hit.section.heading == "login 이 실패해요. (LINK_CODE_INVALID 등)"]
                evidence += [section for section in get_guide_index().sections
                             if section.heading in {"doctor 는 무엇을 확인하나요?", "MCP 설정 파일은 어떻게 준비하나요?"}]
                if len(evidence) != 3:
                    return data
                return {**data, "lines": [f"{section.heading}\n{section.text}" for section in evidence],
                        "citations": [{"path": section.path, "heading": section.heading,
                                       "document_version": section.document_version, "content_sha256": section.content_sha256}
                                      for section in evidence],
                        "authoritative_guide": True, "answer":
                        "인증 오류는 어느 단계에서 발생했는지에 따라 해결 방법이 달라요.\n"
                        "- login에서 LINK_CODE_INVALID: 코드가 틀렸거나 만료(10분)되었거나 이미 사용된 경우예요. 웹에서 새 연결 코드를 받아 다시 login 하세요.\n"
                        "- doctor에서 인증 실패: login 때와 같은 프로필·서버 주소인지 확인하고, 실패 코드에 따라 Runner 토큰이나 모델 API 키 환경 변수를 확인하세요.\n"
                        "- MCP 인증 실패: MCP 설정에 필요한 인증 환경 변수가 같은 PowerShell 창에 설정돼 있는지 확인하세요.\n"
                        "수정한 뒤 doctor를 다시 실행해 모든 항목이 PASS인지 확인하세요.\n"
                        "오류가 난 단계와 오류 코드(비밀값 제외)를 알려주세요. 점검이 통과하기 전에는 run을 실행하지 마세요."}
    return data
