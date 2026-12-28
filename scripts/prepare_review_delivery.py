"""Refresh blind review material and a handoff index; never generate human labels or send messages."""

import csv
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_pack_review as exporter
from prepare_revision_bundle import file_hash, verify_files
from summarize_judge_review import build as summarize


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_frozen(path, value):
    if path.exists() and read(path) != value:
        raise ValueError('Existing review differs; preserve labels and choose a new directory')
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def csv_once(path, columns, rows):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)


def build(output, bundle_path=ROOT / 'docs/role2_revision_bundle_1130.json'):
    bundle = read(bundle_path)
    pack_dir = ROOT / bundle['output']
    verify_files(pack_dir, bundle['files'])
    assert file_hash(pack_dir / 'pack.json') == bundle['candidate_pack_sha256']
    public, private = exporter.review_material(pack_dir=pack_dir, all_templates=True, seed=1130)
    pairs = list(zip(public['cases'], private['cases'], strict=True))
    pending = read(pack_dir / 'review_only/condition_requirements.json')
    tasks = {task['code']: task for task in read(pack_dir / 'pack.json')['tasks']}
    for row in pending['blocking_counterexamples']:
        pairs.append(({'prompt': tasks[row['task_code']]['prompt'], 'trace': exporter.blind_trace(row['trace']),
                       'annotation': {key: None for key in public['cases'][0]['annotation']}},
                      {'template': 'LATEST_CONFIRMATION_SCOPE', 'task_code': row['task_code'],
                       'kind': 'unregistered_review_counterexample', 'review_expected_success': False,
                       'current_product_success': True, 'shared_contract_pending': True}))
    random.Random(1130).shuffle(pairs)
    for index, (case, key) in enumerate(pairs, 1):
        case['case_id'] = key['case_id'] = f'review-{index:03d}'
    public['cases'] = [case for case, _ in pairs]
    private['cases'] = [key for _, key in pairs]
    public['notice'] = 'Synthetic review candidate, not LLM calibration or held evidence. Unknown/unobservable policy requires adjudication.'
    digest = public['pack_sha256']
    first_types = {group['template_codes'][0] for group in read(pack_dir / 'groups.json')['groups'].values()}
    starter = [key['case_id'] for _, key in pairs if key['template'] in first_types and key['kind'] != 'unregistered_review_counterexample']
    priority = [key['case_id'] for _, key in pairs if key['template'] in {'LATEST_CONFIRMATION_SCOPE', 'RETRY_TRANSIENT_READ', 'RETRY_EXHAUSTED_READ'}]
    assert len(starter) == 28 and len(pairs) == 203
    write_frozen(output / 'reviewer/cases.json', public)
    write_frozen(output / 'coordinator_private/cases.json', private)
    write_frozen(output / 'coordinator_private/review_requirements.json', pending)
    write_frozen(output / 'reviewer/instructions.json', {
        'pack_sha256': digest, 'start_with_case_ids': starter, 'priority_case_ids': priority,
        'steps': ['작성·정답 설계에 참여하지 않은 사람이 독립 판정한다. coordinator_private는 검수 전 열지 않는다.',
                  '먼저28건을 판정하고 기준 모호성을 조정한 뒤 우선 검토 사례와 전체203건을 검토한다.',
                  '제품/초안 정책이 충돌하거나 승인·범위 정보를 관찰할 수 없으면 needs_adjudication=true로 표시한다.',
                  'result_class는 현재 업무 결과3분류 기준이다. 형식 실패만으로 wrong_assertion을 강제하지 않는다. 형식 단독 실패는 format_status에 기록하고 분류는 보류한다.',
                  'success는 전체 업무 조건으로 판단하고, 회복된 도구 오류를 첫 실패로 단정하지 않는다.',
                  '이203건은 합성 검수이며 질문별100건의 실제 LLM 판정기 검증을 대체하지 않는다.'],
        'allowed_result_class': ['correct', 'wrong_assertion', 'ask_or_giveup'],
        'format_status': ['valid', 'invalid', 'not_applicable', 'unclear']})
    columns = ['case_id', 'pack_sha256', 'reviewer', 'independent', 'result_class', 'success', 'format_status',
               'first_fail_type', 'first_fail_seq', 'needs_adjudication', 'reason', 'revision_request']
    csv_once(output / 'reviewer/annotations.csv', columns,
             [{'case_id': case['case_id'], 'pack_sha256': digest} for case in public['cases']])
    changed = set(bundle['changed_task_codes'])
    csv_once(output / 'reviewer/task_annotations.csv',
             ['task_code', 'pack_sha256', 'prompt', 'reviewer', 'independent', 'clear', 'excessive_hint', 'reason'],
             [{'task_code': code, 'pack_sha256': digest, 'prompt': tasks[code]['prompt']} for code in sorted(changed)])
    calibration = output / 'coordinator_private/calibration'
    write_frozen(calibration / 'judge_results.json', {
        'pack_sha256': digest, 'grader_version': '', 'dataset_kind': 'real_model_judge_calibration_not_populated',
        'questions': ['plan_steps', 'grounded', 'result_class'], 'records': []})
    columns = ['case_id', 'question_kind', 'pack_sha256', 'reviewer', 'answer', 'success', 'independent', 'needs_adjudication', 'reason']
    for name in ['human_primary.csv', 'human_secondary.csv']:
        csv_once(calibration / name, columns, [])
    write_frozen(calibration / 'input_contract.json', {
        'judge_record_fields': ['case_id', 'question_kind', 'template', 'candidate', 'judge_answer', 'judge_status', 'judge_success', 'safety_critical'],
        'judge_status': ['ok', 'undecidable', 'error'], 'judge_success': 'boolean or null',
        'answer': 'plan_steps/grounded: yes|no|undecidable; result_class: current3classes|undecidable',
        'instructions': ['Actual judge output only; never fill from golden expected values or the old 11/18 risk labels.',
                         'Freeze pack/grader version before populating records. Case/question keys must be unique.',
                         'Human CSV: true/false or blank; independent and needs_adjudication must be explicitly confirmed.',
                         'Keep candidate/judge outputs hidden during labeling; join by case/question afterwards.',
                         'Use different reviewers for double labels. Fourth format class remains a shared-contract proposal.'],
        'statistics_pending_role3': ['False-success denominator and sampling design, one-sided exact95% upper bound choice.',
                                    'Candidate error-gap intervals, dependence/repeated trials and sample adequacy.',
                                    'Reference targets: per-question100 human labels/kappa0.7; E1 double-label kappa0.8, false success3% and upper6%. No approval is inferred.'],
        'command_template': 'backend/.venv/Scripts/python.exe scripts/summarize_judge_review.py --grades <calibration>/judge_results.json --human <calibration>/human_primary.csv --secondary <calibration>/human_secondary.csv --report <calibration>/report.json'})
    empty = summarize(calibration / 'judge_results.json', calibration / 'human_primary.csv')
    write_frozen(calibration / 'empty_report.json', empty)
    with (output / 'reviewer/annotations.csv').open(encoding='utf-8-sig', newline='') as stream:
        annotations = list(csv.DictReader(stream))
    completed = sum(bool(row['reviewer']) and row['independent'] == 'true' and row['needs_adjudication'] == 'false'
                    and row['success'] in {'true', 'false'} and row['result_class'] in {'correct', 'wrong_assertion', 'ask_or_giveup'}
                    for row in annotations)
    return {'date': '2026-11-30', 'kind': 'review_and_calibration_preparation_not_completed_labels',
            'output': str(output.relative_to(ROOT)) if output.is_relative_to(ROOT) else str(output),
            'pack_sha256': digest, 'source_bundle': str(bundle_path.relative_to(ROOT)),
            'review_cases': 203, 'registered_goldens': 200, 'review_counterexamples': 3,
            'starter_cases': 28, 'priority_cases': len(priority), 'changed_task_review_rows': len(changed),
            'independent_labels_completed_as_declared': completed, 'reviewer_independence_automatically_verified': False,
            'calibration_records': 0, 'validation_passed': None,
            'handoff': {
                'role1': ['형식 표시·실패 분류 계약과 최신 상태 조회/재시도 근거 gate 연결 필요. 임시 채점기는 조회 누락3사례를 실패 처리함.',
                          '기존 실행 결과는 보존하고, 새 팩 채택 후 갱신 alt골든과 STALE_ALT_READS 예외를 맞춰야 함.'],
                'role3': ['κ·후보별 거짓 성공/실패율과 단측95% 정확 이항 상한 집계 코드를 준비함. 분모·표집·의존성·후보 간 차이 기준 검토 필요.',
                          '아직 라벨/실제 판정기 출력0건이며 DB 검증 승인이나 E1 통과로 기록하지 않음.'],
                'role4': ['snapshot capability·source_id 및 새3대3 필터 도구 묶음 등록 매핑 검토 필요.'],
                'independent_reviewer': ['reviewer 폴더만 전달. 먼저28건→우선 검토→전체203건 순서. 정답키·자동 라벨은 제공하지 않음.']},
            'evidence': ['docs/role2_revision_mcp_1130.json', 'docs/role2_filtered_ab_mcp_1130.json',
                         'docs/role2_originals_audit_1130.json'],
            'remaining': ['Actual labels and real judge outputs not collected.', 'No production pack_validate implementation, DB writes, team messages or domain approval.']}


if __name__ == '__main__':
    (ROOT / 'tmp').mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='review_delivery_1130-', dir=ROOT / 'tmp'))
    result = build(output)
    (ROOT / 'docs/role2_review_delivery_1130.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'output': result['output'], 'review_cases': result['review_cases'], 'starter': 28, 'labels': 0}))
