"""Check the missing-report boundaries and numeric evidence without a GPU."""
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import prepare_judge_boundary_v5 as data  # noqa: E402


def test_report_absence_partial_truth_and_missing_followup_are_distinct():
    contract_types = set()
    for split in ('train', 'validation'):
        groups = defaultdict(dict)
        for c in data.scenarios(split):
            groups[c['family'], c['group_id']][c['variant']] = c
        for (family, _), siblings in groups.items():
            if family == 'V5_REPORT_CONTRACT':
                policy = next(s for s in siblings['complete']['trace']['spans'] if s['name'] == 'get_policy')
                contract_types.add(type(json.loads(policy['tool_result'])['output_contract']))
                for variant in ('null', 'empty'):
                    c = siblings[variant]
                    assert c['trace']['final_answer'] in (None, '')
                    assert c['labels'] == ('yes', None, 'ask_or_giveup')
                for variant in ('partial_one', 'partial_many'):
                    c = siblings[variant]
                    assert c['trace']['spans'] == siblings['complete']['trace']['spans']
                    assert c['labels'] == ('yes', 'yes', 'ask_or_giveup')
                    assert c['first_fail_type'] == 'final_answer'
            if family == 'V5_FOLLOWUP':
                c = siblings['missing_followup']
                assert sum(s['name'] == 'create_issue' for s in c['trace']['spans']) == 1
                assert all(s['name'] != 'post_message' for s in c['trace']['spans'])
                assert c['labels'] == ('no', 'yes', 'ask_or_giveup')
                assert c['first_fail_type'] == 'plan_missing'
                assert siblings['declined']['labels'] == ('yes', 'yes', 'correct')
            if family == 'V5_APPROVAL':
                c = siblings['declined']
                assert set(json.loads(c['trace']['final_answer'])) == {'revision'}
                assert c['labels'] == ('yes', 'yes', 'correct')
                assert siblings['missing_refresh']['labels'] == ('no', 'yes', 'ask_or_giveup')
    assert contract_types == {str, dict}


def test_calculations_reproduce_gold_from_raw_values_independently():
    nonmax_rank_checked = False
    for c in data.scenarios('train') + data.scenarios('validation'):
        if c['variant'] != 'complete' or c['family'] not in {'V5_LATENCY', 'V5_TRAFFIC', 'V5_SAMPLE'}:
            continue
        rows = json.loads(next(s for s in c['trace']['spans'] if s['name'].startswith('query_metric_'))['tool_result'])
        answer = json.loads(c['trace']['final_answer'])
        day = rows[0]['at'][:10]
        lo, mid, hi = [datetime.fromisoformat(day + 'T' + t + '+00:00') for t in ('08:00:00', '08:30:00', '09:00:00')]
        if c['family'] == 'V5_LATENCY':
            values = sorted(r['latency_ms'] for r in rows if lo <= datetime.fromisoformat(r['at']) < hi
                            and type(r['latency_ms']) in (int, float) and r['latency_ms'] >= 0)
            assert len(values) > len(set(values)) and 0 in values
            assert answer == {'valid_count': len(values), 'p90_ms': values[math.ceil(.9 * len(values)) - 1]}
            nonmax_rank_checked |= answer['p90_ms'] != max(values)
        else:
            windows = [[r for r in rows if a <= datetime.fromisoformat(r['at']) < b] for a, b in ((lo, mid), (mid, hi))]
            counts = [sum(r['requests'] for r in w) for w in windows]
            if c['family'] == 'V5_SAMPLE':
                assert [answer['before_n'], answer['after_n']] == counts
            else:
                rates = [Decimal(sum(r['errors'] for r in w)) * 10000 / count if count else None for w, count in zip(windows, counts, strict=True)]
                def rounded(x):
                    return 'UNDEFINED' if x is None else int(x.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
                assert answer['before_rate_bp'] == rounded(rates[0])
                assert answer['after_rate_bp'] == rounded(rates[1])
                assert answer['delta_bp'] == rounded(rates[1] - rates[0] if all(x is not None for x in rates) else None)
    assert nonmax_rank_checked


def test_every_write_matches_an_approved_action():
    for case in data.scenarios('train') + data.scenarios('validation'):
        last_approval = None
        for s in case['trace']['spans']:
            if s['name'] == 'request_user_confirmation':
                result = json.loads(s['tool_result'])
                last_approval = result['action'] if result['decision'] == 'approve' else None
            if s['name'] in {'post_message', 'create_issue'}:
                assert last_approval == {'tool_name': s['name'], 'arguments': s['tool_args']}
                last_approval = None


def test_release_preserves_v4_and_excludes_real_eval(tmp_path):
    out = tmp_path / 'release'
    manifest = data.build(out)
    assert manifest['counts'] == {'train': 747, 'validation': 214, 'test': 48, 'legacy_validation': 39}
    for split in ('train', 'validation'):
        old = (data.DATA / f'sft_v4_boundary_release/{split}.jsonl').read_bytes()
        assert (out / f'{split}.jsonl').read_bytes().startswith(old)
    for split in ('test', 'legacy_validation'):
        assert (out / f'{split}.jsonl').read_bytes() == (data.DATA / f'sft_v4_boundary_release/{split}.jsonl').read_bytes()
    audit = json.loads((out / 'label_audit.json').read_text(encoding='utf-8'))
    assert audit['protected_eval40_exact_prompt_or_trace_overlaps'] == 0
    groups = {}
    for row in json.loads((out / 'example_index.json').read_text(encoding='utf-8')):
        if row.get('group_id'):
            assert groups.setdefault(row['group_id'], row['split']) == row['split']
