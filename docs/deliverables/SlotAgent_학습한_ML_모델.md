# SlotAgent 학습한 ML/DL 모델

11월 26일 제출본을 옮긴 것이다. [구글 드라이브 원본](https://docs.google.com/document/d/1uXKSKjoGGSzJ3_7CqOnNtGpuI6fxvo-K/edit)

원본이 그림으로만 되어 있어 글과 표를 옮겨 적었다. 학습 코드는 [ml_failure_risk](../../backend/ml_failure_risk/README.md), 평가 결과는 [학습결과서](../../backend/ml_failure_risk/reports/학습결과서.md)에 있다.

| 항목 | 내용 |
|---|---|
| 산출물 단계 | 데이터 전처리 |
| 제출 일자 | 2026. 11. 26. |
| 깃허브 경로 | https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM |
| 작성 팀원 | 박민하 |

## 1. 모델 개요

- 모델 유형: LightGBM 이진 분류기 / 비교 모델은 Prior·로지스틱 회귀
- 담당 태스크: 실행 기록 기반 오답 위험 점수 산출 및 사람 검토 대상 선별
- 프레임워크 / 버전: lightgbm 4.7.0, scikit-learn 1.9.1, joblib 1.6.0

## 2. 모델 구조 정의

### 2.1 구성 요소 (전처리 · 학습 · 후처리)

| 구성 요소 | 유형 | 기능 | 의존성 | 비고 |
|---|---|---|---|---|
| 전처리 | preprocess.py | JSONL 정제·특징 추출 | pandas / numpy | 원본 보존 |
| 특징 | 수치 특징 10개 | 도구·답변·토큰 신호 | config.py | 관리 열 제외 |
| 학습기 1 | Logistic Regression | 비교용 이진 분류 | scikit-learn 1.9.1 | 폴드 내 대체·표준화 |
| 학습기 2 | LightGBM | 오답 위험 점수 산출 | lightgbm 4.7.0 | 최종 선정 / 200트리 |
| 임베딩 | 미사용 | 수치 특징 직접 입력 | 해당 없음 | DL 학습 미실시 |
| 후처리 | 고정 임계값 비교 | score ≥ 0.105033 | numpy | 검토 대상 표시 |

### 2.2 입·출력 스펙

| 입·출력 필드 | 타입 | shape / 길이 | 설명 |
|---|---|---|---|
| features | 수치 DataFrame | [N, 10] | 고정 순서 특징 10개 |
| grounded_ratio | float / NaN | [N] / 0~1 | 잘림·추출 불가 시 결측 |
| is_wrong | int (학습 라벨) | [N] / 0 또는 1 | 1=자동 라벨상 오답 |
| risk_score | float | [N] / 0~1 | 보정된 확률 아님 |
| review_flag | bool | [N] | 임계값 이상이면 검토 |

### 2.3 학습 데이터 · 의존 라이브러리 다이어그램

train.csv (1,080×10) → LightGBM → joblib 저장 → 고정 임계값 / 최종 평가

## 3. 모델 저장 및 추론

### 3.1 저장 · 로딩 파이프라인

- 모델 파일: `backend/ml_failure_risk/models/model.joblib`
- 모델 파일은 `.gitignore` 대상이라 저장소에는 없다.

| 항목 | 값 | 단위 | 측정 조건 | 서비스 타겟 | 비고 |
|---|---|---|---|---|---|
| 모델 크기 | 353,207 | bytes | model.joblib | 별도 목표 없음 | LightGBM |
| 딥러닝 모델 | 미생성 | 해당 없음 | DL 학습 미실시 | 해당 없음 | BERT 미사용 |
| 추론 속도 (CPU) | 미측정 | ms | 로딩·5행 추론만 확인 | 미설정 | 벤치마크 없음 |
| 추론 속도 (GPU) | 미측정 | ms | GPU 추론 미실시 | 미설정 | GPU 미사용 |
| F1 (오답 클래스) | 0.921739 | - | 최종 평가 468건 | 별도 목표 없음 | macro 아님 |

### 3.2 성능 · 한계와 후속 연계

| 구분 | 항목 | 값 / 방법 | 설명 및 관리 방안 |
|---|---|---|---|
| 저장 | 포맷 (ML) | joblib (.joblib) | LightGBM 모델 저장 |
| 저장 | 포맷 (DL) | 해당 없음 | 딥러닝 모델 미생성 |
| 저장 | 버저닝 | model_info.json / SHA-256 | MLflow 등록 미실시 |
| 저장 | 재현 | training_run.json | 환경·폴드·입력 해시 기록 |
| 로딩 | 코드 (ML) | `joblib.load('models/model.joblib')` | 저장 모델 로딩 확인 |
| 로딩 | 코드 (DL) | 해당 없음 | Transformers 모델 미사용 |
| 추론 | 배치 | 수치 DataFrame [N, 10] | 처리량 벤치마크 미실시 |
| 추론 | 서빙 | 미배포 | REST 연동·제품 적용 미실시 |
| 한계 | 도메인 이동 | 합성 환경 / GPT-4.1-mini | 실제 운영 일반화 미확인 |
| 한계 | 유형 편차 | T7 재현율 40% (2/5) | 자동 라벨·사람 검수 0건 |
| 연계 | 검토 보조 | 고위험 답변 우선 검토 | 채택·기각 판정에 미사용 |

## 4. 변경 이력 및 적용 전략

| 변경일 | 변경자 | 변경내용 | 영향 받는 항목 | 비고 |
|---|---|---|---|---|
| 2026.11.25 | 박민하 | LightGBM 선정·저장 및 로딩 확인 | 모델·메타데이터 | v1.0 |
| 2026.11.25 | 박민하 | 최종 평가 및 미수행 항목 반영 | 성능·한계·연계 | v1.0 |
