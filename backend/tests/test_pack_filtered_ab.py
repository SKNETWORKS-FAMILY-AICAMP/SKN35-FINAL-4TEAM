import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from slotagent.common.checks import template_scope

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / 'packs/it_ops/v0.1'
sys.path.insert(0, str(PACK / 'practice'))
FilterData = importlib.import_module('filter_server').FilterData
spec = importlib.util.spec_from_file_location('filtered_ab', ROOT / 'scripts/prepare_filtered_ab.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def data():
    return FilterData(PACK / 'practice/servers.json', PACK / 'data')


def test_candidates_have_equal_size_runtime_data_and_capability_scope():
    result = review.build()
    a, b = result['candidate_specs']['A'], result['candidate_specs']['B']
    assert len(a['tools']) == len(b['tools']) == 3
    assert a['runtime'] == b['runtime'] and a['mcp_servers'] == b['mcp_servers']
    pack = json.loads((PACK / 'pack.json').read_text(encoding='utf-8'))
    codes = {row['template'] for row in result['tasks']}
    templates = [row for row in pack['templates'] if row['code'] in codes]
    assert set(template_scope(a['tools'], templates).values()) == {'in_scope'}
    assert template_scope(a['tools'], templates) == template_scope(b['tools'], templates)
    assert result['tasks_count'] == 26 and result['paid_model_calls'] == 0
    assert all(row['B_rows'] < row['A_rows'] and row['same_matching_records'] for row in result['preflight_witnesses'])


def test_filtered_raw_records_equal_client_side_filtering():
    server = data()
    repo = 'acme/payment-service'
    raw = server.call('list_issues', {'repo': repo})
    expected = [row for row in raw if row['state'] == 'open' and not row['assignees'] and 'bug' in row['labels']]
    assert server.call('query_issues', {'repo': repo, 'state': 'open', 'unassigned': True, 'label': 'bug'}) == expected
    assert server.call('query_issues', {'repo': 'acme/absent', 'state': 'open'}) == []
    with pytest.raises(ValidationError):
        server.call('query_issues', {'repo': repo})


def test_time_filters_use_half_open_ranges_and_timezone_equivalence():
    server = data()
    args = {'repo': 'acme/payment-service', 'environment': 'production',
            'finished_from': '2026-11-16T00:00:00+09:00', 'finished_before': '2026-11-17T00:00:00+09:00'}
    original = server.call('query_deployments', args)
    assert original
    assert original == server.call('query_deployments', {**args, 'finished_from': '2026-11-15T15:00:00Z',
                                                        'finished_before': '2026-11-16T15:00:00Z'})
    with pytest.raises(ValueError, match='Timezone required'):
        server.call('query_deployments', {**args, 'finished_from': '2026-11-16T00:00:00'})
    with pytest.raises(ValueError, match='ordered time interval'):
        server.call('query_deployments', {**args, 'finished_from': args['finished_before']})
    with pytest.raises(ValueError, match='Time field unavailable'):
        server.call('query_issues', {'repo': 'acme/ops-service', 'updated_before': '2026-11-17T00:00:00+09:00'})
