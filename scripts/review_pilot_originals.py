"""Read supplied evidence without executing its scripts or changing historical grades."""

import argparse
import ast
import hashlib
import json
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path


def decode(value):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return ast.literal_eval(value)


def inspect_archive(path):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if sum(entry.file_size for entry in entries) > 20_000_000 or len({e.filename for e in entries}) != len(entries):
            raise ValueError('Oversized or duplicate evidence entries')
        if any(Path(entry.filename).is_absolute() or '..' in Path(entry.filename).parts for entry in entries):
            raise ValueError('Unsafe evidence path')
        files = {entry.filename: hashlib.sha256(archive.read(entry)).hexdigest() for entry in entries}
        runs = []
        retry = []
        ab = None
        for name in files:
            if not name.startswith('result_') or not name.endswith('.json'):
                continue
            data = json.loads(archive.read(name))
            if name == 'result_ab_gpt41mini.json':
                paired = {}
                for trial in data['trials']:
                    paired.setdefault(trial['code'], {})[trial['label']] = trial
                complete = [pair for pair in paired.values() if set(pair) == {'A', 'B'}]
                ab = {'complete_pairs': len(complete),
                      'paired_strict': dict(Counter(('both' if pair['A']['strict_success'] and pair['B']['strict_success'] else
                                                    'A_only' if pair['A']['strict_success'] else 'B_only' if pair['B']['strict_success'] else 'neither') for pair in complete)),
                      'additional_A_tool_calls': sum(trial.get('tools', []).count(tool) for trial in data['trials'] if trial['label'] == 'A' for tool in ['list_operation_runs', 'list_operation_issues']),
                      'A_more_input_tokens_relative_to_B': data['summary']['A']['in_tokens'] / data['summary']['B']['in_tokens'] - 1,
                      'B_fewer_input_tokens_relative_to_A': 1 - data['summary']['B']['in_tokens'] / data['summary']['A']['in_tokens'],
                      'conclusion': 'Descriptive pilot only; do not claim superiority or equivalence from these counts. Tool arguments unavailable.'}
            spans = data.get('spans', [])
            counts = Counter(tool for row in data.get('trials', [])
                             for tool in (row.get('tools', []) if isinstance(row.get('tools'), list) else row.get('tools', '').split(',')))
            runs.append({'file': name, 'model': data.get('model'), 'trials': len(data.get('trials', [])),
                         'spans_available': 'spans' in data, 'span_rows': len(spans),
                         'condition_results_available': 'grade_items' in data or any('conditions' in row for row in data.get('trials', [])),
                         'trial_ids_available': all('trial_id' in row for row in data.get('trials', [])),
                         'tool_counts_from_trial_name_lists': dict(counts),
                         'reported_experiment': data.get('experiment'),
                         'judge_is_llm_verified': False})
            for trial in data.get('trials', []):
                if not trial['code'].startswith('RETRY_'):
                    continue
                actual = [row for row in spans if row[0] == trial['code'] and row[1] == trial['label'] and row[3] == 'tool']
                queries = [row for row in actual if row[4] == 'query_issue_ids']
                retry.append({'file': name, 'code': trial['code'], 'label': trial['label'],
                              'tools_reported': trial.get('tools'), 'argument_result_evidence_available': bool(actual),
                              'query_calls_observed': len(queries) if actual else None,
                              'business_errors_with_tool_error': sum(row[7] == 'tool_error' and decode(row[6]).get('ok') is False for row in queries),
                              'normal_query_results': [{'args': decode(row[5]), 'result': decode(row[6]), 'span_error': row[7]} for row in queries]})
        return {'archive_sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'files': files,
                'runs': runs, 'retry_evidence': retry, 'ab_descriptive_review': ab,
                'findings': ['result_pilot_server.json contains no spans or grade_items; do not infer GPT retry argument/results from it.',
                             'A/B contains tool names and conditions but no spans; pair by code/label only.',
                             'Haiku expected temporary_unavailable responses carry span.error=tool_error. link-v2 must distinguish these from environment failures.',
                             'Attached execution scripts use by_rules via recording, not the role2 LLM judge. Stored wrong_assertion is not independent factual-error labeling.',
                             'Temporary DB and missing seeds/hashes/full prompts cannot be reconstructed from current scripts. A new run is new evidence.'],
                'scripts_executed': False, 'historical_grades_changed': False}


def summarize_costs(path):
    audit = inspect_archive(path)
    root = Path(__file__).resolve().parents[1]
    pack = json.loads((root / 'packs/it_ops/v0.1/pack.json').read_text(encoding='utf-8'))
    pilot = json.loads((root / 'packs/it_ops/v0.1/practice/pilot_selection.json').read_text(encoding='utf-8'))
    pilot_types = {t['template'] for t in pilot['templates']}
    remaining = [t for t in pack['tasks'] if t['template'] not in pilot_types]
    assert len({t['template'] for t in remaining}) == 35 and len(remaining) == 105
    runs = []
    with zipfile.ZipFile(path) as archive:
        for run in audit['runs']:
            data = json.loads(archive.read(run['file']))
            trials = data['trials']
            price = data['price_assumed']
            for row in trials:
                for key in ('in', 'out'):
                    if str(row[key]).isdigit() is False:
                        raise ValueError('Nonnegative integer token counts required')
            inputs = sum(int(t['in']) for t in trials)
            outputs = sum(int(t['out']) for t in trials)
            rates = [Decimal(str(price[k])) for k in ('in_per_1k_krw', 'out_per_1k_krw')]
            elapsed = Decimal(str(data['elapsed_sec']))
            if not trials or not elapsed.is_finite() or elapsed < 0 or any(not r.is_finite() or r < 0 for r in rates):
                raise ValueError('Finite nonnegative rates/time and nonempty trials required')
            cost = (inputs * rates[0] + outputs * rates[1]) / 1000
            recorded = data.get('engine_cost_krw')
            runs.append({
                'file': run['file'], 'model': data['model'], 'trials': len(trials),
                'unique_tasks': len({t['code'] for t in trials}),
                'input_tokens': inputs, 'output_tokens': outputs, 'price_assumed': price,
                'calculated_krw': float(cost), 'elapsed_sec': float(elapsed),
                'mean_krw_per_trial': float(cost / len(trials)),
                'elapsed_sec_per_trial': float(elapsed / len(trials)),
                'summed_trial_sec': sum(float(t['sec']) for t in trials) if all('sec' in t for t in trials) else None,
                'recorded_engine_krw': recorded,
                'engine_cost_matches': cost == Decimal(str(recorded)) if recorded is not None else None,
            })
    baselines = [r for r in runs if r['file'] in {
        'result_pilot_server.json', 'result_haiku55.json', 'result_haiku55_neutral.json'}]
    plans = []
    for name, tasks in [('remaining_35_types_smoke', 35), ('remaining_35_types_all_105_tasks', 105)]:
        count = tasks * 2  # Two candidates, one repetition; not a power calculation.
        estimates = [{'source': r['file'], 'model': r['model'],
                      'estimated_krw': round(r['mean_krw_per_trial'] * count, 3),
                      'estimated_serial_sec': round(r['elapsed_sec_per_trial'] * count, 1)} for r in baselines]
        gpt = next((e for e in estimates if e['source'] == 'result_pilot_server.json'), None)
        haiku = [e for e in estimates if e['model'] == 'claude-haiku-5-5']
        plans.append({'name': name, 'tasks_per_candidate': tasks, 'candidates': 2,
                      'repetitions': 1, 'trials_per_model': count, 'estimates': estimates,
                      'two_model_cost_range_krw': [round(gpt['estimated_krw'] + min(e['estimated_krw'] for e in haiku), 3),
                                                   round(gpt['estimated_krw'] + max(e['estimated_krw'] for e in haiku), 3)] if gpt and haiku else None})
    return {'date': '2026-11-30', 'status': 'descriptive_cost_summary_and_scale_proposal_not_approved',
            'archive_sha256': audit['archive_sha256'], 'source_files_sha256': audit['files'],
            'runs': runs, 'total_trials': sum(r['trials'] for r in runs),
            'total_calculated_krw': round(sum(r['calculated_krw'] for r in runs), 3),
            'total_elapsed_sec': round(sum(r['elapsed_sec'] for r in runs), 1),
            'scale_proposals': plans,
            'recommended_sequence': [
                'Resolve format/fresh-state gates and connect selected adapters before spending on new runs.',
                'Start with one representative task per remaining type, two candidates, one repetition (70 trials/model), in batches of five types.',
                'Inspect failures, actual tool uptake, token/time distribution and budget after each batch.',
                'Only then expand to all 105 tasks (210 trials/model); retain smoke outputs and rerun only if frozen settings changed.',
                'Choose repetitions with role3 power analysis; these counts are engineering coverage, not statistical sufficiency.'],
            'limitations': [
                'Calculated from supplied assumed KRW rates, not provider invoices or verified current prices; cached-token billing is unavailable.',
                'All six files describe separate runs, including reruns and old AB; total is archive evidence only, not all project spending.',
                'Pilot A/B used identical tools; old 52-trial AB and write reruns are not scale baselines.',
                'Wall time includes run overhead; linear serial estimates do not predict parallel execution or future task complexity.',
                'Remaining 35 means outside original pilot 15, not 35 unexposed held types. Actual runs covered 20 types.',
                'Real LLM judge calls, independent review labor, setup, infrastructure and retries beyond pilot behavior are excluded.',
                'Original memo approximations (~80 KRW/pilot, ~40 KRW/AB) differ from raw-token recalculation; confirm intended price basis with role1.'],
            'actual_billing_verified': False, 'new_model_calls': 0, 'historical_grades_changed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--cost-summary', action='store_true')
    options = parser.parse_args()
    result = summarize_costs(options.archive) if options.cost_summary else inspect_archive(options.archive)
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'runs': len(result['runs']), 'scripts_executed': False}))
