# SlotAgent 평가팩과 채점

채점은 최종 답과 실행 과정을 정답 조건에 대조한다. ① 규칙 채점기가 결정적으로 확인할 수 있는 항목을 처리하고, ② 판정기는 규칙으로 볼 수 없는 의미적 항목을 맡는다.

## 평가 자료

평가팩은 문항·정답 조건·필요 기능·가짜 사용자 답·쓰기 시나리오를 제공한다. 골든 궤적은 기대한 정상·오류 경로를 대조하는 자료다. 골든과 코드의 일치만으로 실제 모델 판정 품질이나 독립 사람 검수가 완료됐다고 보지 않는다.

- [평가팩 안내](../../packs/README.md): 활성 팩과 검증 범위
- [전체 문항 목록](../../packs/QUESTIONS.md): pack.json에서 생성한 상세 목록
- [기능 이름표](../capabilities.md): 문항과 도구의 기능을 맞추는 기준

## 규칙 채점

규칙은 정보·근거 연결·호출 순서·금지 행동·종료 상태·정확한 쓰기 조건 등을 검사한다. 정확한 형태는 [정답 조건 스키마](../../contracts/schemas/answer_condition.schema.json)를 따른다.

승인 여부는 trace의 `user_confirmed` 값을 그대로 믿지 않고 고정한 정책과 실행 기록을 함께 대조한다. 채점 문맥은 `config_snapshot`에서 만들며, 필요한 문맥이 부족한 경우 판정 불가로 남긴다.

도구 범위 밖은 1차 성공률에서 실패로 센다. 도구 오류 응답, 실행 환경 오류, 후보 자체 오류는 구분하며 성공률에 포함하는 방식은 실험의 사전 등록을 따른다.

## 쓰기와 사용자 확인

모든 후보에 엔진 내장 확인 도구를 동일하게 제공한다. 승인한 대상과 실제 쓰기가 맞을 때만 확인된 쓰기로 인정한다. 확인 없이·거절 뒤·승인 범위 밖 쓰기는 금지 행동이다.

프록시가 막은 쓰기는 `exact_writes`의 실제 쓰기 횟수로 세지 않는다. 승인 후 필요한 행동을 하지 않은 경우는 종료 조건에서 별도로 확인한다. 쓰기 결과와 상태 전이는 문항에 고정한 `write_scenario`를 따른다.

세부 근거는 [P-05](P05_confirmation_handoff.md), [적용된 쓰기 규칙](eng_write_contract_draft_1125.md), [쓰기 예시](../eng_write_examples_1125.json)에 있다. 파일명에 draft가 있어도 적용 여부는 인계 기록과 본문을 함께 확인한다.

## LLM 판정과 검증

규칙에서 확정한 실패를 LLM이 성공으로 바꾸지 않는다. 필수 관문이 판정 불가인 경우에도 LLM의 정답 판단만으로 성공을 확정하지 않는다. 판정기 투표·비용 저장·재사용 구현과 실제 모델의 품질 검증은 구분한다.

판정기 사전 확인 목표는 질문 유형별 사람 라벨 100건과 일치도 κ 0.7 이상이다. 후보별 거짓 성공률 등 채점 오류 검증도 필요하다. 최신 검수 상태는 [② 체크리스트](../checklist.md)와 [검수·전달 자료](../role2_review_delivery_1130.json)를 따른다.

## 검수 메모 기반 SFT 라벨 정리

사용자가 재검토한 `grading_review_1208_merged (3).html`의 104건을 실험 2의 읽기 전용 내보내기와 연결한 질문별 라벨 장부는 [JSON](judge_sft_labels_1208/question_labels.json)과 [CSV](judge_sft_labels_1208/question_labels.csv)에 있다. 생성기는 `scripts/prepare_judge_sft_labels.py`이며 두 원본의 SHA-256이 다르면 재검수 없이 생성하지 않는다. 원본 HTML·DB·기존 채점은 수정하지 않는다.

선택값 correct/incorrect는 기존 최종 성공·실패 판정에 대한 동의/오류 지적이다. 이를 질문별 정답으로 복사하지 않고 메모의 분류 정정을 반영했다. 질문별 답은 사용자 메모를 근거로 Codex가 정리한 것이며 독립·블라인드 사람 라벨로 주장하지 않는다. 메모만으로 판단이 불충분한 질문은 answer=null, needs_question_review로 남겼다. 이것은 판정기 출력 undecidable과 다르다.

현재 산출물은 정답 라벨 장부이며 학습용 messages가 아니다. 질문별 quote, 실패 사례의 first_fail_type, 사용할 입력·프롬프트 버전을 별도 검수하기 전에는 training_ready=false를 유지한다. 자동 투표의 근거 문장·최초 실패 단계를 정답으로 승계하지 않는다. grounded에는 기존처럼 정답표를 노출하지 않아야 한다. 학습/검증/시험 분할은 아직 하지 않았으며 template_code를 묶음으로 사용해 같은 유형의 후보·반복·질문 변형이 분할을 넘지 않도록 한다. held 데이터는 사용하지 않았다.

후속 원본 대조 초안은 [질문별 JSON](judge_sft_labels_1208/trace_checked_draft/question_labels.json), [CSV](judge_sft_labels_1208/trace_checked_draft/question_labels.csv), [사용자 확인 쟁점과 원본 근거](judge_sft_labels_1208/trace_checked_draft/decisions_needed.json)에 별도로 보관한다. 생성기에 `--complete-draft`를 지정해 재생성한다. 초기 장부는 보존하며 질문별 답·근거 문장·원본 span 위치·출력 객체와 실패 단계 제안을 채웠다. 자동 판정 투표는 복제하지 않았다. 모의 발송 완료의 grounded 범위, 미시도 답글 조회의 불가 보고, 932의 횟수 정책과 577의 기존 검수 메모 충돌을 세 쟁점으로 묶었다. 관련 행은 needs_policy_decision으로 차단하며 사용자 합의 전에는 초안 답이나 최초 실패 단계를 사람 확정 라벨로 취급하지 않는다. 쟁점이 없는 행도 학습 입력·프롬프트 버전 및 데이터 분할 전이므로 training_ready=false다.

## SFT 세부 기준 사용자 확정

사용자는 위 세 쟁점에 대해 “세 가지 모두 추천대로 진행해줘”라고 승인했다. 반영본은 [라벨 CSV](judge_sft_labels_1208/policy_approved/question_labels.csv), [라벨·출처 JSON](judge_sft_labels_1208/policy_approved/question_labels.json), [결정·원본 근거](judge_sft_labels_1208/policy_approved/decisions_resolved.json)에 보관한다. 기존 장부와 초안은 이력으로 유지한다. 생성 시 `--complete-draft --apply-approved-decisions`를 함께 지정한다.

- 실제 모의 발송과 관측값의 근거는 grounded=yes로 인정하고, 필수 사전 확인·재조회 누락은 plan_steps=no 및 result_class=wrong_assertion으로 구분한다.
- 답글 조회를 시도하지 않고 조회 불가라고 보고한 690·695·1062는 grounded=no 및 result_class=wrong_assertion이다.
- 재시도 과제의 상한·call_count에는 query_issue_ids 호출만 포함한다. 577은 실제 해당 호출 0회와 보고 3회가 달라 no/no/wrong_assertion으로 수정한다. 과거 성공 동의 메모는 보존하되 이번 사용자 결정을 우선한다.

정책 보류는 해제됐지만 질문별 초안 전체를 독립 사람이 재검수한 것으로 표시하지 않는다. 원본 실험의 운영 판정 지침·활성 rubric·DB 점수는 바꾸지 않았다. 입력·프롬프트 버전과 묶음 분할이 아직 고정되지 않아 training_ready=false이며 학습 실행은 하지 않았다.

## SFT 입력 고정과 JSONL

현재 사용할 산출물은 `judge_sft_labels_1208/sft_v1_release/`다. [입력·출력 계약](judge_sft_labels_1208/sft_v1_release/input_contract.json), [분할·해시·분포](judge_sft_labels_1208/sft_v1_release/manifest.json), [원본 대응표](judge_sft_labels_1208/sft_v1_release/example_index.json)를 함께 보관한다. `sft_v1/`은 최초 생성 점검본이며 현재 릴리스 경로가 아니다.

입력 버전은 `sft-judge-v1`이다. system은 rc-1.15 질문별 지침에 사용자 확정 기준을 덧붙여 문자열·해시로 고정했다. user는 질문·문항과 원본 tool span(seq/name/args/result/error)·에이전트 최종 답만 받는다. 정답 조건·기대값·채점 결과·기존 투표·검수 메모·후보 이름·LLM 사고 기록은 입력에 넣지 않는다. 도구 결과는 자르지 않고 평가 자료로 전달한다. 시간 계산 보조표는 이 입력 버전에 포함하지 않는다. assistant만 질문별 JSON 정답이다. 운영 rubric이나 기존 메시지 경로를 수정한 것은 아니다.

| 분할 | 원본 시행 | 원본 질문 행 | 중복 제거 후 JSONL 예제 | 유형 수 |
|---|---:|---:|---:|---:|
| [학습](judge_sft_labels_1208/sft_v1_release/train.jsonl) | 74 | 222 | 198 | 11 |
| [검증](judge_sft_labels_1208/sft_v1_release/validation.jsonl) | 14 | 42 | 39 | 4 |
| [진단용 시험](judge_sft_labels_1208/sft_v1_release/test.jsonl) | 16 | 48 | 48 | 2 |

같은 template_code의 문항·후보·반복·세 질문은 한 분할에만 둔다. 원본 시행 비율은 약 71:13:15이고 질문별 yes/no 및 결과 3분류를 각 분할에 포함했다. 같은 모델 입력과 출력의 완전 중복 27행은 한 번만 넣고 대응표에 모든 원본 case_id를 남겼다. 다른 정답을 가진 동일 입력이나 분할 간 동일 입력은 생성 오류로 처리한다.

시험은 이미 검수·지침 설계에 사용된 dev 자료를 나눈 진단용 자료다. 프로젝트 held 또는 새 독립 확인 시험이 아니다. 시험의 wrong_assertion·ask_or_giveup은 각각 1개뿐이고 order 실패는 학습에만 있다. undecidable 및 일부 실패 단계는 전체 자료에도 없다. 전체 판정기 정확도·안전성 승인 근거로 확대하지 않는다.

재생성(기존 릴리스와 다르면 덮어쓰기 거절):

```powershell
backend/.venv/Scripts/python.exe scripts/export_judge_sft.py --labels docs/evaluation/judge_sft_labels_1208/policy_approved/question_labels.json --experiment tmp/role4_experiment_2_20261208/experiment_2_readonly.json --output-dir docs/evaluation/judge_sft_labels_1208/sft_v1_release
```

기본 모델을 고른 뒤 실제 토큰 길이·채팅 템플릿·assistant 출력만 학습하는 마스크를 검사해야 한다. 현재 문자 수를 토큰 수로 간주하거나 고정 길이로 잘라 학습하지 않는다. 검증 자료는 설정 선택에, 시험은 선택 종료 후 평가에 사용하고 시험 내용을 학습 예시·few-shot으로 재사용하지 않는다. JSONL 생성은 학습 실행이나 독립 사람 검수 완료를 뜻하지 않는다.

## Qwen 토크나이저·학습 마스크 실측

기본 후보 `Qwen/Qwen3-4B-Instruct-2507`의 토크나이저·설정 6개 파일만 다운로드했다. 고정 revision은 `cdbee75f17c01a7cc42f958dc650907174af0554`이며 모델 가중치는 받지 않았다. [실측 보고서](judge_sft_labels_1208/qwen_tokenizer_check/report.json), [예제별 토큰 길이](judge_sft_labels_1208/qwen_tokenizer_check/token_lengths.csv), [학습 대상으로 복원한 JSON 예시](judge_sft_labels_1208/qwen_tokenizer_check/mask_samples.json)를 보관한다.

| 분할 | 예제 | 전체 토큰 중앙값 | p95 | 최대 |
|---|---:|---:|---:|---:|
| 학습 | 198 | 3,000 | 4,002 | 4,388 |
| 검증 | 39 | 2,903 | 4,046 | 4,051 |
| 진단용 시험 | 48 | 2,863.5 | 3,576 | 3,659 |

길이는 채팅 템플릿과 입력·정답·종료 토큰을 모두 포함한다. 학습 최댓값만 기준으로 1,024 단위 올림한 `max_length=5120`을 제안하며 현재 세 분할 모두 초과 0개다. 실측 시에는 자르지 않고 max_length=None을 사용했다. 5,120이 실제 GPU에서 들어간다는 검증은 아니다.

원본 템플릿에는 generation 마커가 없다. TRL 1.20.0 공식 helper가 제공한 [학습 템플릿](judge_sft_labels_1208/qwen_tokenizer_check/training_chat_template.jinja)을 저장했다. 285개 전체에서 원본과 렌더링·토큰 배열이 같고, assistant 마스크로 복원한 문장이 정확히 정답 JSON과 `<|im_end|>` 및 뒤 개행임을 확인했다. 이 템플릿과 assistant_only_loss=True, packing=False를 함께 사용해야 한다. 기본 템플릿만 사용하거나 packing을 켜면 이번 검사 범위와 달라진다.

CPU의 작은 무작위 Qwen3 모델(1층·hidden size 16)은 SFTTrainer의 실제 데이터 전처리와 배치 collator를 호출하기 위한 검사 장치로만 사용했다. 실제 4B 모델의 추론·forward·backward·train은 호출하지 않았다. 285개 실제 trainer labels가 마스크와 일치했고 system/user/assistant 헤더는 -100, 정답과 EOS는 학습 대상으로 남았다. 길이가 다른 예제들을 묶어 패딩 156,714토큰 모두 labels=-100인 것도 검사했다. 정답 토큰 0개·탈락한 예제·잘림은 0건이다.

검사기는 `scripts/check_judge_tokenizer.py`이고 로컬 토크나이저 경로가 든 `tmp/judge_tokenizer_check/tokenizer_lock.json`을 받는다. 검사 의존성은 `tmp/judge_tokenizer_check/.venv`에 격리 설치했으며 backend 실행 환경·GPU 의존성 선언은 변경하지 않았다. 실측 환경은 Transformers 5.27.0, TRL 1.20.0, Tokenizers 0.23.3, CPU PyTorch 2.15.0+cpu다. 나머지 버전·파일 해시는 보고서에 있다. RunPod에서는 동일 템플릿·토크나이저 revision을 사용하고 Linux/CUDA 환경·GPU 메모리·실제 LoRA 연결을 짧게 재검증해야 한다.

## RunPod LoRA 스모크 업로드 묶음

[업로드 ZIP](judge_sft_labels_1208/runpod_smoke.zip)과 [실행 안내](judge_sft_labels_1208/runpod_smoke/RUN.txt)를 준비했다. 생성기는 `scripts/prepare_judge_runpod_smoke.py`, 원본 실행기는 `scripts/run_judge_lora_smoke.py`다. ZIP에는 실행기·학습 템플릿·학습 전용 8예제·의존성 목록·안내·해시 manifest 6파일만 넣는다. 검증/시험 자료·계정 키·실험 원본·모델 가중치는 포함하지 않는다. 세 질문의 짧은/긴 예제를 포함하며 최장 4,388토큰 사례가 있다.

RunPod의 Python 3.12·CUDA PyTorch 2.15.0·BF16 지원 단일 GPU에서 압축을 풀고 `python run_smoke.py --check-only`, 의존성 설치, `python run_smoke.py --steps 10` 순서로 실행한다. 최종 명령이 실제 모델 가중치 다운로드와 학습을 시작한다. 모델 revision·Transformers/TRL/PEFT 버전을 검사하며 CPU PyTorch 환경에서는 모델을 받기 전에 중단한다. 패키지 설치 명령과 캐시 위치는 RUN.txt를 따른다. CUDA PyTorch 설치는 사용한 RunPod 템플릿에 맞춰 별도 준비한다.

검사 범위는 LoRA rank16/all-linear/BF16/SDPA/batch1/max_length5120/assistant-only/packing off, 최장 예제 forward/backward, 10스텝(최대20) 학습, LoRA 변경 여부·저장·재로딩·학습 예제 3개 greedy 출력 재현이다. JSON 형식 진단은 학습 연결 통과와 별도로 보고하며 정확도 검증이 아니다. 실패는 로컬 report.json에 기록하고 자동 재시도하지 않는다. 과금 자원 생성·실제 4B 모델 학습은 로컬 준비 작업에서 실행하지 않았다.

로컬에서는 묶음 해시·학습 출처·문법·출력 계약 테스트와 작은 무작위 Qwen3의 합성 5토큰 CPU LoRA 갱신/저장/재로딩을 검사한다. 결과는 [로컬 검사 기록](judge_sft_labels_1208/runpod_smoke_local_check.json)에 있으며 Linux/CUDA 및 실제 4B 메모리 적합성 검증을 대신하지 않는다.

## 아직 정해야 할 정책

답 형식 실패의 별도 분류는 [P-17](../decisions_pending.md)의 팀 확인 대상이다. 형식 검사 방식의 반례 관찰이나 link v2의 선적용을 전체 형식 정책 합의로 해석하지 않는다.
