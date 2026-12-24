# A안: GitHub 공개 저장소 파일 명세 등록 검증 (2026-12-24 KST)

- 브랜치 `verify/role4-final-polish-1224`, 기준 galaxy `c6b565b939c2f9e78a9cff15691155a60e36e174`. 앞선 조회 기간 제한·report kind 작업과 함께 미커밋 상태.
- 사용자가 확정한 발표 범위: 공개 저장소 명세 파일 URL 우선, 비공개 저장소 OAuth 후속. B안 전체 소스 수집·실행은 제외.
- 화면: 설정 파일로 등록 → GitHub 파일 페이지 URL 붙여넣기(정보 채우기) 또는 owner/repository, ref, 파일 경로 직접 입력 → 가져오기 → 기존 readAgentSpec → 내용/도구 읽기·쓰기 확인 → 기존 POST /api/agents. 브랜치 이름에 슬래시가 있으면 URL 분해가 모호하므로 브랜치/경로 직접 확인 및 수정. ref 생략 시 기본 브랜치.
- API `POST /api/agent-spec/github`, 신규 요청/응답 계약. GitHub REST Contents API의 고정 호스트에 GET 요청만, 토큰 없이 공개 파일 한 개를 조회. 로그인 모드에서 기존 사용자 세션 인증. 파일 응답은 no-store. 기존 업로드 파서, 등록/요금제/소유권/평가 로직, DB 스키마 유지.
- 안전 검사: JSON/YAML/YML, 최대 1MiB UTF-8, base64·크기·파일 형식 확인, 경로 순회·외부 호스트·리다이렉트·비정상 응답·시간 초과 거절. 응답/로그에 upstream 오류 원문 반사 금지. 가져오기 자체로 등록하거나 DB에 저장하지 않음, 소스 실행·복제·GitHub 쓰기 없음. 무인증 GitHub 조회 한도는 GitHub 정책을 따름. 명세에 API 키/비밀번호 포함하지 말 것. 팀의 별도 secret 검사 변경과 독립적.

## 검증

- `test_github_spec.py`, `test_register_agent.py`, `test_intake_api_registration.py`, `test_contracts.py`, `test_intake_file_report.py`, `test_eng_auth.py`, `test_eng_limits.py`: **102 passed (83.42s)**, 신규 GitHub 34건 포함. 기존 migration을 적용한 별도 로컬 임시 PostgreSQL, mock GitHub HTTP 및 mock model 사용. 가져오기 시 DB 행 증가 없음, 기존 POST 등록 시만 생성 확인. 임시 클러스터 종료 및 제거 완료. 별도 계약 테스트 30건 통과(중복 집계하지 않음).
- Playwright Chrome + Next webpack, 모의 API/글꼴: 기존 로컬 JSON/YAML 2건, GitHub JSON/YAML/YML 3건 **개별 5건 모두 ok**. URL 입력 추가 후 재실행에서도 모두 ok. JSON은 비허용 URL 거절·URL 정보 채우기, YAML/YML은 slash ref 직접 지정 확인. 422 및 잘못된 파일 재시도, 등록 전 검토, 기존 POST body 동일 여부와 성공 화면 확인. Windows 개발 서버 종료 단계에서 응답 정체, Ctrl+C로 정리해 전체 Playwright 종료 코드 미확보. 임시 설정/결과는 상위 tmp/role4-github-browser-artifacts-1224로 이동.
- Node URL 파서 smoke test: 정상 URL 1건, 외부 호스트·HTTP·인증정보·쿼리·tree URL·확장자·인코딩 slash 거절 7건 통과. TypeScript typecheck, Ruff 및 git diff --check 통과.
- 실제 GitHub HTTPS 시도(JSON/YAML): api.github.com DNS getaddrinfo 11001로 미검증. 제품 코드가 실제 GitHub까지 연결되는지 AWS 배포 또는 네트워크 허용 환경에서 확인 필수. 공개 리포지터리의 명세 URL을 넣고 검토/등록/비교까지 확인. 운영 Neon·실제 유료 LLM·프론트 production build 미사용.
- 이번 작업으로 계약 및 프론트 타입 변경이 있으므로 팀 검토 후 백엔드/프론트 동시 배포 필요. Commit/push/merge 미실시.
