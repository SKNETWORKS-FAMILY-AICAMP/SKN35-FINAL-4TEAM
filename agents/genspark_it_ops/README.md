# Genspark Custom Agent 명세 (git이 원본)

SlotAgent 자체 ReAct 엔진과 구조가 다른 비교군이다. Genspark에서 만든 Custom Agent의 지시문·설정·실행 기록을 git에서 관리한다. 에이전트 정의 자체는 Genspark 계정에만 있으므로, 이 폴더의 `instructions.md`가 재현 가능한 원본이다.

## 구성

| 파일 | 내용 |
|---|---|
| `instructions.md` | Genspark에 넣는 지시문 원문. 수정은 이 파일에서만 한다 |
| `agent.yaml` | `agent_config_id`, 모델, 도구, MCP 연결 여부, 공유 범위 |
| `questions/` | 투입 문항(정답·골든 제외)과 형식 |
| `runs/` | 회차별 실행 기록(`run.json`)과 응답 |

## 운영 규칙

1. 지시문 수정은 PR로만 한다. merge 후 Genspark Configure에도 같은 내용을 붙여 넣고, 에이전트 설명에 `vYYYY.MM.DD (<commit>)`을 적는다.
2. 실행할 때마다 `runs/<시각>-<task_code>/run.json`에 commit hash·`project_id`·설정을 남긴다.
3. 연습 MCP를 연결하지 못해 지식 파일로만 평가하면 리포트에 "제한된 비교"로 표기한다.
4. `gsk task create`는 실행마다 새 과제로 과금된다. 파일럿은 10~15문항으로 제한한다.

## 실행

```bash
gsk task create custom_super_agent \
  --task_name "itops-$(date +%Y%m%d-%H%M)-<task_code>" \
  --agent_config_id "<agent.yaml의 agent_config_id>" \
  --instructions "$(cat agents/genspark_it_ops/instructions.md)" \
  --query "$(cat agents/genspark_it_ops/questions/<task_code>.txt)"
```

결과는 `gsk task status <project_id>`로 회수하고 `runs/`에 기록한다.

## 확인 필요

- `--instructions`가 에이전트에 저장된 지시문을 덮어쓰는지 확인한다. 테스트 문항에 "답 첫 줄에 `PROMPT-CHECK` 출력"을 넣어 실행하면 어느 지시문이 쓰였는지 알 수 있다.
- 덮어쓰지 않으면 git은 문서 역할만 하므로, UI 붙여넣기 절차를 반드시 지킨다.

## 관련 문서

- [구조 비교](../../docs/experiments/agent_structure_comparison_20261214.md)
- [평가팩 지침](../../packs/it_ops/v0.2/practice/instructions.txt)
