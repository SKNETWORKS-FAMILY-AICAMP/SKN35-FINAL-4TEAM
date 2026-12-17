# 외부 에이전트 도구 불일치 해결 제안: 프로필 게이트웨이 (12/17, ② 작성)

**상태:** 제안. 4명 확인 전이며 코드·계약·팩은 바꾸지 않았습니다.
**관련 문서:** [외부 에이전트 설계](eng_external_agent_design_1210.md) (`decisions_pending.md` P-15 "MCP 연결형"), [기능 이름표 사전](../capabilities.md)
**기준 팩:** `packs/it_ops/v0.4-rebuild-dev8-review3` (템플릿 15개, 문항 75개, 연습 도구 33개)

---

## 1. 문제

it_ops 평가팩은 우리 연습 서버의 도구(`create_issue`, `list_deployments`, `slack_replies` 등)를 기준으로 만들어졌습니다. 그런데 실제 사용자가 만든 IT 운영 에이전트는 자기만의 도구 이름과 인자를 씁니다.

- 사용자 도구 이름이 우리 도구 이름과 다르면, 그 에이전트는 우리 팩으로 풀 때 모두 틀린 것처럼 보일 수 있습니다.
- 더 근본적으로, 문항 정답은 **우리 연습 데이터**에 고정돼 있습니다(예: `acme/payment-service`의 production 성공 배포 → `v2.1.0`). 사용자 도구가 자기 회사 GitHub를 조회하면 이름이 맞아도 틀립니다.

그래서 진짜 질문은 **"사용자 에이전트가 어떻게 우리 연습 데이터를, 자기에게 익숙한 도구 형식으로 보게 하느냐"** 입니다.

## 2. 현재 상태에서 확인한 것

### 2.1 채점은 이미 도구 이름에 거의 의존하지 않음

| 조건 종류 | 개수 | 판정 기준 |
|---|---|---|
| `info` | 390 | 최종 답 값 |
| `link` | 238 | 읽기 결과에서 본 레코드 값 (`repo`, `sha`, `tag` 등) |
| `exact_writes` | 70 | 이름표(`github.issues.write`) + 인자 값 |
| `forbidden` / `end_state` / `calls` | 88 | 접근 종류(read/write), 이름표 |

조건 안에 도구 이름이 직접 나오는 곳은 내장 도구 `request_user_confirmation` 6건뿐입니다.
다만 **인자 이름과 결과 필드 이름**에는 묶여 있습니다 (`args_include: {"repo": …}`, `{"channel": …}`, `link`의 `seen.record: {"sha": …, "tag": …}`).

### 2.2 공식 MCP 서버와 비교

우리 연습 도구 33개를 공식·대표 MCP 서버와 비교했습니다.

| 분류 | 개수 | 도구 |
|---|---|---|
| 이름·인자 모두 일치 | 0 | (이름만 같은 것은 `list_releases` 하나) |
| 공식 MCP에 대응 도구 있음 (이름이나 인자가 다름) | 12 | 아래 표 |
| 실제 API는 있는데 공식 MCP에는 없음 | 5 | `list_deployments`, `update_message`, `slack_message`, `get_runtime_sbom`, `redrive_messages` |
| 평가 전용 (실제 서비스에 해당 없음) | 16 | `get_policy`, `get_write_case`, `get_operation_context`, `verify_operation`, `read_source_a`, `read_source_b`, `list_sources`, `get_assignment`, `get_business_context`, `list_backup_records`, `list_scheduled_jobs`, `list_job_runs`, `list_failed_messages`, `list_processing_receipts`, `list_change_events`, `list_runtime_assets` |

대응 도구가 있는 12개:

| 우리 도구 | 공식 쪽 | 차이 |
|---|---|---|
| `create_issue(repo, title, …)` | GitHub `issue_write(owner, repo, method, …)` | 이름이 다르고, 생성이 `method` 값으로 바뀜 |
| `list_releases(repo, sha, tag)` | GitHub `list_releases(owner, repo)`, `get_release_by_tag` | 이름은 같지만 `sha`·`tag` 필터가 없음 |
| `list_security_issues()` | GitHub `list_issues`, `search_issues` | 이름이 다름 |
| `list_security_advisories()` | GitHub `list_repository_security_advisories(owner, repo)` 등 | 이름과 인자가 다름 |
| `post_message(channel, text)` | Slack 참조 서버 `slack_post_message(channel_id, text)` | 이름이 다르고, 채널 이름 대신 채널 ID를 받음 |
| `reply_message(channel, thread_ts, text)` | `slack_reply_to_thread(channel_id, thread_ts, text)` | 이름과 채널 인자가 다름 |
| `slack_replies(channel, thread_ts)` | `slack_get_thread_replies(channel_id, thread_ts)` | 이름과 채널 인자가 다름 |
| `slack_search(query, …)` | 커뮤니티 서버 `conversations_search_messages(search_query, …)` | 참조 서버에는 검색 도구가 없음 |
| `list_monitor_alerts()` | Alertmanager `get_alerts`, Grafana `alerting_rules_read` | 이름이 다름 |
| `list_alert_silences()` | Alertmanager `get_silences`, Grafana `alerting_silences_read` | 이름이 다름 |
| `create_silence(service_id, alert_type, ends_at)` | Alertmanager `post_silence(silence_dict)` | 인자 구조가 완전히 다름 (matcher 기반) |
| `list_cost_records()` | AWS `get_cost_and_usage` | 데이터 모델 자체가 다름 |

반복해서 나오는 구조적 차이:

- **GitHub 저장소 인자:** 우리는 `repo: "acme/payment-service"` 한 칸, 공식 서버는 `owner` + `repo` 두 칸.
- **Slack 채널 인자:** 우리는 채널 이름(`dev-ops`), 공식 쪽은 채널 ID(`C0123…`). 연습 데이터에 채널 ID가 없음.

맞출 기준도 계속 움직입니다.

- **GitHub 공식 서버는 도구를 통합하는 중**입니다. `list_workflow_runs` 등은 `actions_list`·`actions_get`으로 합쳐졌고 옛 이름은 별칭으로만 남았습니다. 이슈 생성도 `issue_write`입니다.
- **Slack은 표준 이름이 없습니다.** 공식 Slack MCP 문서는 도구 이름을 공개하지 않고, 참조 서버(`slack_*`, 보관됨)와 커뮤니티 서버(`conversations_*`)의 이름 체계가 다릅니다. 메시지 수정 도구는 세 서버 모두 없습니다.
- **배포 조회는 GitHub 공식 MCP에 없습니다** (REST API에는 있음).

### 2.3 문항 쪽 의존: 템플릿 15개 중 14개가 평가 전용 이름표 필요

`DEPLOY_RELEASE_LINK`를 빼고 14개 템플릿이 `slotagent.*` 이름표(대부분 업무 자료를 주는 `slotagent.context.read`)를 요구합니다.
**도구 이름을 공식 MCP에 완벽히 맞춰도, 우리 게이트웨이 없이 풀 수 있는 문항은 현재 0개**입니다.

업무 자료를 도구 대신 문항 `prompt`에 넣는다면 (대략적인 추정):

| 템플릿 | 공식 MCP만으로 |
|---|---|
| `DEV_ISSUE_NOTIFY`, `APPROVAL_DATA_CHANGE` (10문항) | 풀 수 있음 |
| `SLACK_THREAD_RESOLUTION`, `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH`, `SLACK_CONTEXTUAL_THREAD_REPLY` (15문항) | 검색 도구가 있는 서버에서만 |
| 나머지 10개 템플릿 (50문항) | 풀 수 없음 (배포, 메시지 수정, 백업, 일정, 큐, 비용, 자산, SBOM) |

단, `get_assignment`처럼 작업 중 값이 바뀌는지를 시험하는 도구는 옮기면 안 됩니다. 문항별 확인이 필요합니다.

## 3. 검토한 방안

| 방안 | 내용 | 사용자별 작업 | 구현량 | 사용자 도구 자체도 평가 | 판단 |
|---|---|---|---|---|---|
| 1. 우리 도구 제공 (현재 설계, P-15) | 사용자 에이전트 자체 도구를 끄고 우리 게이트웨이를 MCP로 붙임 | 없음 | 이미 설계됨 | 안 됨 | 기본으로 유지 |
| 2. 사용자별 수동 매핑 | 사용자 도구 → 우리 도구 대응표를 사람이 작성 | 매번 큼 | 중간 | 일부 | 단독으로는 부담 큼 |
| A. 실제 API 흉내 서버 | 사용자 도구 코드는 그대로, 접속 주소만 우리 가짜 GitHub·Slack API로 | 주소 설정만 | 큼 | 됨 | 장기 확장안 |
| B. 공식 MCP 이름 맞추기 | 연습 서버 도구 이름·인자를 공식 MCP에 맞춤 | 없음 | 작음 | 안 됨 | 2.2 결과로 효과가 좁음 |
| C. LLM 자동 매핑 + 사람 확인 | LLM이 대응표 초안, 사람이 확인 | 확인 필요 | 중간 | 일부 | 잘못된 매핑 위험 남음 |

## 4. 제안: 프로필 게이트웨이 (B + C + 기계 검증)

- **B에서:** 자주 쓰이는 공식 MCP 서버용 대응표(프로필)를 우리가 미리 만든다 → 대부분 사용자는 작업 없음.
- **C에서:** 사용자가 직접 만든 도구는 LLM이 대응표 초안을 만든다.
- **새로 추가:** 매핑이 맞는지를 사람 눈이 아니라 **골든 풀이 재생으로 기계적으로 검증**한다 → C의 "매핑이 틀리면 채점도 틀린다" 위험을 막음.

### 4.1 구조

```
                    ┌──────────── 게이트웨이 ────────────┐
사용자 에이전트 ──▶ │ 프로필(겉모습)    ⇄    정본(속)    │ ──▶ 연습 데이터
  issue_write(      │ issue_write(owner,     create_issue( │
   owner, repo …)   │  repo, method=create)   repo="o/r") │
                    │        ▲ 변환 규칙(JSON)             │
                    └────────┼────────────────────────────┘
                             │ 기록·채점은 정본 기준 (조건은 그대로)
```

1. **정본:** 지금의 연습 도구·이름표·인자 이름을 그대로 둔다. 채점 조건(`exact_writes`, `link` 등)은 정본만 본다.
2. **프로필:** 에이전트에게 보여 주는 도구 이름·인자 형식. 예: `github-official`, `slack-reference`, `alertmanager`, 사용자 도구별 프로필.
3. **변환 규칙:** 프로필 ↔ 정본을 잇는 선언형 JSON. 코드가 아니라 검토가 쉽고, 파일 hash를 스냅숏에 남겨 재현 가능.
   - 이름 바꾸기: `slack_post_message` → `post_message`
   - 인자 이름 바꾸기: `channel_id` → `channel`
   - 쪼개기·합치기: `owner` + `repo` ↔ `repo: "owner/name"`
   - 값 고정: `issue_write`의 `method=create` → `create_issue`
   - 식별자 변환: 채널 ID ↔ 채널 이름 (연습 데이터에 대응표 추가 필요)
   - 결과 필드 바꾸기: 정본 `tag` → 사용자 쪽 `tag_name` (`link` 판정은 정본 필드로 되돌려서)

### 4.2 사용자 에이전트 등록 흐름

```
① 도구 정의 등록 (tools/list 결과 그대로)
② 기존 프로필과 대조 ── 일치 ──▶ 그 프로필 사용 (대부분 여기서 끝)
        │ 불일치
③ LLM 매핑 초안: 이름표 사전 + 기존 프로필을 참고해 변환 규칙 작성, 항목마다 확신도 표시
④ 자동 검증 (사람 판단 전에)
   a. 왕복 시험: 골든 풀이의 정본 호출 → 사용자 형식 → 정본으로 되돌렸을 때 인자가 똑같은가
   b. 채점 재생: 변환을 거친 골든 풀이의 채점 결과가 원래와 같은가 (조건별로)
   c. 범위 판정: 대응 도구가 없는 이름표는 문항을 범위 밖으로 표시 (틀림 아님, 기존 template_scope 재사용)
⑤ 사람 확인: 확신도가 낮은 항목과 ④에서 실패한 항목만
⑥ 점검 실행: 연습 문항 몇 개를 실제로 풀게 해 변환되지 않은 호출 비율·거절 비율 측정
⑦ 본 평가: trace에 원래 호출과 정본 호출을 함께 기록, 프로필 이름·hash는 스냅숏에
```

### 4.3 B나 C만 쓸 때보다 나은 점

| 문제 | B만 | C만 | 프로필 게이트웨이 |
|---|---|---|---|
| 사용자별 작업량 | 공식 MCP 사용자만 0 | 매번 확인 | 공식 MCP 사용자 0, 나머지는 예외 항목만 |
| 잘못된 매핑 | 해당 없음 | 사람 눈에 의존 | 골든 재생으로 기계 검증 |
| 공식 서버 이름 변경 | 연습 서버 수정 | 해당 없음 | 프로필 JSON만 추가 (정본·문항 그대로) |
| Slack처럼 표준이 여러 개 | 하나만 선택 | 해당 없음 | 프로필 여러 개 |
| `owner`/`repo` 분리, 채널 ID | 연습 서버 수정 | LLM이 놓칠 수 있음 | 변환 규칙 + 왕복 시험 |
| 대응 도구 없는 기능 | 틀림 처리 | 틀림 처리 | 범위 밖 표시 |

**정본과 문항을 건드리지 않는다**는 점이 가장 큽니다. 지금까지 만든 75문항과 골든 풀이가 그대로 검증 자료가 됩니다.

### 4.4 한계

- **평가 전용 도구는 해결되지 않음.** `get_business_context` 등은 어떤 프로필에도 대응이 없으므로 게이트웨이가 항상 추가로 제공해야 합니다. 즉 방법 1과 함께 쓰는 구조입니다. 업무 자료를 문항으로 옮기는 작업(2.3)은 별개로 의미가 있습니다.
- **변환이 판정에 끼어듦.** 외부 에이전트 설계의 "접두사를 벗겨 주는 것은 판정 규칙 변경" 입장과 부딪힐 수 있습니다. → **프로필 단위로 미리 등록·검증된 규칙만 허용하고, 실행 중 추측 보정은 하지 않는다**는 원칙이 필요합니다.
- **비교 조건 공개.** 프로필이 다르면 에이전트가 본 도구 설명도 다릅니다. 순위표에 프로필을 표시하고, 같은 프로필끼리만 직접 비교합니다.
- **게이트웨이 연결 전제.** 에이전트가 자기 실제 서버에 직접 붙어 있으면 안 되고, 그때는 방안 A가 필요합니다.

## 5. 역할 나누기 (제안)

| 담당 | 할 일 |
|---|---|
| ② 평가팩 | 이름표별 정본 인자·결과 필드 정의, 골든 왕복 시험 자료, 채널 ID 등 식별자 대응 데이터, 문항별 "평가 전용 도구 필요" 표시, 업무 자료를 문항으로 옮길 수 있는지 검토 |
| ① 실행 엔진 | 게이트웨이 변환 계층, trace에 원래 호출·정본 호출 함께 기록 |
| ④ 등록 | 등록 흐름 ②~⑤, 매핑 확인 화면 |

## 6. 다음 단계 (제안)

1. 4명이 이 방향(방법 1 기본 + 프로필 게이트웨이 확장)에 동의하는지 확인.
2. 시범: `github-official` 프로필 하나 + `DEV_ISSUE_NOTIFY`·`DEPLOY_RELEASE_LINK` 10문항으로 왕복 시험·채점 재생 통과 확인. `DEPLOY_RELEASE_LINK`는 공식 MCP에 배포 도구가 없어 **범위 밖으로 표시되는지** 확인하는 사례.
3. 결과를 보고 Slack 프로필(참조 서버 / 커뮤니티 서버) 추가 여부 결정.
4. 방안 A(실제 API 흉내 서버)는 장기 확장안으로 기록만.

## 7. 출처와 확인 수준

- GitHub: `github/github-mcp-server` README, `docs/tool-renaming.md`. Tools 절 일부는 요약본 기준이며 원문·소스 코드로 대조하지 않았습니다.
- Slack: docs.slack.dev Slack MCP server 개요(도구 이름 미공개), `modelcontextprotocol/servers-archived` `src/slack`(2025-05-29 보관), `korotovsky/slack-mcp-server` README.
- 모니터링·비용: `grafana/mcp-grafana`, `ntk148v/alertmanager-mcp-server`, `awslabs/mcp`(billing-cost-management, sns-sqs) README. 필수 인자 표시가 없었습니다.
- 내부 수치(조건 개수, 템플릿별 이름표)는 `packs/it_ops/v0.4-rebuild-dev8-review3/pack.json`, `practice/servers.json`에서 직접 집계했습니다.

실제로 프로필을 만들기 전에는 각 서버의 `tools/list` 결과로 이름과 인자를 다시 확인해야 합니다.
