# SlotAgent 문서 목차

## 주제별 문서

각 폴더의 목차에서 안내·상세 설계·검토 자료를 찾는다. 날짜가 붙은 자료는 당시의 설계나 관찰을 보존한다. 최신 작업 상태는 [인계 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/handoff.md)을 따른다.

| 폴더 | 내용 |
|---|---|
| [개요](overview/README.md) | 서비스 목적·범위·소개와 화면 |
| [역할](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/roles/README.md) | ①~④ 분담·협업·진행 관리 |
| [실험](experiments/README.md) | 비교 조건·실행·견적·엔진 검증 |
| [평가](evaluation/README.md) | 평가팩·규칙·쓰기 승인·판정기·검수 자료 |
| [통계](statistics/README.md) | 표본 수·비교와 판정·리포트 |
| [구조](architecture/README.md) | 기술 구성·MCP·오케스트레이터 |
| [챗봇](chatbot/slotbot_validation.md) | SlotBot 검증 결과와 설계 문서 링크 |
| [산출물](deliverables/README.md) | 제출 문서 모음 |

## 공통 기준과 진행

- [handoff](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/handoff.md): 최근 작업·검증·남은 일
- [checklist](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/checklist.md): 역할별 할 일과 완료 상태
- [decisions_pending](decisions_pending.md): 결정과 팀 확인 대상
- [capabilities](capabilities.md): 문항과 도구의 기능 이름표
- [초기 검토 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/review_1122.md): 11월 22일 공동 검토 이력

공통 작업 문서는 기존 작업 지침과 코드 참조를 위해 루트에 유지한다. 생성 JSON도 현재 경로를 유지하며 [평가 자료 목차](evaluation/README.md)에서 분류해 연결한다. 외부 참조가 있는 옛 Markdown 경로에는 새 위치 안내만 남긴다. 화면 이미지는 `images/`에서 관리한다.

## 원본과 설명의 경계

데이터 계약 원본은 [contracts](../contracts/), DB 이름 원본은 [NAMES.md](../backend/db/NAMES.md), 평가팩과 상세 문항 원본은 [packs](../packs/README.md)다. 이 폴더의 안내가 계약을 새로 정의하거나 미정 정책을 확정하지 않는다.
