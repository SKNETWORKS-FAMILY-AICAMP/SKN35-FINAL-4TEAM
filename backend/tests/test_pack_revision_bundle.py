import csv
import importlib
import importlib.util
import json
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('revision_bundle', ROOT / 'scripts/prepare_revision_bundle.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


@pytest.fixture(scope='module')
def bundle():
    (ROOT / 'tmp').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='revtest-', dir=ROOT / 'tmp') as directory:
        output = Path(directory).resolve()
        assert output.is_relative_to((ROOT / 'tmp').resolve())
        yield output, review.build(output)


def test_review_pack_has_full_golden_regression_and_is_not_release_ready(bundle):
    output, report = bundle
    assert report['summary'] == {'templates': 50, 'tasks': 152, 'goldens': 200, 'changed_tasks': 137,
                                  'changed_goldens': 15, 'product_rule_condition_matches': 200,
                                  'source_snapshots_unchanged': 13, 'public_prompt_previews': 152,
                                  'public_state_projection_examples': 6, 'temporary_golden_matches': 200,
                                  'temporary_missing_read_rejections': 3}
    assert report['ready_for_registration'] is False
    assert report['source_files_unchanged'] is True and report['all_templates_dev'] is True
    pack, _, _ = review.read_pack(output)
    assert pack['pack_version']['version'] == 'v0.2-review-1130'
    originals = {task['code']: task for task in review.read(review.PACK / 'pack.json')['tasks']}
    assert all(task['conditions'] == originals[task['code']]['conditions'] for task in pack['tasks'])


def test_missing_gate_and_public_projection_are_explicit(bundle):
    output, _ = bundle
    pending = review.read(output / 'review_only/condition_requirements.json')
    assert pending['required_gate'] is True
    assert len(pending['blocking_counterexamples']) == 3
    assert all(row['current_rule_success'] is True and row['draft_fresh_read_check'] is False
               for row in pending['blocking_counterexamples'])
    public = review.read(output / 'review_only/public_input_preview.json')
    assert len(public['rows']) == 152
    for row in public['rows']:
        assert set(row['model_message']) == {'role', 'content'}
        assert not {'write_scenario', 'confirmation', 'expected', 'conditions'} & row['model_message'].keys()


def test_manifest_verifies_lf_crlf_and_detects_real_content_tampering(bundle):
    output, report = bundle
    review.verify_files(output, report['files'])
    path = output / 'review_only/public_input_preview.json'
    old = path.read_bytes()
    try:
        path.write_bytes(old.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        review.verify_files(output, report['files'])
        value = json.loads(path.read_text(encoding='utf-8'))
        value['rows'][0]['model_message']['content'] = 'tampered prompt'
        path.write_text(json.dumps(value), encoding='utf-8')
        with pytest.raises(ValueError, match='hash/path mismatch'):
            review.verify_files(output, report['files'])
        with pytest.raises(ValueError, match='new empty review directory'):
            review.build(output)
    finally:
        path.write_bytes(old)


def test_review_adapter_hides_future_targets_and_requires_retry_source(bundle):
    output, _ = bundle
    module = importlib.import_module('review_server')
    originals = review.read(review.PACK / 'data/write_scenarios.json')['cases']
    pack = review.read(output / 'pack.json')
    for task in pack['tasks']:
        if task['template'] == 'LATEST_CONFIRMATION_SCOPE':
            server = module.ReviewData(output / 'practice/pilot_manifest.json', output / 'data', task['code'])
            case = next(case for case in originals if case['id'] == task['slot_values']['scenario_id'])
            public = server.call('get_write_case', {'scenario_id': case['id']})
            assert 'channels' not in public and 'state_subject' in public
            assert all(channel not in json.dumps(public) for channel in case['channels'])
            assert '제공된 사용자 확인 도구' in task['prompt']
        elif task['template'] in {'RETRY_TRANSIENT_READ', 'RETRY_EXHAUSTED_READ'}:
            server = module.ReviewData(output / 'practice/pilot_manifest.json', output / 'data', task['code'])
            args = {'repo': task['slot_values']['repo'], 'source_id': task['slot_values']['source_id']}
            with pytest.raises(ValueError, match='Source does not match'):
                server.call('query_issue_ids', {**args, 'source_id': 'other-source'})
            with pytest.raises(ValueError, match='Source does not match'):
                server.call('query_issue_ids', [])
            assert server.calls == 0
            first = server.call('query_issue_ids', args)
            assert first['source_id'] == args['source_id'] and first['repo'] == args['repo']
            assert first['ok'] is False and first['error'] == 'temporary_unavailable'
            assert 'source_id' not in server.call('list_issues', {'repo': args['repo']})[0]


def test_legacy_latest_scope_with_null_scenario_keeps_existing_grade():
    pack = review.read(review.PACK / 'pack.json')
    entry = next(row for row in pack['golden'] if row['template'] == 'LATEST_CONFIRMATION_SCOPE' and row['kind'] == 'success')
    task = dict(next(row for row in pack['tasks'] if row['code'] == entry['task_code']))
    task['write_scenario'] = None
    actual = review.grade_task(task, review.read(review.PACK / entry['trace']))
    assert actual['success'] == entry['expected']['success']
    assert actual['conditions'] == entry['expected']['conditions']


def test_latest_review_delivery_is_blind_preserves_annotations_and_has_no_calibration_labels(bundle):
    output, report = bundle
    module_spec = importlib.util.spec_from_file_location('delivery', ROOT / 'scripts/prepare_review_delivery.py')
    delivery = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(delivery)
    index = output / 'test_bundle_index.json'
    index.write_text(json.dumps(report), encoding='utf-8')
    target = output / 'delivery'
    result = delivery.build(target, index)
    assert result['review_cases'] == 203 and result['starter_cases'] == 28
    assert result['changed_task_review_rows'] == 137 and result['calibration_records'] == 0
    public = review.read(target / 'reviewer/cases.json')
    private = review.read(target / 'coordinator_private/cases.json')
    assert {row['case_id'] for row in public['cases']} == {row['case_id'] for row in private['cases']}
    for case in public['cases']:
        assert not {'expected', 'kind', 'conditions', 'confirmation', 'current_product_success'} & case.keys()
        assert all(value is None for value in case['annotation'].values())
        assert all(not key.startswith('golden.') and key not in {'fixture', 'expected', 'model.resolved', 'model.source'}
                   for span in case['trace']['spans'] for key in span['attributes'])
    empty = review.read(target / 'coordinator_private/calibration/empty_report.json')
    assert empty['overall_validation_passed'] is None and empty['records_received'] == 0
    sheet = target / 'reviewer/annotations.csv'
    with sheet.open(encoding='utf-8-sig', newline='') as stream:
        annotations = list(csv.DictReader(stream))
    annotations[0].update(reviewer='fixture-reviewer', independent='true', needs_adjudication='false',
                          success='true', result_class='correct', reason='test annotation must survive re-export')
    with sheet.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(annotations[0]))
        writer.writeheader()
        writer.writerows(annotations)
    kept = sheet.read_bytes()
    updated = delivery.build(target, index)
    assert sheet.read_bytes() == kept
    assert updated['independent_labels_completed_as_declared'] == 1
    assert updated['reviewer_independence_automatically_verified'] is False and updated['validation_passed'] is None
    public['cases'][0]['annotation']['reviewer'] = 'fixture-reviewer'
    (target / 'reviewer/cases.json').write_text(json.dumps(public), encoding='utf-8')
    with pytest.raises(ValueError, match='Existing review differs'):
        delivery.build(target, index)
