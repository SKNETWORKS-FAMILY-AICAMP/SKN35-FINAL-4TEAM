"""Shared vocabulary for general result-access policy questions."""

import re

TOPIC = "실험 결과와 리포트 조회 기간 정책"
HEADING = "실험 결과와 리포트는 언제까지 조회할 수 있나요?"
RESOURCE = re.compile(r"결과|리포트|레포트|보고서|pdf|(?:대화|채팅)\s*(?:이력|기록|내역)|실험\s*목록", re.I)
ACCESS = re.compile(r"조회|열람|접근|보관|다운\s*로드|볼\s*수|확인|남아|남는|유지|삭제|사라")
PERIOD = re.compile(r"언제\s*까지|얼마\s*동안|얼마나\s*(?:오래|보관|볼|확인|남아|유지)|며칠|몇\s*일|7\s*일|기간|기한|계속")
PLAN = re.compile(r"무료|유료|free|plus|플러스|구독", re.I)
CONDITION = re.compile(r"만료|갱신|제한|연장|조건|끝나|끝난|끝나면|재\s*구독|다시\s*구독")
SHORT_PLAN = re.compile(
    r"(?:그럼|그러면|그리고)?\s*(?:무료|유료|free|plus|플러스)\s*(?:회원|사용자|요금제|플랜)?\s*(?:은|는|도)?\s*[?？]?",
    re.I,
)


def same_history_period_question(text: str) -> bool:
    return bool(re.search(r"(?:대화|채팅)\s*(?:이력|기록|내역)", text)
                and re.search(r"같은\s*기간|동일한?\s*기간|기간도\s*같|똑같은\s*기간", text)
                and re.search(r"적용|같|동일", text))


def is_access_policy_question(text: str) -> bool:
    return same_history_period_question(text) or bool(RESOURCE.search(text) and ACCESS.search(text)
                and (PERIOD.search(text) or (PLAN.search(text) and CONDITION.search(text))))
