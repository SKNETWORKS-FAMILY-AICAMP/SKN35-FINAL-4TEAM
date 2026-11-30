"""Read supplied evidence without executing its scripts or changing historical grades."""

import argparse
import ast
import hashlib
import json
import zipfile
from collections import Counter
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    options = parser.parse_args()
    result = inspect_archive(options.archive)
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'runs': len(result['runs']), 'retry_trials': len(result['retry_evidence']), 'scripts_executed': False}))
