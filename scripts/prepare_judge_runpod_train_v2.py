"""Package compact judge SFT v2 and validation-answer checkpoint selection for RunPod."""

import csv
import json
import shutil
import zipfile
from pathlib import Path

from run_judge_lora_train import digest, validate_bundle
from run_judge_lora_train_v2 import SELECTION_RULE, SETTINGS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'


def build():
    release = DATA / 'sft_v2_release'
    audit = DATA / 'qwen_tokenizer_check_v2'
    source = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    checked = json.loads((audit / 'report.json').read_text(encoding='utf-8'))
    original = json.loads((DATA / 'runpod_train/bundle_manifest.json').read_text(encoding='utf-8'))
    if digest(release / 'manifest.json') != checked['dataset_manifest_sha256']:
        raise ValueError('Dataset differs from v2 mask audit')
    for name, expected in source['file_sha256'].items():
        if digest(release / name) != expected:
            raise ValueError(f'Frozen v2 source changed: {name}')
    groups = {s: set(source['splits'][s]['templates']) for s in ('train', 'validation', 'test')}
    if any(groups[a] & groups[b] for a, b in [('train', 'validation'), ('train', 'test'), ('validation', 'test')]):
        raise ValueError('Template groups overlap')
    with (audit / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as stream:
        lengths = list(csv.DictReader(stream))
    examples = {s: [{k: int(r[k]) if k in ('line', 'total_tokens', 'prompt_tokens', 'supervised_tokens') else r[k]
                    for k in ('line', 'example_id', 'question_kind', 'total_tokens', 'prompt_tokens', 'supervised_tokens')}
                   for r in lengths if r['split'] == s] for s in groups}
    folder = DATA / 'runpod_train_v2'
    folder.mkdir(exist_ok=True)
    mappings = {
        ROOT / 'scripts/run_judge_lora_train_v2.py': 'run_train.py',
        ROOT / 'scripts/run_judge_lora_train.py': 'run_judge_lora_train.py',
        ROOT / 'scripts/run_judge_lora_smoke.py': 'run_judge_lora_smoke.py',
        audit / 'training_chat_template.jinja': 'training_chat_template.jinja',
        DATA / 'runpod_train/requirements.txt': 'requirements.txt',
        **{release / name: name for name in ('train.jsonl', 'validation.jsonl', 'test.jsonl', 'example_index.json', 'contrast_pairs.json')},
    }
    for path, name in mappings.items():
        shutil.copyfile(path, folder / name)
    instructions = '''RunPod judge SFT v2 — 실행 안내

기존 v1 데이터·ZIP·결과·어댑터는 보존합니다. v2는 새 기본 모델 LoRA로 시작합니다.
Python3.12 + CUDA PyTorch2.15.0 + BF16 GPU 한 장. 기존 A40 이미지와 같은 환경입니다.
Pod 시작/정지와 비용 관리는 콘솔에서 합니다. 이 묶음은 GPU를 자동으로 빌리지 않습니다.

ZIP을 /workspace에 올리고 터미널에서:
cd /workspace
python -m zipfile -e runpod_train_v2.zip .
cd /workspace/runpod_train_v2
python run_train.py check
python -m pip install -r requirements.txt
export HF_HOME=/workspace/hf-cache
export HF_DATASETS_CACHE=/workspace/datasets-cache
export HF_HUB_DISABLE_TELEMETRY=1
python -u run_train.py train --run-dir /workspace/judge_runs/v2_first

학습258개 = 기존198개(판정 라벨 유지, 관측 근거 단축) + 합성 대조60개(10쌍·20실행·세질문).
합성 사례는 규칙에 따라 만든 학습 자료이며 실제 실행/독립 사람 검수 자료가 아닙니다.
검증39개·진단용 시험48개의 소속과 판정 라벨은 유지합니다. 기존 검증은 개발용으로 재사용됩니다.
검증/시험 원본을 학습으로 옮기거나 Slack 검증 사례를 합성 학습에 복사하지 않습니다.
contrast_pairs.json과 example_index.json에서 변경 조건과 합성 출처를 확인할 수 있습니다.

학습률1e-4, 3에폭, batch1/accumulation8, cosine/warmup3%, LoRA16/32/dropout0/all-linear,
BF16/SDPA/최대5120/assistant-only/packing off는 v1과 같습니다. 모델 revision도 고정합니다.
에폭마다 loss와 별도로 검증 답변39개를 생성합니다. JSON 오류는 오답입니다.
질문별 answer 정답률의 평균이 가장 높은 체크포인트를 선택하고 동점이면 먼저 나온 에폭을 유지합니다.
macro-F1, 형식 통과율, quote 제외 라벨 일치율도 기록합니다. loss만으로 선택하지 않습니다.
epoch_validation/checkpoint-*/에서 에폭별 판정·지표를 확인하세요. 마지막 에폭을 무조건 쓰지 않습니다.
기본 모델 검증, 선택 모델 검증, 저장/재로딩 출력 일치도 확인합니다.
에폭별 답변 생성이 추가되어 v1보다 검증 시간이 늘 수 있습니다. 성능 개선은 아직 확인하지 않았습니다.

중단 후 실제 마지막 저장점 번호로 재개 (33은 258개/batch1/accumulation8일 때 첫 에폭 예시):
python run_train.py train --run-dir /workspace/judge_runs/v2_first --resume-from /workspace/judge_runs/v2_first/trainer/checkpoint-33
같은 묶음·레시피만 허용합니다. v1 체크포인트로 재개하지 않습니다.

선택이 끝난 뒤에만 별도 진단용 시험 실행:
python run_train.py test --run-dir /workspace/judge_runs/v2_first
시험 결과로 설정/체크포인트를 다시 고르지 마세요. 프로젝트 held 성능이 아닙니다.

백업:
python run_train.py backup --run-dir /workspace/judge_runs/v2_first
/workspace/judge_runs/v2_first_backup.zip 다운로드 후 SHA256을 확인하고 Pod를 Stop 하세요.
정지 후에도 볼륨 저장 비용은 남습니다. 기존 결과·백업 ZIP은 덮어쓰지 않습니다.
판정 근거의 의미적 타당성이나 운영 적용 승인까지 자동으로 보장하지 않습니다.
'''
    (folder / 'RUN.txt').write_text(instructions, encoding='utf-8', newline='\n')
    filenames = [*mappings.values(), 'RUN.txt']
    bundle = {**{k: original[k] for k in ('model_id', 'revision', 'lora', 'package_versions', 'tokenizer_files_sha256')},
              'version': 'sft-judge-v2', 'settings': SETTINGS, 'selection_rule': SELECTION_RULE,
              'counts': {s: source['splits'][s]['unique_examples'] for s in groups}, 'examples': examples,
              'source_manifest_sha256': digest(release / 'manifest.json'), 'independent_held': False,
              'files_sha256': {name: digest(folder / name) for name in filenames}}
    (folder / 'bundle_manifest.json').write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    validate_bundle(folder, include_test=True, settings=SETTINGS)
    archive = DATA / 'runpod_train_v2.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as stream:
        for name in sorted([*filenames, 'bundle_manifest.json']):
            stream.write(folder / name, 'runpod_train_v2/' + name)
    print(json.dumps({'zip': str(archive), 'bytes': archive.stat().st_size, 'sha256': digest(archive), 'counts': bundle['counts']}))


if __name__ == '__main__':
    build()
