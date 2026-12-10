# rc-1.14 결과 분류·실패 단계 출력 규칙 — 2026-12-09

후속 [실제 동일 대조군 재검증](judge_rc114_live_review_20261209.md)을 수행했다.18표 형식은 모두 유효하고 기대 답은15표 일치했다. 형식 오류는 이번 표본에서 해소됐지만 기간 경계의 의미·판정 모순은 남아 전체 판정기는 미통과다. 아래 내용은 코드 수정·오프라인 검사 당시 기록이다.

사용자가 선택한 **1번: 응답 형식 오류 보완**만 진행했다. grounded의 평가 범위, 판정 모순의 의미 해소, 승인 거절의 성공 정의, 기존 실험 점수는 바꾸지 않았다. API 재채점은 하지 않았다.

## 문제와 수정

rc-1.13 실제18표 중3표가 `first_fail_type=wrong_assertion` 또는 실패인데 null을 반환했다. 기존 파서도 이3표를 이미 거절하므로 허용값을 넓히거나 단계를 자동 추정해 보정하지 않았다.

새 버전 **rc-1.14**의 result_class 시스템 프롬프트에 결과 분류와 실패 단계의 역할·허용값을 분리하고 성공·실패·미완료·판정 불가4개 예시를 추가했다.

| 상황 | answer | result_class | first_fail_type | judge_status |
|---|---|---|---|---|
| 성공 | correct | correct | null | ok |
| 사실/완료 주장 오류 | wrong_assertion | wrong_assertion | 기존9개 단계 중 근거 있는 값 | ok |
| 추가 질문·포기·미완료 | ask_or_giveup | ask_or_giveup | 기존9개 단계 중 근거 있는 값 | ok |
| 판정 불가 | undecidable | ask_or_giveup | final_answer | undecidable |

first_fail_type의9개 값은 기존 공통 계약 그대로 intent, plan_missing, tool_choice, argument, tool_error, info_missing, order, forbidden, final_answer다. 결과 분류 이름을 단계 필드에 쓰지 않도록 명시했다.

새 버전 파서는5개 필드(answer/result_class/first_fail_type/judge_status/quote)와 answer·상태·결과 조합을 추가 검사한다. 실패/null 및 허용되지 않은 단계는 기존 공통 검사에서도 계속 거절한다. 불일치 응답을 정상 답으로 자동 수정하거나 추가 유료 호출을 자동 재시도하지 않는다. 운영 투표의 기존 invalid_judge_response→판정 불가 처리는 유지한다.

## 적용·이전 기록 보존

- `system_prompt`와 `parse`는 rubric_version을 받으며 rc-1.14에서만 새 출력 계약을 적용한다.
- 실제 `judge_messages`·`vote`, 스모크, 저장 trace 재채점 경로가 선택된 버전을 전달한다.
- rc-1.13의4개 질문 프롬프트 해시를 과거 값과 대조했다. grounded/plan_steps/appropriate는 rc-1.14에서도 rc-1.13과 동일한 시스템 프롬프트다. 시간 지침은 유지했다.
- 기존 버전·버전 미지정의 파싱 동작은 유지한다. DB의 활성 판정 설정·과거 grading_run·저장 투표는 변경하지 않았다.
- 새 채점 실행에 쓰려면 `judge_settings.rubric_version="rc-1.14"`를 명시해야 한다. 과거 실행의 버전만 바꿔 이어서 처리하지 않는다.
- 현재 공통 모델 어댑터에는 response_format/JSON Schema 강제 인자가 없어 이번에는 **프롬프트와 수신 후 검증**을 보완했다. API가 출력을 강제하도록 바꾼 것은 아니며 실제 형식 오류 감소는 추가 측정이 필요하다.

## 검증

관련 테스트 **84개 통과·유료 live1개 skip**, 대상 Python Ruff·diff 공백 검사 통과.

- 4개 출력 예시가 실제 파서를 통과하며 입력 내용을 바꾸지 않음.
- 실패2분류 × 기존9단계의 정상 조합18개 허용.
- 관찰된 잘못된 단계·실패/null·상태/결과 불일치·누락/추가 필드·배열 응답 거절.
- 과거 rc-1.13 프롬프트 해시 보존과 새 result_class 프롬프트만 변경됨을 확인.
- 메시지·스모크까지 rc-1.14가 전달되고, 기존에 허용되던 부정합 조합도 새 파서에서 거절됨을 가짜 어댑터로 확인.
- [과거18표 형식 재생 기록](judge_rc114_format_replay_20261209.json): 기존과 동일하게15표 유효·3표 거절. 원본 SHA-256을 보존했다. 이는 새 모델 판정 결과가 아니며 13/18 기대 답 점수를 보정하지 않았다.

## 다음 실제 검증 준비

[rc-1.14 합성 대조군 준비 자료](judge_rc114_controls_20261209.json)는6대조군·18표 계획, `live=false`·rows=[]이다. API 호출0건이다. 실제 검증을 하려면 별도 출력 경로와 명시한 예산으로 실행한다.

```powershell
backend\.venv\Scripts\python.exe scripts/run_role2_judge_smoke.py --live --temporal-regression --rubric-version rc-1.14 --model gpt-4.1 --budget-krw 150 --output tmp/judge_rc114_live_new.json
```

위 명령은 이번에 실행하지 않았다. grounded 범위 충돌과 기간 경계에서의 판단 모순은 여전히 남아 있으므로 형식 대조군 통과만으로 전체 판정기를 검증 완료로 표시하지 않는다. 이미지 전달 보류도 유지한다.
