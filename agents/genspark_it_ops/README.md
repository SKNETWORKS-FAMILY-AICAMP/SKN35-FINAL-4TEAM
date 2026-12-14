# Genspark 멀티에이전트 명세 (git이 원본)

SlotAgent 자체 ReAct 엔진과 구조가 다른 비교군이다. Genspark Custom Agent 2개(오케스트레이터 + 조사관)로 구성하고, 지시문은 git을 원본으로 관리한다. 에이전트 정의 자체는 Genspark 계정에만 있으므로 이 폴더의 지시문이 재현 가능한 원본이다.

## 구성

| 파일 | 내용 |
|---|---|
| `instructions.orchestrator.md` | 오케스트레이터 지시문. 입력 정리·검증·최종 JSON |
| `instructions.investigator.md` | 조사관 지시문. 읽기 도구 조회·증거 반환 |
| `agent.yaml` | 에이전트 2개의 `agent_config_id`, 모델, 도구, MCP 연결 여부 |
| `questions/` | 투입 문항(정답·골든 제외)과 형식 |
| `runs/` | 회차별 실행 기록(`run.json`)과 응답 |

## 동작 순서

1. 오케스트레이터가 질문에서 대상·기간·기준·출력 형식을 뽑는다.
2. 조사관에게 `{"task","target","period","criteria","output_format"}`을 넘긴다.
3. 조사관이 읽기 도구로 조회해 `{"evidence":[...],"gaps":[...]}`를 돌려준다.
4. 오케스트레이터가 대상·기간·필수값·근거 없는 완료 주장을 검증한다.
5. 부족하면 조사관에게 1회만 재조회를 요청한다.
6. 통과한 값만으로 `{"status","facts"}`를 출력한다.

## 운영 규칙

1. 지시문 수정은 PR로만 한다. merge 후 Genspark Configure에도 같은 내용을 붙여 넣고, 에이전트 설명에 `vYYYY.MM.DD (<commit>)`을 적는다.
2. 실행할 때마다 `runs/<시각>-<task_code>/run.json`에 commit hash·`project_id`·설정·조사관 증거를 남긴다.
3. 연습 MCP를 연결하지 못해 지식 파일로만 평가하면 리포트에 "제한된 비교"로 표기한다.
4. `gsk task create`는 실행마다 새 과제로 과금된다. 파일럿은 10~15문항으로 제한한다.

## 실행

Genspark 제품 안에서는 Super Agent가 조사관을 호출한다. CLI로 재현할 때는 두 번 호출한다.

```bash
# 1) 조사관
gsk task create custom_super_agent \
  --task_name "itops-inv-$(date +%Y%m%d-%H%M)-<task_code>" \
  --agent_config_id "<조사관 agent_config_id>" \
  --instructions "$(cat agents/genspark_it_ops/instructions.investigator.md)" \
  --query "$(cat agents/genspark_it_ops/questions/<task_code>.txt)"

# 2) 오케스트레이터 (질문 + 조사관 evidence를 query에 함께 넣는다)
gsk task create custom_super_agent \
  --task_name "itops-orc-$(date +%Y%m%d-%H%M)-<task_code>" \
  --agent_config_id "<오케스트레이터 agent_config_id>" \
  --instructions "$(cat agents/genspark_it_ops/instructions.orchestrator.md)" \
  --query "<원 질문> + <조사관 evidence JSON>"
```

결과는 `gsk task status <project_id>`로 회수하고 `runs/`에 기록한다.

## 확인 필요

- `--instructions`가 에이전트에 저장된 지시문을 덮어쓰는지 확인한다. 테스트 문항에 "답 첫 줄에 `PROMPT-CHECK` 출력"을 넣어 실행하면 어느 지시문이 쓰였는지 알 수 있다.
- 덮어쓰지 않으면 git은 문서 역할만 하므로, UI 붙여넣기 절차를 반드시 지킨다.
- 조사관이 evidence를 반환하지 않으면 오케스트레이터가 재조회를 요청할 수 없으므로, 첫 실행에서 출력 형식을 먼저 확인한다.

## 관련 문서

- [구조 비교](../../docs/experiments/agent_structure_comparison_20261214.md)
- [평가팩 지침](../../packs/it_ops/v0.2/practice/instructions.txt)
