# 0.2.4 전달 이미지 독립 검수

2026-12-09, ② 평가팩 담당 작업 기록. 태민님이 전달한 tar·inspect·답변을 참고 자료로 읽고, 대화에서 요청한 이미지 검수와 서버 변경 기록을 수행했다. 답변에 포함된 held 40유형 팩 추가·원격 push 요청은 이번 작업으로 실행하지 않았다.

## 이미지 식별과 파일 대조

- tar: `it-ops-v02-0.2.4.tar`, 60,230,656 bytes.
- tar SHA-256: `566dd932495eb066b589297cc68ff5bac0a37ddb19033b9fb09f5fd57f4f7741`, 전달 기록과 일치.
- 로컬 Docker load 완료. 이미지 ID: `sha256:d5b02c2a1c14c676cf7dc44473662aaa6882108812a66d5d189207284018ca77`.
- tar의 OCI index descriptor와 실제 blob의 SHA-256이 동일하다. 전달 inspect, load 후 ID·RepoDigests도 같은 index를 가리킨다. **레지스트리 push·pull 가능성을 검증한 digest는 아니다.**
- 이미지의 hashing.py, runtime.py, server.py, servers.json, new_tasks.json, legacy_reads.json, tool_exercises.json, requirements.txt 총 8개를 로컬 소스와 SHA-256으로 대조해 모두 일치했다.
- 실제 MCP `tools/list`의 도구 50개 설명·인자 스키마와 manifest의 정의가 일치했다.
- 실제 MCP resource의 server_id·version·fixture_hash·legacy_fixture_hash·exercise_fixture_hash 5개가 일치했다.

검수 컨테이너는 네트워크 없음, 읽기 전용 rootfs, capability 전체 제거, no-new-privileges 설정으로 실행하고 종료 후 제거했다. 모델·판정 API는 호출하지 않았다.

## 실제 MCP 응답 검사

| 검사 | 결과 |
|---|---|
| CONFIG_OVERRIDE_PRECEDENCE-001에서 get_policy | unsupported_task_query, isError=true, 안내 메시지 유지 |
| TRAIN-SLACK-READ에서 없는 검색어 | items=[], isError=false |
| TRAIN-SLACK-READ에서 빈 query | invalid_tool_arguments, isError=true |
| 존재하지 않는 도구 | unknown_tool, isError=true |
| 조회 서버에 직접 post_message | writes_require_engine_proxy, isError=true |
| SCHEDULED_JOB_MISSING_RUN-006의 조회 권한 거부 | permission_denied, isError=false |
| legacy RETRY fixture의 첫 일시 장애 응답 | temporary_unavailable, isError=false |

위 7개 실제 MCP 호출 검사는 모두 통과했다. 마지막 검사는 일시 장애가 프로토콜 오류로 변하지 않는지 확인한 것으로, 엔진의 전체 RETRY 시나리오 통합 실행은 아니다.

전체 파일 해시·호출 인자·응답: [기계 판독 검수 근거](role2_server_024_image_checks_20261209.json). 실행 재현 스크립트는 로컬 `tmp/verify_received_024.py`에 있다.

## DB 기록

실험 1·2의 파일럿 DB에서 `pack_version_id=8`, it_ops v0.2, locked를 확인했다. 조회 당시 pack_readiness의 blockers는 없었다. 기존 필수 검사 승인을 이번 서버 검수로 새로 수행했다고 주장하지 않는다.

- 최신 pack fingerprint: `sha256:8c267c3646570302976ba4b83a4ff79cbd2c13670ed7962c00ee221c3224fc99`.
- `sa_env_checks.env_check_id=127`, kind=`version_change`, result=`pass`, checked_by=`1`.
- target=`practice_server/0.2.4/sha256:d5b02c2a1c14c676cf7dc44473662aaa6882108812a66d5d189207284018ca77`.
- 기존 파일럿 기록의 민하 계정(user_id=1)을 DB에서 확인했다. detail에 **② 사용자 대신 Codex가 수행한 자동 서버 변경 검수이며 전체 팩에 대한 새로운 독립 인간 검수가 아님**을 명시했다.
- 서버 소스 커밋, 이미지 ID, tar hash, 검수 근거 파일 hash, 검수 범위와 제외 범위를 저장했다. 기존 tool_shape/data_design/prompt_leak/golden_test 행·실험 결과·팩 snapshot은 수정하지 않았다.

[DB 기록 영수증](role2_server_024_db_check_20261209.json). 이 기록은 서버 변경에 한정한 추가 기록이다. 새 round의 설정·이미지 고정과 실행 전 검사를 대신하지 않는다.

## held 40유형 요청과 남은 일

현재 로컬 v0.2 pack.json은 held **30유형·90문항**이다. 전달 답변의 ‘③ 모의실험은 40유형·150문항 가정’은 요구 전달 내용이며, 이 작업에서 ③ 자료 자체를 대조해 승인한 설계가 아니다.

40유형 팩의 추가 문항 선정·분할·기대값·노출 여부·독립 검수를 새로 해야 한다. 기존 dev 문항을 held로 이름만 바꿔 미노출로 취급하면 안 된다. 실제 유형·문항 수 확정 후 ③ 가정과 맞추고, ①에게 새 pack_version_id·fingerprint·서버 호환성을 전달해야 한다. 현재 이미지가 미래의 새 문항을 지원한다고 보증하지 않는다.

따라서 추가 팩 제작 일정을 임의 약속하지 않았다. 8번 팩의 이번 기록을 미래 팩에 복사하지 않는다. 40유형 제작·서버 데이터 변경이 필요하면 별도 버전·이미지 고정과 재검수가 필요하다.

버전 되돌림 수정은 로컬 작업 트리에 있으며 커밋·push하지 않았다. 이번 수정은 pack_scope 적용 시 manifest 버전을 보존하는 변경으로, 이미 대조한 0.2.4 컨테이너 8개 파일을 바꾸지 않는다. 세 유형 개선안·팀 합의 목록은 [다음 버전 검토 문서](role2_next_version_review_20261209.md)에 유지한다.
