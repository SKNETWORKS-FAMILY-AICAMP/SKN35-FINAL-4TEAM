# v5 RunPod 실행 인계 — 2026-12-17

사용자가 Codex의 작업을 멈추고 Claude에서 이어서 진행하도록 요청했다. 아래는 마지막 관측 상태이며, 실행 전에 원격 상태를 다시 읽어야 한다. GPU 작업은 nohup으로 독립 실행 중이다. 이번 인계 시 GPU 학습이나 Pod 정지 명령을 실행하지 않았다.

- Pod: `lsiq4arca8s94k`, 이름 `slotagent-judge-v5-retrain-1217`, NVIDIA A40 1대
- 실행 요금 약 $0.604/시간, 정지 후 볼륨 $0.014/시간. Pod 삭제 금지: 삭제하면 볼륨도 사라진다.
- SSH: `root@194.68.245.57`, 포트 `22180`, 기존 PC 키 `C:/Users/playdata/.ssh/id_ed25519`. 개인키 내용을 읽거나 공유하지 않는다.
- Gateway: `lsiq4arca8s94k-64412520@ssh.runpod.io`
- 인증된 호스트 지문: `SHA256:k6cGwNSPaxLNJE1ewjypA5ePY8Z2S8PKUVD+0DMbjcU`
- known_hosts: `C:/study/SKN35-FINAL-4TEAM/tmp/runpod_v3_known_hosts`
- 실행기: `/workspace/run_v5_job.sh`, 최초 실행 PID `7335`
- 상태: `/workspace/v5_stage.txt`, 종료 코드: `/workspace/v5_exit_code.txt`
- 로그: `/workspace/v5_job.log`, `v5_train.log`, `v5_eval39.log`
- 본학습 폴더: `/workspace/judge_runs/v5_first`

마지막 관측은 2026-12-17 03:03:53 UTC(한국 12:03:53). 3에포크 282스텝의 가중치 업데이트를 완료하고 세 번째 에포크 생성 검증 37/214문항 진행 중이었다. 아직 최종 report.json 완료를 확인하지 않았다. 첫 에포크 개발 검증은 결과54/75·계획71/75·근거50/64, 두 번째는 결과59/75·계획71/75·근거43/64였다. 첫 검증 형식214/214, 두 번째210/214. 이 수치는 최종39건 비교 결과가 아니다.

## 이어서 할 일

1. 원격 stage/exit code와 로그부터 읽는다. 실행 중인 작업을 중복 시작하지 않는다. 단계는 environment → smoke → train → eval39 → backup → completed다.
2. 기존 스크립트가 정상 종료하면 39건 평가와 ZIP 생성까지 자동 진행한다. Pod 정지는 자동으로 하지 않는다.
3. 학습 `report.json`에서 282스텝, 완료 여부, 선택 체크포인트, 저장 후 재로딩 출력 일치 여부를 확인한다. 선택은 개발 검증 결과 분류 정답률로만 하며 39건으로 재선택하지 않는다.
4. `eval39/report.json`에서 v4·v5 결과/계획/근거/첫 실패 단계/형식 및 새 오답을 비교한다. v4는 동일 정답·모델·생성 조건을 확인한 기존 원시 응답을 재채점해서 재사용한다.
5. `/workspace/v5_backup.json`과 `/workspace/judge_runs/v5_first_backup.zip`을 로컬 `artifacts/judge_lora_v5/`로 내려받는다. 시작/완료 시각 파일도 보존한다.
6. 로컬 `python tmp/verify_v5_backup_1217.py`로 SHA256·크기·ZIP CRC·선택 LoRA 일치·94/188/282 재개 파일 및 네 모델의101문항 재채점을 검증한다. 실패하면 원인을 확인하며 성공으로 표시하지 않는다.
7. 검증 완료 후 RunPod UI에서 Stop을 실행하고 정지 상태를 확인한다. Terminate/Delete는 하지 않는다. 기존 `docs/evaluation/eng_evaluation.md`와 실행 기록에 결과를 남긴다.

원격 작업이 실패했다면 실패 JSON과 종료 코드를 보존하고 마지막 **완전히 저장된** 체크포인트를 확인한다. 가중치 업데이트282 완료 관측만으로 checkpoint-282 저장까지 완료됐다고 가정하지 않는다. 전체 스크립트 재실행은 기존 폴더와 충돌하므로 필요한 단계만 복구한다.

## 로컬 보존 자료

- `runpod_train_v5_attempt_20261217.json`: 새 Pod·해시·진행 상태
- `runpod_train_v5.zip`: 내부 파일을 원본 해시로 복원한 학습 묶음
- `tmp/v5_eval_support.zip`, `tmp/evaluation_release_v1.zip`, `tmp/run_v5_job.sh`
- `artifacts/judge_lora_v5/recovery_checkpoint94/`: 첫 체크포인트와 재개 정보, 핵심8개 파일 원격/로컬 SHA256 일치 검증 완료. 최종 선택 모델 아님.
- `tmp/verify_v5_backup_1217.py`: 최종 백업 검증기

학습 묶음 manifest SHA256은 `d8515f4f7babb9e350254d16537fb8ecb0c1a235ca8cb6e444b0a4dd456688e0`. Git 체크아웃의 줄바꿈 변경을 ZIP 내부에서 원본으로 복원했으며, 작업 폴더의 LF 파일을 그대로 원격에 덮어쓰면 manifest 검사에 실패할 수 있다. ZIP 자체는 타임스탬프 때문에 이전 ZIP과 해시가 다르지만 각 내부 파일은 원본 해시와 일치한다. 업로드 ZIP 해시는 실행 기록에 있다.

39건은 개발 오류 분석에 이미 사용된 AI 보조 정답으로, 이번 비교는 회귀 평가다. 독립 사람 정답 시험으로 발표하지 않는다. 사용자 요청 없이 운영 모델을 교체하거나 Git 커밋하지 않는다.
