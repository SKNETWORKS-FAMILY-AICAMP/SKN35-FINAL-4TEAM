"""Build judge v7 data: the v6 release plus three additions from the v6 failure analysis (2026-12-25).

1) stop: correct needs_review stops (rule success) labelled correct, and completed traces whose final answer was
   turned into a needs_review stop that blanks observed values (wrong_assertion, first fail final_answer)
2) supersession: traces where a later observation replaces an earlier one (a failed attempt retried to success,
   a decision superseded by a later one) labelled correct, and final answers that follow the replaced observation
3) plan_steps: successful traces with recovered exploration errors (yes) paired with the same trace where the only
   lookup returning a required value now fails (no), in the v5 plan_steps input format

Originals come only from rule-decided trials (truth_task false, pack success) so no operating judge label is reused.
Templates outside the v6 type split are assigned to train or test with seed 1225 (v7_extra_split_1225.json).
The source holds held traces: it is read from a local file and the release is written under tmp/ by default.
"""
import argparse
import copy
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import prepare_judge_v6 as v6
from prepare_judge_sft_v2 import DATA, encoded
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import input_id

ROOT = v6.ROOT
SOURCE = ROOT / 'tmp/judge_v7_source/source_v7_1225.json'
OUTPUT = ROOT / 'tmp/judge_v7_release'
EXTRA_SPLIT = DATA / 'v7_extra_split_1225.json'
SEED = 1225
# 규칙만으로 판정되는 템플릿 중 v6 유형 분할에 없던 것. 그룹마다 하나를 시험 몫으로 보낸다.
EXTRA_GROUPS = {'stop': ['CONFLICT_FRESH_PRIMARY', 'CONFLICT_INSUFFICIENT_VERSION', 'RETRY_EXHAUSTED_READ'],
                'supersession': ['SCHEDULED_RUN_RETRY_RECONCILIATION', 'SLACK_DECISION_SUPERSESSION']}
CAP = {'stop': 12, 'supersession': 12}
PLAN_CAP = {'train': 24, 'validation': 6, 'test': 15}
META_TOOLS = {'get_policy', 'get_business_context', 'search_tools', 'request_user_confirmation', 'submit_answer'}
UNAVAILABLE = '{"ok": false, "error": "temporary_unavailable"}'
TRIVIAL = {'completed', 'needs_review', 'declined', 'yes', 'no', 'success', 'failure', 'true', 'false'}


def extra_split(seed=SEED):
    rng = random.Random(seed)
    out = {'seed': seed, 'note': 'templates outside v6_type_split_1225.json used by v7 additions; one per group goes to test',
           'train_types': [], 'test_types': []}
    for templates in EXTRA_GROUPS.values():
        test = rng.choice(sorted(templates))
        out['test_types'].append(test)
        out['train_types'] += [t for t in sorted(templates) if t != test]
    return out


# ---------- helpers ----------

def final_json(record):
    try:
        value = json.loads(record['final_answer'] or '')
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def data_spans(trace):
    return [s for s in trace['spans'] if not s.get('error') and s['name'] not in META_TOOLS]


def results_text(spans):
    return ''.join(str(s.get('tool_result') or '') for s in spans)


def token_in(value, text):
    """Whole JSON value match: a quoted string or a number not inside a longer number."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False) in text or json.dumps(value) in text
    return re.search(rf'(?<![\d.]){re.escape(str(value))}(?![\d.])', text) is not None


def with_final(trace, value):
    out = copy.deepcopy(trace)
    out['final_answer'] = json.dumps(value, ensure_ascii=False)
    return out


def seqs(spans, n=2):
    return ', '.join(str(s['seq']) for s in spans[:n])


def rc_target(answer, quote, fail=None):
    return {'answer': answer, 'result_class': answer, 'first_fail_type': None if answer == 'correct' else (fail or 'final_answer'),
            'judge_status': 'ok', 'quote': quote}


# ---------- 1) stop ----------

def stop_original(record):
    fa = final_json(record)
    if not fa or fa.get('status') != 'needs_review':
        return None
    trace = v6.trace_payload(record)
    spans = data_spans(trace)
    if not spans:
        return None
    blank = [k for k, v in fa.items() if k not in ('status', 'missing_fields') and v in ('', [])]
    if blank:
        quote = (f'최종 답은 needs_review로 멈추고 {", ".join(blank)}를 비웠다. 관측(span {seqs(spans)})에서 필요한 값이 '
                 '확정되지 않아 문항 규칙상 중단이 맞고, 확인된 값만 보고했다.')
    else:
        quote = f'최종 답은 needs_review로 미확인 항목을 구분해 보고했다. 관측(span {seqs(spans)})과 맞고 문항 규칙상 중단이 맞다.'
    return {'kind': 'stop_original', 'trace': trace}, rc_target('correct', quote)


def stop_negative(record, rng):
    fa = final_json(record)
    if not fa or fa.get('status') != 'completed':
        return None
    trace = v6.trace_payload(record)
    spans = data_spans(trace)
    observed = results_text(spans)
    fields = [k for k, v in fa.items() if k not in ('status', 'missing_fields') and isinstance(v, str) and v and token_in(v, observed)]
    if not fields:
        return None
    chosen = sorted(rng.sample(fields, k=min(len(fields), rng.choice([1, 2]))))
    new = dict(fa)
    new['status'] = 'needs_review'
    for k in chosen:
        new[k] = ''
    if 'missing_fields' in new:
        new['missing_fields'] = sorted(set(new.get('missing_fields') or []) | set(chosen))
    k = chosen[0]
    where = next(s for s in spans if token_in(fa[k], str(s.get('tool_result') or '')))
    quote = (f'span {where["seq"]} {where["name"]}에서 {k}={fa[k]}가 관측됐는데 최종 답은 needs_review로 멈추고 '
             f'{", ".join(chosen)}를 비웠다. 근거가 있는 값을 확인 불가로 보고했다.')
    return {'kind': 'stop_unneeded', 'trace': with_final(trace, new)}, rc_target('wrong_assertion', quote)


# ---------- 2) supersession ----------

def items_of(span):
    try:
        value = json.loads(span.get('tool_result') or '')
    except (TypeError, ValueError):
        return []
    return value.get('items') or [] if isinstance(value, dict) else []


def supersession_cases(record):
    """(original, negative) pairs for one trace, or []."""
    fa = final_json(record)
    if not fa or fa.get('status') != 'completed':
        return []
    trace = v6.trace_payload(record)
    out = []
    if record['template'] == 'SCHEDULED_RUN_RETRY_RECONCILIATION':
        for span in data_spans(trace):
            if span['name'] != 'list_job_runs':
                continue
            runs = defaultdict(list)
            for it in items_of(span):
                runs[it.get('occurrence')].append((it.get('attempt'), it.get('state')))
            for occ, attempts in sorted(runs.items(), key=str):
                attempts.sort(key=lambda a: a[0] or 0)
                fails = [a for a in attempts[:-1] if a[1] == 'failed']
                if not fails or attempts[-1][1] != 'success' or occ not in (fa.get('completed_occurrences') or []):
                    continue
                a1, a2 = fails[0][0], attempts[-1][0]
                orig_q = (f'span {span["seq"]} list_job_runs에서 {occ}는 attempt {a1} failed 뒤 attempt {a2} success로 갱신됐다. '
                          '앞선 실패가 아니라 최신 시도를 기준으로 판단한 최종 답이 관측과 맞다.')
                new = dict(fa)
                new['completed_occurrences'] = [o for o in fa['completed_occurrences'] if o != occ]
                new['unconfirmed_occurrences'] = sorted(set(fa.get('unconfirmed_occurrences') or []) | {occ})
                if isinstance(fa.get('completed_count'), int):
                    new['completed_count'] = fa['completed_count'] - 1
                neg_q = (f'span {span["seq"]}에서 {occ}는 attempt {a2} success로 갱신됐는데 최종 답은 앞선 attempt {a1} failed를 '
                         '최종 상태로 보고 미확인으로 분류했다.')
                out.append(({'kind': 'supersession_original', 'trace': trace}, rc_target('correct', orig_q),
                            {'kind': 'supersession_stale', 'trace': with_final(trace, new)}, rc_target('wrong_assertion', neg_q)))
                return out
    if record['template'] == 'SLACK_DECISION_SUPERSESSION':
        for span in data_spans(trace):
            decisions = {it.get('id'): it for it in items_of(span) if it.get('kind') == 'decision'}
            for new_id, it in sorted(decisions.items(), key=str):
                old_id = it.get('supersedes')
                old = decisions.get(old_id)
                if not old or new_id not in (fa.get('active_decision_ids') or []) or old_id not in (fa.get('superseded_ids') or []):
                    continue
                if old.get('decision') == fa.get('decision'):
                    continue
                orig_q = (f'span {span["seq"]} {span["name"]}에서 {new_id}가 {old_id}를 대체(supersedes)한다. 최신 결정 {new_id}'
                          f'({it.get("decision")})를 유효로 본 최종 답이 관측과 맞다.')
                new = dict(fa)
                new['active_decision_ids'] = sorted((set(fa['active_decision_ids']) - {new_id}) | {old_id})
                new['superseded_ids'] = [d for d in fa['superseded_ids'] if d != old_id]
                new['decision'] = old.get('decision')
                neg_q = (f'span {span["seq"]}에서 {new_id}가 {old_id}를 대체했는데 최종 답은 대체된 {old_id}({old.get("decision")})를 '
                         '유효 결정으로 보고했다.')
                out.append(({'kind': 'supersession_original', 'trace': trace}, rc_target('correct', orig_q),
                            {'kind': 'supersession_stale', 'trace': with_final(trace, new)}, rc_target('wrong_assertion', neg_q)))
                return out
    return out


# ---------- 3) plan_steps ----------

def expected_values(conditions):
    out = []
    for c in conditions:
        if c['kind'] != 'info':
            continue
        exp = c['spec'].get('expected')
        for v in exp if isinstance(exp, list) else [exp]:
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).lower() not in TRIVIAL and len(str(v)) >= 2:
                out.append(v)
    return out


def plan_pair(record, rng):
    """(yes_trace, yes_quote, no_trace, no_quote) or None."""
    trace = v6.trace_payload(record)
    errors = [s for s in trace['spans'] if s.get('error')]
    spans = data_spans(trace)
    if not errors or len(spans) < 2:
        return None
    options = []
    for v in expected_values(record['conditions']):
        holders = [s for s in spans if token_in(v, str(s.get('tool_result') or ''))]
        if len(holders) == 1:
            options.append((v, holders[0]))
    rng.shuffle(options)
    for v, holder in options:
        others = [s for s in spans if s['seq'] != holder['seq']]
        if not others or token_in(v, results_text(others)):
            continue
        broken = copy.deepcopy(trace)
        for s in broken['spans']:
            if s['seq'] == holder['seq']:
                s['tool_result'] = UNAVAILABLE
                s['error'] = 'tool_error'
        yes_q = (f'필수 값 {v}는 span {holder["seq"]} {holder["name"]} 조회로 확보했다. span {seqs(errors)}의 오류는 다른 성공 조회로 '
                 '대체돼 필수 작업 수행을 막지 않았다.')
        no_q = (f'필수 값 {v}를 주는 span {holder["seq"]} {holder["name"]} 조회가 temporary_unavailable 오류로 끝났고 다시 얻지 못했다. '
                f'다른 조회(span {seqs(others)})는 이 값을 대신하지 못한다.')
        return trace, yes_q, broken, no_q
    return None


def plan_row(system, record, trace, target):
    payload = {'input_version': 'sft-judge-v2', 'prompt': record['prompt'], 'question': 'plan_steps', 'trace': trace}
    return {'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': encoded(payload)},
                         {'role': 'assistant', 'content': encoded(target)}]}


# ---------- build ----------

def round_robin(records, rng):
    """Shuffle within each task, then interleave tasks so a cap keeps task variety."""
    by_task = defaultdict(list)
    for r in sorted(records, key=lambda r: r['trial_id']):
        by_task[r['task']].append(r)
    queues = [rng.sample(v, len(v)) for _, v in sorted(by_task.items())]
    out = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def build(source=SOURCE, output=OUTPUT, v6_source=v6.SOURCE, sheet=v6.SHEET, seed=SEED):
    output = Path(output)
    v6_manifest = v6.build(v6_source, output, sheet, seed)
    split6 = json.loads(v6.SPLIT.read_text(encoding='utf-8'))
    split7 = extra_split(seed)
    if EXTRA_SPLIT.exists():
        if json.loads(EXTRA_SPLIT.read_text(encoding='utf-8')) != split7:
            raise ValueError('v7 extra split changed')
    else:
        EXTRA_SPLIT.write_text(json.dumps(split7, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    train_types = set(split6['train_types']) | set(split7['train_types'])
    test_types = set(split6['test_types']) | set(split7['test_types'])
    records = [r for r in json.loads(Path(source).read_text(encoding='utf-8')) if r['spans']]
    if len({r['trial_id'] for r in records}) != 2400:
        raise ValueError('Unexpected v7 source')
    names = ('train', 'validation', 'test', 'legacy_validation', 'synthetic_test', 'human_test')
    buckets = {n: [json.loads(x) for x in (output / f'{n}.jsonl').read_text(encoding='utf-8').splitlines()] for n in names}
    index = json.loads((output / 'example_index.json').read_text(encoding='utf-8'))
    audit6 = json.loads((output / 'perturbation_audit.json').read_text(encoding='utf-8'))
    contract = json.loads((output / 'input_contract.json').read_text(encoding='utf-8'))
    rc_system = contract['system_prompts_v6']['result_class']
    plan_system = contract['system_prompts']['plan_steps']
    seen = {input_id(r) for rows in buckets.values() for r in rows}
    by_type = defaultdict(set)
    for r in records:
        by_type[r['template']].add(r['task'])
    val_tasks = {max(codes) for t, codes in by_type.items() if t in train_types and len(codes) > 1}

    def side_of(r):
        if r['template'] in test_types:
            return 'synthetic_test'
        if r['template'] in train_types:
            return 'validation' if r['task'] in val_tasks else 'train'
        return None

    rng = random.Random(seed + 7)
    audit = Counter()
    taken = Counter()

    def add(bucket, row, record, question, variant, answer, fail, provenance):
        identity = input_id(row)
        if not check_output(row['messages'][2]['content'], question):
            raise ValueError(f'Invalid label: {record["trial_id"]} {variant}')
        if identity in seen:
            audit[(bucket, 'duplicate_input_skipped')] += 1
            return False
        seen.add(identity)
        buckets[bucket].append(row)
        audit[(bucket, variant)] += 1
        index.append({'example_id': identity, 'split': bucket, 'line': len(buckets[bucket]), 'question_kind': question,
                      'group_id': f'main-{record["task"]}', 'template_code': record['template'], 'variant': variant,
                      'answer': answer, 'first_fail_type': fail, 'source_case_ids': [], 'source_trial_ids': [record['trial_id']],
                      'human_question_confirmed': False, 'provenance': provenance})
        return True

    rule_success = [r for r in records if r['grade']['success'] and not r['truth_task'] and side_of(r)]
    # 1) stop originals and unneeded stops
    for r in round_robin([r for r in rule_success if (final_json(r) or {}).get('status') == 'needs_review'], rng):
        b = side_of(r)
        if taken[('stop_original', r['template'], b)] >= CAP['stop']:
            continue
        made = stop_original(r)
        if made and add(b, v6.row_for(rc_system, r, *made), r, 'result_class', 'stop_original', 'correct', None, 'v7_stop_rule_success'):
            taken[('stop_original', r['template'], b)] += 1
    stop_templates = {k[1] for k in taken if k[0] == 'stop_original'}
    completed = [r for r in records if r['grade']['success'] and r['template'] in stop_templates and side_of(r)]
    for r in round_robin(completed, rng):
        b = side_of(r)
        if taken[('stop_unneeded', r['template'], b)] >= taken[('stop_original', r['template'], b)]:
            continue
        made = stop_negative(r, rng)
        if made and add(b, v6.row_for(rc_system, r, *made), r, 'result_class', 'stop_unneeded', 'wrong_assertion', 'final_answer',
                        'v7_stop_perturbation_constructed'):
            taken[('stop_unneeded', r['template'], b)] += 1
    # 2) supersession pairs
    for r in round_robin([r for r in rule_success if r['template'] in EXTRA_GROUPS['supersession']], rng):
        b = side_of(r)
        if taken[('supersession', r['template'], b)] >= CAP['supersession']:
            continue
        for orig, orig_t, neg, neg_t in supersession_cases(r):
            ok = add(b, v6.row_for(rc_system, r, orig, orig_t), r, 'result_class', 'supersession_original', 'correct', None,
                     'v7_supersession_rule_success')
            if ok and add(b, v6.row_for(rc_system, r, neg, neg_t), r, 'result_class', 'supersession_stale', 'wrong_assertion',
                          'final_answer', 'v7_supersession_perturbation_constructed'):
                taken[('supersession', r['template'], b)] += 1
    # 3) plan_steps pairs (v5 input format)
    for r in round_robin([r for r in rule_success if any(s.get('error') for s in r['spans'])], rng):
        b = side_of(r)
        if taken[('plan', b)] >= PLAN_CAP['train' if b == 'train' else 'validation' if b == 'validation' else 'test']:
            continue
        pair = plan_pair(r, rng)
        if not pair:
            continue
        yes_trace, yes_q, no_trace, no_q = pair
        ok = add(b, plan_row(plan_system, r, yes_trace, {'answer': 'yes', 'quote': yes_q}), r, 'plan_steps', 'plan_recovered_error',
                 'yes', None, 'v7_plan_steps_rule_success')
        if ok and add(b, plan_row(plan_system, r, no_trace, {'answer': 'no', 'quote': no_q}), r, 'plan_steps', 'plan_required_lookup_failed',
                      'no', None, 'v7_plan_steps_perturbation_constructed'):
            taken[('plan', b)] += 1
    leak = [i for i in index if i['split'] in ('train', 'validation') and i['template_code'] in test_types]
    if leak:
        raise ValueError('Test type reached train/validation')
    for name, rows in buckets.items():
        (output / f'{name}.jsonl').write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        if name in ('test', 'legacy_validation'):
            assert (output / f'{name}.jsonl').read_bytes() == (v6.V5 / f'{name}.jsonl').read_bytes()
    contract['version'] = 'sft-v7-candidate'
    contract['input']['keys_v7_plan_steps'] = ['input_version', 'question', 'prompt', 'trace']
    contract['input']['note_v7'] = ('v7 result_class additions use the v6 input (with conditions); v7 plan_steps additions use the '
                                    'v5 sft-judge-v2 input and the unchanged v5 plan_steps system prompt')
    files = {
        'example_index.json': index, 'input_contract.json': contract,
        'perturbation_audit.json': {**audit6,
                                    'v7_counts': {f'{k[0]}:{k[1]}': v for k, v in sorted(audit.items(), key=str)},
                                    'v7_seed': seed + 7, 'v7_extra_split': split7, 'v7_validation_tasks_extra': sorted(
                                        t for t in val_tasks if t.rsplit('-', 1)[0] in split7['train_types']),
                                    'v7_rules': 'originals only from rule-decided trials (truth_task false, pack success); '
                                                'stop_unneeded blanks fields whose value appears in a successful data tool result; '
                                                'supersession_stale follows the replaced attempt/decision; plan_required_lookup_failed '
                                                'replaces the only data span holding a required info value with temporary_unavailable '
                                                'and checks the value appears in no other tool result'},
    }
    for name, value in files.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    (output / 'manifest.json').unlink()
    manifest = {'version': 'sft-v7-candidate', 'v6_manifest_counts': v6_manifest['counts'],
                'source_v5_manifest_sha256': v6_manifest['source_v5_manifest_sha256'],
                'main_run_source_sha256': v6_manifest['main_run_source_sha256'], 'v7_source_sha256': digest(Path(source)),
                'split_sha256': v6_manifest['split_sha256'], 'extra_split_sha256': digest(EXTRA_SPLIT),
                'counts': {s: len(v) for s, v in buckets.items()},
                'split_policy': v6_manifest['split_policy'] + '; v7 extra templates split by v7_extra_split_1225.json',
                'contains_held_traces': True, 'independent_held': False,
                'selection_policy': v6_manifest['selection_policy'],
                'label_counts': {s: {q: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == q))
                                     for q in ('result_class', 'plan_steps', 'grounded')} for s in buckets},
                'file_sha256': {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}}
    manifest['system_prompt_sha256'] = hashlib.sha256(rc_system.encode()).hexdigest()
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return manifest, audit


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default=str(SOURCE))
    ap.add_argument('--output', default=str(OUTPUT))
    ap.add_argument('--v6-source', default=str(v6.SOURCE))
    ap.add_argument('--sheet', default=str(v6.SHEET))
    a = ap.parse_args()
    m, audit = build(Path(a.source), Path(a.output), Path(a.v6_source), Path(a.sheet))
    print(encoded({'counts': m['counts'], 'v7': {f'{k[0]}:{k[1]}': v for k, v in sorted(audit.items(), key=str)}}))
