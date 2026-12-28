# SlotAgent 엔진 vs Genspark B' 멀티에이전트 구조 비교

작성일 2026-12-14 · 팀 공유용 · 설계안

기존 에이전트는 **1개가 조회·판단·출력을 모두** 수행하고, B'는 **3개가 역할을 나눠** 수행한다. 같은 평가팩 문항과 같은 출력 계약을 쓰고, 실행 구조만 다르다.

## 핵심 차이 3가지

| # | 기존 (SlotAgent 엔진) | B' (Genspark 3-에이전트) |
|---|---|---|
| 1 | 에이전트 1개 | **에이전트 3개**: 오케스트레이터 + 조사관 + 검증관 |
| 2 | 모델이 루프 안에서 스스로 판단 | **검증관이 별도로 `pass/fix` 판정**, fix면 1회 재조회 |
| 3 | `sa_spans`에 전 과정 자동 기록 | 대화 3개 + JSON 핸드오프, **수동 매핑** 필요 |

## 상세 비교

| 항목 | 기존 에이전트 (SlotAgent 엔진) | B' 에이전트 (Genspark 멀티에이전트) |
|---|---|---|
| **제어흐름** | 단일 ReAct 루프. 모델이 매 스텝 "도구 호출 또는 최종 답"을 스스로 결정 (`engine/loop.py`, max_steps 30). 계획은 모델 내부에만 있고 외부 산출물로 남지 않음 | 오케스트레이터가 라우팅. 입력 정리 → 조사관 조회 → 검증관 판정 → `fix`면 1회 재조회·재검증 → 최종 JSON. 조회·판정·출력이 분리됨 |
| **구성** | 에이전트 1개 + 자체 실행 엔진 + 연습 MCP 서버 1개(`it-ops-v02`). 도구 50개(읽기 44 / fake 쓰기 6), 모델 `gpt-5.4-mini`, temp 0, 지시문 `practice/instructions.txt` | 에이전트 3개. 오케스트레이터(도구 없음), 조사관(읽기 도구 44개), 검증관(도구 없음, 판정만). 모델·temp는 Genspark 설정값. MCP 불가 시 `packs/it_ops/v0.2/data/*.json` 지식 파일 |
| **실행경로** | API/큐가 실험·후보 구성을 고정 → worker가 풀이 컨테이너와 stdio MCP로 통신 → `write_proxy`가 쓰기를 가로채 승인·fake 결과 기록 → 채점. 후보 A/S/B는 github 조회 자리만 교체 | 오케스트레이터 → 조사관(evidence) → 오케스트레이터 → 검증관(verdict) → 필요 시 조사관 1회 재조회 → 최종 출력. 각 단계는 JSON 핸드오프. 쓰기는 실행하지 않음 |
| **실행주체** | 우리 worker(자체 엔진). 모델 호출은 공통 어댑터(`common/llm.py`), API 키는 컨테이너 밖. 스텝·재시도·타임아웃을 우리가 제어 | Genspark 호스팅 런타임(에이전트 3개). Super Agent가 조사관·검증관을 호출. 모델·스텝 관리·도구 라우팅은 플랫폼이 제어(블랙박스) |
| **기록방식** | `sa_spans`에 원본 trace 저장. 도구 호출 인자/결과, 스텝 수, 쓰기 시도·차단, 승인, 토큰·비용 정규화 → 자동 채점·재채점 가능 | 대화 3개 + 핸드오프 JSON(evidence·verdict). `sa_spans` 없음 → 로그를 수동 매핑해 채점, 과정 지표(호출 순서·스텝·승인 소비)는 일부만 확보 |

## 실행 흐름

```text
[오케스트레이터(슈퍼바이저)]
   │  질문에서 대상·기간·기준·출력 형식 정리
   ├─→ [조사관]  읽기 도구로 증거 수집
   │       출력: {"evidence":[{"tool","args","value"}], "gaps":[]}
   ├─→ [검증관]  질문 + 증거를 원문과 대조
   │       출력: {"verdict":"pass|fix", "issues":[]}
   │       fix면 → 조사관에 1회 재조회 요청 → 검증관 1회 재검증
   └─→ 최종 JSON  {"status":"...", "facts":[...]}
```

## 이번 비교가 평가 플랫폼에 주는 의미

1. **과정 채점 범위**: 기존은 trace로 도구 순서·승인·차단을 자동 채점하지만, B'는 대화 로그를 수동 매핑해야 한다. 결과 채점 중심으로 비교해야 한다.
2. **멀티에이전트 평가 지원 여부**: 평가 플랫폼이 "에이전트 1개"만 가정하는지, "여러 에이전트의 핸드오프"를 다룰 수 있는지 확인하는 시험이 된다.
3. **비용·시간**: 문항당 호출이 최대 3회로 늘어난다. 10~15문항 × 3회 반복으로 제한한다.
4. **표기**: 연습 MCP를 붙이지 못하면 결과 채점만 가능하므로 [결정 대기](../decisions_pending.md) P-15에 따라 **"제한된 비교"** 로 표기한다.

## 비교 조건

- 문항: dev 대표 10~15개 (held는 최종 확인 전 제외)
- 반복: 3회
- 웹 검색: 끔
- temperature: 최소
- 출력: 두 방식 모두 `{"status","facts"}` 계약 사용
- 채점: 결과 정확성 중심, 과정은 확보 가능한 항목만

## 남은 일

- [ ] Genspark에서 에이전트 3개 생성 후 `agents/genspark_it_ops/agent.yaml`에 `agent_config_id` 3개 기록
- [ ] 조사관에 연습 MCP 읽기 도구 연결 (불가 시 지식 파일 + "제한된 비교")
- [ ] 첫 실행에서 조사관 `evidence`·검증관 `verdict` JSON 형식 확인
- [ ] dev 대표 문항 확정, `questions/`에 투입
- [ ] 실행 로그를 기존 채점표 형식으로 매핑하는 절차 정리

## 관련 파일

- 지시문: [`agents/genspark_it_ops/`](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/agents/genspark_it_ops/README.md)
- 설정: [`agent.yaml`](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/agents/genspark_it_ops/agent.yaml)
- 평가팩 지침: [`packs/it_ops/v0.2/practice/instructions.txt`](../../packs/it_ops/v0.2/practice/instructions.txt)

[실험 문서 목차](README.md) · [전체 문서 목차](../README.md)
