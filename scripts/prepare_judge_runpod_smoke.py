"""Build a small training-only, hash-checked RunPod upload bundle."""

import csv
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs/evaluation/judge_sft_labels_1208'


def build():
    release = DATA / 'sft_v1_release'
    check = DATA / 'qwen_tokenizer_check'
    report = json.loads((check / 'report.json').read_text(encoding='utf-8'))
    manifest = json.loads((release / 'manifest.json').read_text(encoding='utf-8'))
    if hashlib.sha256((release / 'manifest.json').read_bytes()).hexdigest() != report['dataset_manifest_sha256']:
        raise ValueError('Dataset differs from tokenizer audit')
    examples = [json.loads(line) for line in (release / 'train.jsonl').read_text(encoding='utf-8').splitlines()]
    with (check / 'token_lengths.csv').open(encoding='utf-8-sig', newline='') as stream:
        lengths = [r for r in csv.DictReader(stream) if r['split'] == 'train']
    selected = []
    for q in ('plan_steps', 'grounded', 'result_class'):
        group = [r for r in lengths if r['question_kind'] == q]
        for row in (min(group, key=lambda r: int(r['total_tokens'])), max(group, key=lambda r: int(r['total_tokens']))):
            if row not in selected:
                selected.append(row)
    for row in sorted(lengths, key=lambda r: int(r['line'])):
        if len(selected) == 8:
            break
        if row not in selected:
            selected.append(row)
    folder = DATA / 'runpod_smoke'
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / 'scripts/run_judge_lora_smoke.py', folder / 'run_smoke.py')
    shutil.copyfile(check / 'training_chat_template.jinja', folder / 'training_chat_template.jinja')
    (folder / 'smoke_train.jsonl').write_text(''.join(json.dumps(examples[int(r['line']) - 1], ensure_ascii=False,
                                                              sort_keys=True, separators=(',', ':')) + '\n'
                                                    for r in selected), encoding='utf-8', newline='\n')
    requirements = '\n'.join(f'{name}=={report["versions"][name]}' for name in
                              ('transformers', 'tokenizers', 'trl', 'datasets', 'accelerate', 'jinja2', 'huggingface-hub'))
    (folder / 'requirements.txt').write_text(requirements + '\npeft==0.22.0\n', encoding='utf-8', newline='\n')
    (folder / 'RUN.txt').write_text('''RunPod Qwen LoRA smoke — 학습 연결 검사 전용

1. Python 3.12 + CUDA PyTorch 2.15.0 환경, BF16 지원 단일 GPU를 준비합니다.
   CPU용 torch를 설치하지 마세요. 버전·CUDA 가용성 검사는 모델 다운로드 전에 수행됩니다.
   작업·모델 캐시·outputs는 보존되는 /workspace 저장소에 두세요.
2. ZIP을 업로드해 압축을 푼 뒤, 압축을 푼 runpod_smoke 폴더에서 터미널을 엽니다.
3. python run_smoke.py --check-only
4. python -m pip install -r requirements.txt
5. export HF_HOME=/workspace/hf-cache
   export HF_HUB_DISABLE_TELEMETRY=1
   export HF_DATASETS_CACHE=/workspace/datasets-cache
6. python run_smoke.py --steps 10

위 마지막 명령부터 모델 가중치 다운로드와 실제 GPU 학습이 시작됩니다.
최대 20스텝만 허용하며 기본은 10스텝입니다. 학습 예제 8개만 포함됩니다.
별도로 가장 긴 4,388토큰 예제의 forward/backward를 한 번 먼저 검사하며 이때 가중치는 갱신하지 않습니다.
고정: LoRA rank 16 / alpha 32 / dropout 0 / all-linear / batch 1 / accumulation 1 /
learning rate 1e-4 / BF16 / max_length 5120 / packing off / assistant-only loss.
Attention은 PyTorch SDPA를 사용하며 별도 flash-attn 빌드를 요구하지 않습니다.
외부 서비스에 데이터·로그·어댑터를 게시하지 않습니다. 검증·시험 파일도 포함하지 않습니다.

outputs/<실행시각>/report.json 및 adapter/를 내려받아 보관하세요.
pipeline_passed=true는 학습 연결·가중치 갱신·저장/재로딩 검사 통과를 뜻합니다.
format_valid_count는 학습 예제 3개에 대한 JSON 형식 진단이며 정확도나 일반화 성능이 아닙니다.
짧은 학습에서 JSON 형식이 틀려도 학습 연결 실패와 별도로 보고합니다.
오류·OOM은 report.json에 기록하고 종료합니다. 자동 재시도·GPU 증설·본 학습은 하지 않습니다.
GPU 메모리·속도와 Linux/CUDA 호환성은 아직 실측하지 않았습니다.
사용을 마쳤다면 결과를 백업한 뒤 RunPod 콘솔에서 컴퓨트 과금 상태를 확인하세요.
''', encoding='utf-8', newline='\n')
    filenames = ['run_smoke.py', 'training_chat_template.jinja', 'smoke_train.jsonl', 'requirements.txt', 'RUN.txt']
    files = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in filenames}
    bundle = {'model_id': report['model']['repo_id'], 'revision': report['model']['revision'],
              'tokenizer_files_sha256': report['tokenizer_files_sha256'],
              'package_versions': {**{k: report['versions'][k] for k in
                                     ('transformers', 'tokenizers', 'trl', 'datasets', 'accelerate', 'jinja2', 'huggingface-hub')},
                                   'torch': report['versions']['torch'].split('+')[0], 'peft': '0.22.0'},
              'selection': [{**r, 'line': int(r['line']), 'total_tokens': int(r['total_tokens'])} for r in selected],
              'source_train_sha256': manifest['file_sha256']['train.jsonl'],
              'source_manifest_sha256': report['dataset_manifest_sha256'],
              'longest_train_example_included': max(int(r['total_tokens']) for r in selected) == report['lengths']['train']['max'],
              'files_sha256': files, 'gpu_test_executed': False}
    (folder / 'bundle_manifest.json').write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    archive = DATA / 'runpod_smoke.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in sorted([*filenames, 'bundle_manifest.json']):
            z.write(folder / name, 'runpod_smoke/' + name)
    print(json.dumps({'zip': str(archive), 'bytes': archive.stat().st_size,
                      'examples': len(selected), 'max_tokens': max(r['total_tokens'] for r in bundle['selection'])}))


if __name__ == '__main__':
    build()
