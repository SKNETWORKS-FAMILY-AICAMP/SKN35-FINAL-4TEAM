"""Join blind human CSV labels to frozen judge JSON and report offline diagnostics."""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend/src'))
from slotagent.grading.pack_review_metrics import summarize


def read_labels(path, pack_hash):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        required = {'case_id', 'question_kind', 'pack_sha256', 'reviewer', 'answer', 'success', 'independent', 'needs_adjudication'}
        if not required <= set(reader.fieldnames or []):
            raise ValueError('Missing required blind calibration CSV columns')
        labels = list(reader)
    result = {}
    for row in labels:
        if row['pack_sha256'] != pack_hash:
            raise ValueError('Human labels belong to another pack')
        key = (row['case_id'], row['question_kind'])
        if key in result:
            raise ValueError('Duplicate human case/question')
        result[key] = row
    return result


def boolean(value):
    if value in (None, ''):
        return None
    if value not in {'true', 'false'}:
        raise ValueError('Use true/false or blank for boolean labels')
    return value == 'true'


def build(grades_path, human_path, secondary_path=None):
    grades = json.loads(grades_path.read_text(encoding='utf-8'))
    if not isinstance(grades['pack_sha256'], str) or not grades['pack_sha256']:
        raise ValueError('Frozen pack hash required')
    if grades['records'] and not grades.get('grader_version'):
        raise ValueError('Freeze the grader version before aggregating real records')
    primary = read_labels(human_path, grades['pack_sha256'])
    secondary = read_labels(secondary_path, grades['pack_sha256']) if secondary_path else {}
    rows = []
    known = set()
    for grade in grades['records']:
        key = (grade['case_id'], grade['question_kind'])
        if key in known:
            raise ValueError('Duplicate judge case/question')
        known.add(key)
        if grade.get('judge_status') not in {'ok', 'undecidable', 'error'}:
            raise ValueError('Explicit judge_status required')
        human = primary.get(key, {})
        second = secondary.get(key, {})
        if second and human.get('reviewer') and second.get('reviewer') == human['reviewer']:
            raise ValueError('Double labels must come from different reviewers')
        rows.append({**grade, 'judge_answer': grade.get('judge_answer') if grade['judge_status'] == 'ok' else 'undecidable',
                     'judge_success': grade.get('judge_success') if grade['judge_status'] == 'ok' else None,
                     'human_answer': human.get('answer'),
                     'human_success': boolean(human.get('success')),
                     'independent': bool(human.get('reviewer')) and boolean(human.get('independent')) is True,
                     'needs_adjudication': boolean(human.get('needs_adjudication')),
                     'secondary_answer': second.get('answer') if second.get('reviewer') and boolean(second.get('independent')) is True and boolean(second.get('needs_adjudication')) is False else None})
    if primary.keys() - known or secondary.keys() - known:
        raise ValueError('Human case/question not present in the frozen judge file')
    result = summarize(rows, grades['questions'])
    result.update(pack_sha256=grades['pack_sha256'], grader_version=grades.get('grader_version'),
                  dataset_kind=grades['dataset_kind'])
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grades', type=Path, required=True)
    parser.add_argument('--human', type=Path, required=True)
    parser.add_argument('--secondary', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    result = build(args.grades, args.human, args.secondary)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'records': result['records_received'], 'validation_passed': result['overall_validation_passed']}))
