# 파일 명세 예시 사용성 개선 (2026-12-24)

## 기준 및 원인
- GitHub dev/galaxy 원격 기준: `465e175dd280cbf5213aef8f7ea4742c45ed6ebf` (동일 커밋).
- 기존 배포 예시: 도구 1개(list_releases), capabilities 없음. 등록과 계획 제안은 가능했으나 범위 판정 needs_review 때문에 초안 저장이 거절됨.
- 실제 평가팩: `packs/it_ops/v0.5-350-1223-held20-draft`, `practice/servers.json`의 59개 도구(읽기 53, 모의 쓰기 6), 37개 capabilities, 70개 유형. AWS 확인 당시 pack_version_id=9, 연습(dev) 문항 선택. DB 환경에 따라 번호가 달라질 수 있음.
- JSON/YAML 예시는 동일 내용이며 실제 도구 정의와 일치한다. 기존 예시의 gpt-4.1-mini/temperature 0 유지. 실행용 런타임과 MCP 메타데이터는 실제 practice 구성에 맞춤. GitHub 조회 자리의 S(도구 검색) 후보 자동 생성; 제거할 도구가 없어 B(축소)는 생성되지 않는 것이 정상.
- 기존 DB 스키마, 평가팩, 평가/채점 로직, Runner/API 구현은 변경하지 않았다. 작은 합성 팩용 기존 명세 fixture는 별도로 보존했다.

## 검증
- 로컬 임시 PostgreSQL에 기존 마이그레이션/seed/실제 팩 로드. 원격 DB와 유료 LLM 미사용.
- 신규 테스트 2개 통과: JSON/YAML 동일성·계약·실제 도구 catalog·70개 범위 확인 및 직접 JSON/YAML / GitHub JSON/YAML(HTTP mock) 각각 등록 -> 자동 S 후보 -> dev 계획 -> draft 저장 성공. 양 후보의 70개 유형 모두 in_scope, 실행 미시작.
- 백엔드 회귀 131개 전체 재실행: **131 passed (122.55s), 0 failed**. 최초 실패한 `test_eng_api_intake.py::test_register_to_draft_over_http`는 PC에 보존된 공식 o200k_base tokenizer 캐시의 SHA-256을 패키지 기대값과 대조한 뒤, `TIKTOKEN_CACHE_DIR`로 명시하여 실제 토큰 계산으로 통과했다. 제품 코드/테스트 판정 변경 또는 tokenizer mock 없이 재실행했다.
- Playwright 데스크톱/모바일 전체 재실행: **14 passed (1.4m), 종료 코드 0**. 직접 JSON/YAML 등록, Runner JSON/YAML 등록, GitHub JSON/YAML/YML 가져오기 및 등록(mock API). 외부 Google Fonts 다운로드 제한으로 대체 폰트 사용.
- TypeScript noEmit 통과. 실제 AWS 재배포/실험 실행은 아직 수행하지 않음.

## 발표 시연 순서
예시 파일 다운로드 또는 공개 GitHub 파일 가져오기 -> 검토 및 등록 -> GitHub 조회 자리 -> 평가팩 번호 9(AWS 기준) 입력 -> 후보 자동 생성 -> 연습 문항 -> 계획 받기 -> 초안 저장. 실제 실행은 비용/승인 확인 후 별도 진행.
