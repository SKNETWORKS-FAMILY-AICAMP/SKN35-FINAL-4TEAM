"""Package the frozen 198/39/48 judge datasets and the full LoRA training recipe."""

import csv
import json
import shutil
import zipfile
from pathlib import Path

from run_judge_lora_train import LORA, SETTINGS, digest, validate_bundle

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'


def build():
    release = DATA / 'sft_v1_release'
    audit = DATA / 'qwen_tokenizer_check'
    report = json.loads((audit / 'report.json').read_text(encoding='utf-8'))
    source = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    if digest(release / 'manifest.json') != report['dataset_manifest_sha256']:
        raise ValueError('Dataset manifest differs from tokenizer audit')
    for name, expected in source['file_sha256'].items():
        if Path(name).name != name or digest(release / name) != expected:
            raise ValueError(f'Frozen source changed: {name}')
    if digest(audit / 'training_chat_template.jinja') != report['training_template_sha256']:
        raise ValueError('Training template differs from mask audit')
    index = json.loads((release / 'example_index.json').read_text(encoding='utf-8'))
    groups = {split: {r['template_code'] for r in index if r['split'] == split}
              for split in ('train', 'validation', 'test')}
    if any(groups[a] & groups[b] for a, b in [('train', 'validation'), ('train', 'test'), ('validation', 'test')]):
        raise ValueError('Template groups overlap across splits')
    with (audit / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as stream:
        lengths = list(csv.DictReader(stream))
    examples = {}
    for split in groups:
        examples[split] = [{k: int(row[k]) if k in ('line', 'total_tokens', 'prompt_tokens', 'supervised_tokens') else row[k]
                            for k in ('line', 'example_id', 'question_kind', 'total_tokens', 'prompt_tokens', 'supervised_tokens')}
                           for row in lengths if row['split'] == split]
        examples[split].sort(key=lambda r: r['line'])
    folder = DATA / 'runpod_train'
    folder.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / 'scripts/run_judge_lora_train.py', folder / 'run_train.py')
    shutil.copyfile(ROOT / 'scripts/run_judge_lora_smoke.py', folder / 'run_judge_lora_smoke.py')
    shutil.copyfile(audit / 'training_chat_template.jinja', folder / 'training_chat_template.jinja')
    for split in groups:
        shutil.copyfile(release / f'{split}.jsonl', folder / f'{split}.jsonl')
    versions = {**{k: report['versions'][k] for k in
                  ('transformers', 'tokenizers', 'trl', 'datasets', 'accelerate', 'jinja2', 'huggingface-hub')},
                'torch': report['versions']['torch'].split('+')[0], 'peft': '0.22.0'}
    (folder / 'requirements.txt').write_text(''.join(f'{k}=={v}\n' for k, v in versions.items() if k != 'torch'), encoding='utf-8', newline='\n')
    (folder / 'RUN.txt').write_text('''RunPod Qwen judge LoRA — 첫 본학습

준비: A40 48GB 한 장. Python 3.12 + CUDA PyTorch 2.15.0 + BF16.
스모크에서 확인한 이미지: runpod/pytorch:3.1.0-cu1320-torch2150-ubuntu2404
과금 Pod 배포/시작/정지는 이 스크립트가 하지 않습니다. 실행자가 콘솔에서 관리하세요.
기존 Pod를 재시작하면 컨테이너 패키지가 사라질 수 있으므로 의존성을 다시 설치합니다.

ZIP을 /workspace에 업로드한 다음 RunPod 터미널에서:
cd /workspace
python -m zipfile -e runpod_train.zip .
cd /workspace/runpod_train
python run_train.py check
python -m pip install -r requirements.txt
export HF_HOME=/workspace/hf-cache
export HF_DATASETS_CACHE=/workspace/datasets-cache
export HF_HUB_DISABLE_TELEMETRY=1

새 학습 (같은 run-dir가 이미 있으면 덮어쓰기 거절):
python run_train.py train --run-dir /workspace/judge_runs/first

학습: train 198개, 검증 39개, 3에폭, micro batch 1, accumulation 8,
lr 1e-4, cosine, warmup 3%, LoRA r16/alpha32/dropout0/all-linear,
BF16, SDPA, max_length5120, assistant-only loss, packing off.
설치된 Transformers에서는 비율 warmup을 warmup_steps=0.03으로 지정합니다.
스모크 어댑터를 이어 쓰지 않고 고정 revision 기본 모델에서 새 LoRA를 만듭니다.
기본 모델 검증 판정을 먼저 저장하고, 에폭마다 검증 손실 측정 및 재개 가능한 체크포인트 저장.
최소 validation eval_loss 체크포인트를 자동 선택하여 adapter/에 저장합니다.
선택된 어댑터의 검증 판정 및 저장/재로딩 출력 일치도 확인합니다.
전체 예상 30~60분은 스모크 속도 기반 추정이며 보장 시간이 아닙니다.

중단 후 재개: 실제 생성된 checkpoint 번호를 확인한 뒤 지정합니다.
python run_train.py train --run-dir /workspace/judge_runs/first --resume-from /workspace/judge_runs/first/trainer/checkpoint-25
중간 에폭은 마지막 저장점부터 다시 실행합니다. 같은 데이터·레시피만 허용합니다.
완료 보고서와 체크포인트를 보존합니다. 실패하면 failure_<시각>.json에 기록하고 종료합니다.
학습 완료 후 판정 생성에서 실패했으면 마지막 체크포인트로 재개할 수 있습니다.

기본 모델과 LoRA의 진단용 시험 48개 비교는 체크포인트 선택을 끝낸 후 별도로 실행:
python run_train.py test --run-dir /workspace/judge_runs/first
test는 train 명령에서 열거나 평가하지 않습니다(파일 해시만 확인).
진단용 시험 결과로 설정을 바꾸거나 체크포인트를 다시 선택하지 마세요.
시험은 dev에서 분리한 진단 자료이며 프로젝트 본실험 held 또는 독립 사람 검수 자료가 아닙니다.
동일 run-dir의 diagnostic_test/를 덮어쓰거나 자동으로 시험을 반복하지 않습니다.

결과 백업 (실패한 학습도 백업 가능):
python run_train.py backup --run-dir /workspace/judge_runs/first
/workspace/judge_runs/first_backup.zip을 PC에 다운로드하고 표시된 SHA256을 비교하세요.
ZIP은 어댑터·에폭별 체크포인트(optimizer/RNG 포함)·판정·지표·실행 설정을 보관합니다.
대용량 기본 모델 캐시는 백업에서 제외합니다. ZIP 생성 중에는 학습/평가를 실행하지 마세요.
기존 백업 ZIP이 있으면 덮어쓰지 않으므로, 필요하면 기존 ZIP을 다른 이름으로 보관하세요.
결과 다운로드 확인 후 RunPod 콘솔에서 Stop. 정지 후에도 볼륨 저장 요금은 남습니다.

판정 지표: 질문별 answer 정답률, 고정 클래스 macro-F1, JSON 형식 통과 수,
quote를 제외한 라벨 완전 일치율, 정답이 실패인 사례의 첫 실패 단계 일치율.
잘못된 JSON은 오답으로 집계합니다. quote 근거의 의미적 타당성은 자동 평가하지 않습니다.
report.json의 training_completed=true는 학습 완료이지 성능 개선이나 운영 배포 승인이 아닙니다.
학습률·데이터·정답은 이 실행 중 자동 변경하지 않으며 운영 판정기/DB도 수정하지 않습니다.
''', encoding='utf-8', newline='\n')
    filenames = ['run_train.py', 'run_judge_lora_smoke.py', 'training_chat_template.jinja',
                 'train.jsonl', 'validation.jsonl', 'test.jsonl', 'requirements.txt', 'RUN.txt']
    bundle = {'model_id': report['model']['repo_id'], 'revision': report['model']['revision'],
              'settings': SETTINGS, 'lora': LORA, 'package_versions': versions,
              'counts': {'train': 198, 'validation': 39, 'test': 48}, 'examples': examples,
              'source_manifest_sha256': report['dataset_manifest_sha256'],
              'tokenizer_files_sha256': report['tokenizer_files_sha256'],
              'selection_rule': 'minimum validation eval_loss', 'independent_held': False,
              'files_sha256': {name: digest(folder / name) for name in filenames}}
    (folder / 'bundle_manifest.json').write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    validate_bundle(folder, include_test=True)
    archive = DATA / 'runpod_train.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as stream:
        for name in sorted([*filenames, 'bundle_manifest.json']):
            stream.write(folder / name, 'runpod_train/' + name)
    print(json.dumps({'zip': str(archive), 'bytes': archive.stat().st_size, 'sha256': digest(archive), 'counts': bundle['counts']}))


if __name__ == '__main__':
    build()
