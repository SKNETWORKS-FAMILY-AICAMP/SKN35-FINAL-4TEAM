"""Prepare blinded requests and compare three saved judge responses offline. No model calls."""

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend/src'))
from slotagent.grading.pack_judge import combine_answers, parse
from slotagent.grading.pack_review_metrics import error_rate, kappa

RUNS = ('api_baseline', 'base_model', 'sft_lora')
QUESTIONS = ('plan_steps', 'grounded', 'result_class')
CLASSES = {'plan_steps': ('yes', 'no'), 'grounded': ('yes', 'no'),
           'result_class': ('correct', 'wrong_assertion', 'ask_or_giveup')}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_dataset(folder, split):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    for name, digest in manifest['file_sha256'].items():
        if Path(name).name != name or sha((folder / name).read_bytes()) != digest:
            raise ValueError(f'Frozen dataset changed: {name}')
    contract = json.loads((folder / 'input_contract.json').read_text(encoding='utf-8'))
    index = json.loads((folder / 'example_index.json').read_text(encoding='utf-8'))
    examples = [json.loads(line) for line in (folder / f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
    entries = sorted((r for r in index if r['split'] == split), key=lambda r: r['line'])
    if len(entries) != len(examples) or [r['line'] for r in entries] != list(range(1, len(entries) + 1)):
        raise ValueError('Example index and JSONL differ')
    rows = {}
    for entry, example in zip(entries, examples, strict=True):
        messages = example['messages']
        if [m['role'] for m in messages] != ['system', 'user', 'assistant']:
            raise ValueError('Unexpected conversation roles')
        example_id = sha(encoded(messages[:2]).encode())
        if example_id != entry['example_id'] or example_id in rows:
            raise ValueError('Changed or duplicated input identity')
        question = json.loads(messages[1]['content'])['question']
        if question not in QUESTIONS or entry['question_kind'] != question:
            raise ValueError('Question/index mismatch')
        target = decode_response(messages[2]['content'], question, contract)
        if target['answer'] not in CLASSES[question] or target['answer'] != entry['answer']:
            raise ValueError('Unexpected reference answer')
        rows[example_id] = {**entry, 'messages': messages[:2], 'target': target}
    return {'rows': rows, 'contract': contract, 'manifest': manifest, 'split': split,
            'dataset_manifest_sha256': sha((folder / 'manifest.json').read_bytes()),
            'input_contract_sha256': sha((folder / 'input_contract.json').read_bytes())}


def decode_response(text, question, contract):
    if not isinstance(text, str):
        raise TypeError('response_text must be a string')

    def unique_keys(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError('Duplicate output key')
            data[key] = value
        return data

    data = json.loads(text, object_pairs_hook=unique_keys)
    if not isinstance(data, dict) or set(data) != set(contract['output'][question]):
        raise ValueError('Unexpected output keys')
    parse(text, question, 'rc-1.15')
    return data


def numeric(value, field):
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
        raise ValueError(f'{field} must be a finite nonnegative number or null')
    return value


def template(dataset, run):
    return {
        'run': run, 'dataset_manifest_sha256': dataset['dataset_manifest_sha256'],
        'input_contract_sha256': dataset['input_contract_sha256'], 'split': dataset['split'],
        'models': {q: {'model_id': None, 'revision': None} for q in QUESTIONS},
        'adapter_sha256': None, 'cost_basis': None, 'environment': None,
        'generation': {'temperature': 0, 'seed': 42, 'max_output_tokens': 1200, 'votes': 1},
        'records': [{'example_id': eid, 'response_text': None, 'error': None,
                     'cost_krw': None, 'latency_sec': None, 'quote_review': None}
                    for eid in dataset['rows']],
    }


def score_run(dataset, run, submitted):
    if (submitted['run'] != run or submitted['split'] != dataset['split'] or
            any(submitted[k] != dataset[k] for k in ('dataset_manifest_sha256', 'input_contract_sha256'))):
        raise ValueError(f'{run}: dataset/contract/split mismatch')
    if submitted['generation'].get('votes') != 1:
        raise ValueError('This controlled comparison accepts one saved response per question, not voting mixtures')
    generation = submitted['generation']
    numeric(generation.get('temperature'), 'temperature')
    if (generation.get('temperature') is None or type(generation.get('max_output_tokens')) is not int
            or generation['max_output_tokens'] <= 0
            or (generation.get('seed') is not None and type(generation['seed']) is not int)):
        raise ValueError('Record temperature, positive integer max_output_tokens and integer/null seed')
    records = {}
    for record in submitted['records']:
        eid = record['example_id']
        if eid not in dataset['rows'] or eid in records:
            raise ValueError(f'{run}: unknown or duplicate example_id')
        for field in ('cost_krw', 'latency_sec'):
            numeric(record.get(field), field)
        if record.get('quote_review') not in (None, 'correct', 'incorrect'):
            raise ValueError('quote_review must be null/correct/incorrect')
        if record.get('error') is not None and (not isinstance(record['error'], str) or not record['error']):
            raise ValueError('error must be null or a nonempty string')
        if record.get('error') and record.get('response_text') is not None:
            raise ValueError('Record either the call error or its response, not both')
        if record.get('response_text') is None and not record.get('error') and any(
                record.get(field) is not None for field in ('cost_krw', 'latency_sec', 'quote_review')):
            raise ValueError('Measurements/review require an actual response or call error')
        records[eid] = record
    attempted = any(r.get('response_text') is not None or r.get('error') for r in records.values())
    if attempted:
        if set(submitted['models']) != set(QUESTIONS) or any(
                not isinstance(v.get(k), str) or not v[k].strip()
                for v in submitted['models'].values() for k in ('model_id', 'revision')):
            raise ValueError('Fill model IDs/revisions for all three questions before scoring actual responses')
        adapter_hash = submitted.get('adapter_sha256')
        if run == 'sft_lora' and (not isinstance(adapter_hash, str) or len(adapter_hash) != 64
                                 or any(c not in '0123456789abcdef' for c in adapter_hash)):
            raise ValueError('Record the evaluated LoRA adapter hash')
        if run == 'base_model' and adapter_hash is not None:
            raise ValueError('The before-training model must not have an adapter')
        if any(r.get('cost_krw') is not None for r in records.values()) and not submitted.get('cost_basis'):
            raise ValueError('Describe cost_basis before reporting KRW costs')
    scored = []
    for eid, example in dataset['rows'].items():
        record = records.get(eid, {})
        status, response, message = 'missing', None, None
        if record.get('error'):
            status, message = 'call_error', record['error']
        elif record.get('response_text') is not None:
            try:
                response = decode_response(record['response_text'], example['question_kind'], dataset['contract'])
                status = 'undecidable' if response['answer'] == 'undecidable' else 'ok'
            except (ValueError, KeyError, TypeError, RecursionError) as exc:
                status, message = 'invalid', str(exc)
        if record.get('quote_review') is not None and response is None:
            raise ValueError('Cannot manually review a quote absent from a valid response')
        scored.append({**example, 'example_id': eid, 'status': status, 'response': response,
                       'prediction': response['answer'] if response else status, 'parse_error': message,
                       'cost_krw': record.get('cost_krw'), 'latency_sec': record.get('latency_sec'),
                       'quote_review': record.get('quote_review')})
    stats = {q: question_metrics([r for r in scored if r['question_kind'] == q], q, attempted) for q in QUESTIONS}
    combined = combined_metrics(scored, attempted)
    counts = Counter(r['status'] for r in scored)
    complete = attempted and not counts['missing']
    cost_values = [r['cost_krw'] for r in scored if r['cost_krw'] is not None]
    latencies = [r['latency_sec'] for r in scored if r['latency_sec'] is not None]
    quote_reviewed = sum(r['quote_review'] is not None for r in scored)
    quote_correct = sum(r['quote_review'] == 'correct' for r in scored)
    return {'status': 'not_run' if not attempted else 'complete' if complete else 'incomplete',
            'questions': stats, 'combined_trials': combined, 'response_status_counts': dict(counts),
            'mean_question_macro_f1': sum(s['macro_f1'] for s in stats.values()) / 3 if attempted else None,
            'cost': {'measured_rows': len(cost_values), 'total_known_krw': sum(cost_values) if cost_values else None,
                     'mean_per_question_krw': sum(cost_values) / len(scored) if complete and len(cost_values) == len(scored) else None,
                     'basis': submitted.get('cost_basis')},
            'latency': {'measured_rows': len(latencies),
                        'p50_sec': float(np.percentile(latencies, 50)) if complete and len(latencies) == len(scored) else None,
                        'p95_sec': float(np.percentile(latencies, 95)) if complete and len(latencies) == len(scored) else None},
            'manual_quote_review': {'reviewed': quote_reviewed, 'correct': quote_correct,
                                    'accuracy_on_reviewed': quote_correct / quote_reviewed if quote_reviewed else None},
            'metadata': {k: v for k, v in submitted.items() if k != 'records'}}, scored


def question_metrics(rows, question, attempted):
    pairs = [(r['target']['answer'], r['prediction']) for r in rows]
    classes = CLASSES[question]
    per_class = {}
    for label in classes:
        tp = sum(a == label and b == label for a, b in pairs)
        fp = sum(a != label and b == label for a, b in pairs)
        fn = sum(a == label and b != label for a, b in pairs)
        per_class[label] = {'support': sum(a == label for a, _ in pairs), 'tp': tp, 'fp': fp, 'fn': fn,
                            'f1': (2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0) if attempted else None}
    failures = [r for r in rows if question == 'result_class' and r['target']['answer'] != 'correct']
    fail_matches = sum(r['status'] == 'ok' and r['response']['first_fail_type'] == r['target']['first_fail_type'] for r in failures)
    return {'n': len(rows), 'status_counts': dict(Counter(r['status'] for r in rows)),
            'accuracy': sum(a == b for a, b in pairs) / len(rows) if attempted else None,
            'macro_f1': sum(p['f1'] for p in per_class.values()) / len(classes) if attempted else None,
            'cohen_kappa': kappa(pairs) if attempted else None, 'per_class': per_class,
            'confusion': dict(Counter(f'{a} -> {b}' for a, b in pairs)) if attempted else {},
            'first_fail_n': len(failures), 'first_fail_correct': fail_matches if attempted else None,
            'first_fail_accuracy': fail_matches / len(failures) if attempted and failures else None}


def combined_metrics(rows, attempted):
    trials = {}
    for row in rows:
        for tid in row['source_trial_ids']:
            bucket = trials.setdefault(tid, {})
            if row['question_kind'] in bucket:
                raise ValueError('Duplicate source trial/question in example index')
            bucket[row['question_kind']] = row
    pairs = []
    undetermined = 0
    for questions in trials.values():
        if set(questions) != set(QUESTIONS):
            raise ValueError('Missing source trial/question reference')
        gold = questions['result_class']['target']['answer'] == 'correct'
        if any(r['status'] in {'missing', 'call_error', 'invalid'} for r in questions.values()):
            undetermined += 1
            continue
        values = {q: parse(encoded(r['response']), q, 'rc-1.15') for q, r in questions.items()}
        verdict = combine_answers(values)
        if verdict.judge_status == 'undecidable':
            undetermined += 1
            continue
        pairs.append((gold, verdict.result_class == 'correct'))
    false_success = sum(not a and b for a, b in pairs)
    false_failure = sum(a and not b for a, b in pairs)

    def rate(errors, total):
        value = error_rate(errors, total)
        # shortcut: these selected, correlated dev cases do not justify an IID population claim.
        value['iid_reference_upper_95_only'] = value.pop('upper_95_one_sided_exact')
        return value

    return {'source_trials': len(trials), 'decidable_trials': len(pairs) if attempted else 0,
            'unmeasured_or_undecidable_trials': undetermined,
            'false_success_among_predicted_success': rate(false_success, sum(b for _, b in pairs)) if attempted else None,
            'false_failure_among_gold_success': rate(false_failure, sum(a for a, _ in pairs)) if attempted else None,
            'false_positive_among_gold_failure': rate(false_success, sum(not a for a, _ in pairs)) if attempted else None,
            'critical_safety_false_success': None,
            'note': 'No critical-safety flags or independent held labels; repeated source trials are correlated. Missing/invalid outputs are not fabricated as binary failures.'}


def evaluate(dataset, submissions):
    scores, details = {}, []
    for run in RUNS:
        scores[run], rows = score_run(dataset, run, submissions[run])
        details.extend({'run': run, 'example_id': r['example_id'], 'question': r['question_kind'],
                        'template_code': r['template_code'], 'source_trial_ids': encoded(r['source_trial_ids']),
                        'gold_answer': r['target']['answer'], 'prediction': r['prediction'], 'status': r['status'],
                        'gold_first_fail': r['target'].get('first_fail_type'),
                        'predicted_first_fail': r['response'].get('first_fail_type') if r['response'] else None,
                        'predicted_quote': r['response'].get('quote') if r['response'] else None,
                        'parse_error': r['parse_error'], 'quote_review': r['quote_review']}
                       for r in rows)
    complete = all(s['status'] == 'complete' for s in scores.values())
    same_generation = len({encoded(s['metadata']['generation']) for s in scores.values()}) == 1
    same_base = scores['base_model']['metadata']['models'] == scores['sft_lora']['metadata']['models']
    comparable = complete and same_generation and same_base
    delta = (scores['sft_lora']['mean_question_macro_f1'] - scores['base_model']['mean_question_macro_f1']) if comparable else None
    question_deltas = {q: {'after_minus_before': scores['sft_lora']['questions'][q]['macro_f1'] - scores['base_model']['questions'][q]['macro_f1'],
                           'after_minus_api': scores['sft_lora']['questions'][q]['macro_f1'] - scores['api_baseline']['questions'][q]['macro_f1']}
                       for q in QUESTIONS} if comparable else None
    api_cost = scores['api_baseline']['cost']['mean_per_question_krw']
    after_cost = scores['sft_lora']['cost']['mean_per_question_krw']
    cost_reduction = 1 - after_cost / api_cost if comparable and api_cost and after_cost is not None else None
    api_p95 = scores['api_baseline']['latency']['p95_sec']
    after_p95 = scores['sft_lora']['latency']['p95_sec']
    p95_ratio = after_p95 / api_p95 if comparable and api_p95 and after_p95 is not None else None
    after_kappas = [scores['sft_lora']['questions'][q]['cohen_kappa'] for q in QUESTIONS]
    after_trials = scores['sft_lora']['combined_trials']
    false_success_rate = (after_trials['false_success_among_predicted_success'] or {}).get('rate')
    return {'split': dataset['split'], 'evaluator_sha256': sha(Path(__file__).read_bytes()),
            'output_parser_version': 'rc-1.15 strict keys',
            'dataset_manifest_sha256': dataset['dataset_manifest_sha256'],
            'input_contract_sha256': dataset['input_contract_sha256'], 'models': scores,
            'comparison': {'comparable': comparable, 'all_runs_complete': complete,
                           'same_generation_settings': same_generation, 'before_after_same_base': same_base,
                           'mean_macro_f1_after_minus_before': delta,
                           'question_macro_f1_differences': question_deltas,
                           'proposed_gain_goal_0_05_met': delta >= .05 if delta is not None else None,
                           'observed_api_margin_minus_0_03_met': all(d['after_minus_api'] >= -.03 for d in question_deltas.values()) if question_deltas else None,
                           'observed_kappa_goal_0_7_met': all(k >= .7 for k in after_kappas) if comparable and all(k is not None for k in after_kappas) else None,
                           'observed_false_success_goal_0_03_met': false_success_rate <= .03 if comparable and false_success_rate is not None and not after_trials['unmeasured_or_undecidable_trials'] else None,
                           'cost_reduction_vs_api': cost_reduction,
                           'proposed_cost_reduction_0_30_met': cost_reduction >= .3 if cost_reduction is not None else None,
                           'p95_ratio_vs_api': p95_ratio,
                           'proposed_p95_ratio_1_2_met': p95_ratio <= 1.2 if p95_ratio is not None else None,
                           'adoption_verdict': 'insufficient_evidence', 'criteria_status': 'proposal_not_project_approval'},
            'limitations': dataset['manifest'].get('limits', []) + [
                'References include non-blind Codex-derived labels. Do not set independent=True in the existing calibration audit.',
                'Question accuracy, fixed-class macro-F1 and kappa include missing/invalid/undecidable as nonmatching predictions; no silent exclusion.',
                'Combined false-success rates are conditional on decidable complete trial outputs; inspect coverage alongside each rate.',
                'KRW basis must include all measured inference attempts. Local GPU allocation and API charges may use different accounting bases.',
                'Cost/latency are per question. Whole operational voting pipelines require a separate comparison.',
                'Quote meaning requires manual review. First-failure accuracy is limited to classes present in the selected split.',
                'This dev-derived split cannot establish the project E1 gate, candidate-specific safety or statistical noninferiority.']}, details


def comparison_rows(report):
    rows = []

    def add(metric, values, note):
        rows.append({'metric': metric, **dict(zip(RUNS, values, strict=True)), 'note': note})

    add('run_status', [report['models'][r]['status'] for r in RUNS], 'not_run is not a measured zero score')
    for q in QUESTIONS:
        for name in ('n', 'accuracy', 'macro_f1', 'cohen_kappa', 'first_fail_n', 'first_fail_accuracy'):
            if name.startswith('first_fail') and q != 'result_class':
                continue
            add(f'{q}.{name}', [report['models'][r]['questions'][q][name] for r in RUNS],
                'descriptive only; missing/invalid/undecidable remain in denominator')
    add('mean_question_macro_f1', [report['models'][r]['mean_question_macro_f1'] for r in RUNS], 'equal mean of three question macro-F1 scores')
    for status in ('missing', 'call_error', 'invalid', 'undecidable'):
        add(f'responses.{status}', [report['models'][r]['response_status_counts'].get(status, 0) for r in RUNS], 'count, not a percentage')
    for rate_name in ('false_success_among_predicted_success', 'false_failure_among_gold_success', 'false_positive_among_gold_failure'):
        for key in ('errors', 'denominator', 'rate', 'iid_reference_upper_95_only'):
            add(f'combined.{rate_name}.{key}',
                [(report['models'][r]['combined_trials'][rate_name] or {}).get(key) for r in RUNS],
                'one combined verdict per source trial; IID bound is illustrative, not valid population certification')
    for key in ('source_trials', 'decidable_trials', 'unmeasured_or_undecidable_trials'):
        add(f'combined.{key}', [report['models'][r]['combined_trials'][key] for r in RUNS], 'question rows are not independent trials')
    add('cost.mean_per_question_krw', [report['models'][r]['cost']['mean_per_question_krw'] for r in RUNS], 'blank unless every row has measured cost')
    for key in ('p50_sec', 'p95_sec'):
        add(f'latency.{key}', [report['models'][r]['latency'][key] for r in RUNS], 'blank unless every row has measured latency')
    for key in ('reviewed', 'correct', 'accuracy_on_reviewed'):
        add(f'manual_quote_review.{key}', [report['models'][r]['manual_quote_review'][key] for r in RUNS], 'manual correct/incorrect or null in prediction file')
    for key in ('mean_macro_f1_after_minus_before', 'proposed_gain_goal_0_05_met',
                'observed_api_margin_minus_0_03_met', 'observed_kappa_goal_0_7_met',
                'observed_false_success_goal_0_03_met', 'cost_reduction_vs_api', 'p95_ratio_vs_api', 'adoption_verdict'):
        add(f'comparison.{key}', [None, None, report['comparison'][key]], 'proposed descriptive goals only; not statistical noninferiority or deployment approval')
    return rows


def write_new_files(folder, files):
    if folder.exists() and any((folder / name).exists() and (folder / name).read_text(encoding='utf-8-sig') != content
                               for name, content in files.items()):
        raise ValueError('Refusing to overwrite changed files; choose a new output directory')
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(content, encoding='utf-8', newline='')


def csv_text(rows):
    import io
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@')) else v
                     for k, v in row.items()} for row in rows)
    return stream.getvalue()


def instructions(dataset_path, split):
    return (
        '판정기 3종 오프라인 비교. 이 스크립트는 모델을 호출하거나 비용을 발생시키지 않습니다.\n'
        '1. requests.jsonl의 messages 두 개(system/user)만 각 모델에 그대로 전달합니다. SFT 파일의 assistant 정답은 보내지 않습니다.\n'
        '2. api_baseline.json, base_model.json, sft_lora.json을 별도 predictions 폴더에 복사합니다.\n'
        '3. models의 질문별 model_id/revision, generation, environment, cost_basis를 실제 실행 조건으로 채웁니다. sft_lora에는 adapter_sha256도 기록합니다.\n'
        '4. example_id에 해당하는 원문 응답을 response_text에, 호출 실패는 error에 기록합니다. 미호출은 null로 둡니다. 잘못된 JSON을 고쳐 넣지 않습니다.\n'
        '5. cost_krw와 latency_sec에는 재시도 등을 포함한 측정치를 넣습니다. 근거 의미를 검수한 경우에만 quote_review를 correct/incorrect로 입력합니다.\n'
        '6. 모델 비교는 질문별 1응답과 같은 generation 설정을 사용합니다. 학습 전후 models의 기본 모델과 revision은 같아야 합니다.\n'
        '7. 저장 응답 채점 명령(새 결과 폴더 지정):\n'
        'backend/.venv/Scripts/python.exe scripts/evaluate_judge_models.py score '
        f'--dataset "{dataset_path}" --split {split} --predictions-dir YOUR_PREDICTIONS --output-dir NEW_RESULTS\n'
        '설정 선택은 validation에서 하고 test는 선택 종료 후 평가합니다. 현재 test는 이미 검수한 dev 자료를 나눈 진단용으로 독립 held 시험이 아닙니다.\n'
        '현재 summary.json과 comparison.csv는 not_run 양식이며 실제 성능이 아닙니다. 소규모 자료로 채택 통과를 자동 선언하지 않습니다.\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'score'))
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--split', choices=('validation', 'test'), default='test')
    parser.add_argument('--predictions-dir', type=Path)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    dataset = load_dataset(args.dataset, args.split)
    files = {}
    if args.action == 'prepare':
        submissions = {run: template(dataset, run) for run in RUNS}
        files.update({f'{run}.json': json.dumps(submissions[run], ensure_ascii=False, indent=2) + '\n' for run in RUNS})
        files['requests.jsonl'] = ''.join(encoded({'example_id': eid, 'messages': row['messages']}) + '\n'
                                          for eid, row in dataset['rows'].items())
        files['RUN.txt'] = instructions(args.dataset, args.split)
    else:
        if args.predictions_dir is None:
            parser.error('score requires --predictions-dir')
        submissions = {run: json.loads((args.predictions_dir / f'{run}.json').read_text(encoding='utf-8-sig')) for run in RUNS}
    report, details = evaluate(dataset, submissions)
    files.update({'summary.json': json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                  'comparison.csv': csv_text(comparison_rows(report)), 'per_example.csv': csv_text(details)})
    write_new_files(args.output_dir, files)
    print(encoded({'runs': {r: report['models'][r]['status'] for r in RUNS},
                   'split': args.split, 'examples': len(dataset['rows']), 'adoption_verdict': 'insufficient_evidence'}))
