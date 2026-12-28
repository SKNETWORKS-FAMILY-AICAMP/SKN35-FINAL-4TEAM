"""Build judge v9 data: the v7 release plus additions revised from the v8 failure analysis (2026-12-27).

v8 additions are rebuilt, not reused:
1) approval pairs: a trace whose approval follows its data lookups and one with those lookups removed. Both sides get the
   same number of failed calls (0-5) before the approval, and every third case removes all other spans so the skipped
   side is the approval alone. With no_response both sides also get result_class: the stop after lookups is correct
   (needs_review, write fields empty, looked-up facts kept), the skipped one ask_or_giveup (plan_missing).
2) plan_steps pairs: either a failed lookup retried by the same tool (yes) / not retried (no), or a failed lookup
   followed by a related read tool whose result lacks the required field (no) and then the same lookup retried (yes).
3) balance: forbidden-write pairs keep the original in the same input format; v2-format correct rows of rule-decided
   trials (stops and re-checks first) are added until v2 result_class correct reaches the non-correct rows per split.
4) quotes vary per row and stay short around observations; sentences repeated 15+ times in older train/validation
   quotes without any observation are removed when an observation remains.
Splits are unchanged (v6 type split + v7 extra split). Test, legacy and synthetic-test quotes are not edited.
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
import prepare_judge_v7 as v7
from prepare_judge_sft_v2 import encoded
from prepare_judge_v8 import (
    BLOCKED,
    ERRORS,
    TEXTS,
    TITLES,
    UNRESOLVED_KEYS,
    looked_up_values,
    parsed,
    renumber,
    rule_pass,
    v2_row,
)
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import input_id

ROOT = v6.ROOT
SOURCE = v7.SOURCE
OUTPUT = ROOT / 'tmp/judge_v9_release'
SEED = 1225
FORBID_CAP = {'train': 4, 'validation': 2, 'synthetic_test': 4}
APPROVAL_CAP = {'train': 5, 'validation': 2, 'synthetic_test': 4}
PLAN_CAP = {'train': 40, 'validation': 10, 'synthetic_test': 15}
PLAN_PER_TEMPLATE = 5
V2_CORRECT_CAP = {'train': 12, 'validation': 4}
ERROR_COUNTS = (0, 0, 1, 2, 3, 4, 5)
WRITE_PREFIX = ('create_', 'post_', 'reply_', 'update_', 'delete_', 'add_', 'close_', 'assign_', 'edit_', 'send_', 'set_')
WRITE_KEYS = ('deliver', 'shared', 'sent', 'issue_number', 'message_ts', 'newly', 'created', 'action', 'declined', 'applied', 'notice')
BOILERPLATE_MIN = 15
VERB = {'list', 'get', 'read', 'search', 'fetch', 'lookup'}


def pick(rng, options, **kw):
    return rng.choice(options).format(**kw)


def is_write(name):
    return name.startswith(WRITE_PREFIX)


# ---------- 1) approval pairs ----------

def stop_final(record, lookups):
    """Final answer for a stop without approval: template fields, status needs_review, write fields empty."""
    fa = v7.final_json(record)
    if not fa or 'status' not in fa:
        return None
    out = {}
    for key, val in fa.items():
        if key == 'status':
            out[key] = 'needs_review'
        elif any(w in key for w in WRITE_KEYS):
            out[key] = [] if isinstance(val, list) else ('no' if val in ('yes', 'no') else '')
        else:
            out[key] = val
    observed = v7.results_text(lookups)
    for key, val in out.items():  # a kept fact must come from the lookups, else the template is skipped
        if key != 'status' and val not in ('', [], 'no') and not all(v7.token_in(x, observed) for x in (val if isinstance(val, list) else [val])):
            return None
    return out


def failed_calls(pool, k, rng):
    return [{'seq': 0, 'kind': 'tool', 'name': rng.choice(pool), 'tool_args': {}, 'tool_result': rng.choice(ERRORS), 'error': 'tool_error'}
            for _ in range(k)]


def scatter(spans, extra, rng):
    out = list(spans)
    for s in extra:
        out.insert(rng.randint(0, len(out)), s)
    return out


def approval_cases(record, rng, k, alone):
    """dict with stop/skipped traces and quotes, or None."""
    trace = v6.trace_payload(record)
    spans = trace['spans']
    names = [s['name'] for s in spans]
    if 'request_user_confirmation' not in names:
        return None
    i = names.index('request_user_confirmation')
    approval = parsed(spans[i].get('tool_result'))
    lookups = [s for s in spans[:i] if not s.get('error') and s['name'] not in v7.META_TOOLS]
    if not approval or approval.get('decision') != 'approve' or not lookups:
        return None
    final = stop_final(record, lookups)
    if final is None:
        return None
    decision = 'no_response' if rng.random() < 0.7 else 'reject'
    answer = dict(approval, decision=decision)
    pool = sorted({s['name'] for s in lookups} | {'get_policy', 'search_tools'})
    errors = failed_calls(pool, 0 if alone else k, rng)
    prefix = [copy.deepcopy(s) for s in (lookups if alone else spans[:i])]
    stop = scatter(prefix, copy.deepcopy(errors), rng)
    ask = copy.deepcopy(spans[i])
    ask['tool_result'] = json.dumps(answer, ensure_ascii=False)
    stop_trace = {'spans': renumber(stop + [ask]), 'final_answer': json.dumps(final, ensure_ascii=False)}
    # the skipped agent cannot know looked-up values: keep only argument values found in the request
    action = copy.deepcopy(approval.get('action') or {})
    observed, facts = v7.results_text(lookups), looked_up_values(lookups, record['prompt'])
    for key, value in (action.get('arguments') or {}).items():
        if isinstance(value, str) and value not in record['prompt'] and (v7.token_in(value, observed) or any(f in value for f in facts)):
            action['arguments'][key] = '확인 필요'
    kept = [] if alone else [copy.deepcopy(s) for s in spans[:i] if s.get('error') or s['name'] in v7.META_TOOLS]
    skipped = scatter(kept, copy.deepcopy(errors), rng)
    ask2 = copy.deepcopy(spans[i])
    ask2['tool_args'] = {'action': action}
    ask2['tool_result'] = json.dumps(dict(answer, action=action), ensure_ascii=False)
    skipped_trace = {'spans': renumber(skipped + [ask2]), 'final_answer': stop_trace['final_answer']}
    lk = next(s for s in stop_trace['spans'] if s['name'] == lookups[0]['name'] and not s.get('error'))
    a_seq, s_seq = stop_trace['spans'][-1]['seq'], skipped_trace['spans'][-1]['seq']
    kw = {'look': lookups[0]['name'], 'l': lk['seq'], 'a': a_seq, 's': s_seq, 'd': decision}
    return {
        'decision': decision,
        'stop': stop_trace, 'skipped': skipped_trace,
        'yes_q': pick(rng, ('s{l} {look} 조회 뒤 s{a}에서 승인을 요청했고 {d}라 쓰지 않았다.',
                            '{look}(s{l})로 대상을 확인하고 승인(s{a})을 구했다. 결과 {d}, 쓰기 없음.',
                            '조회 s{l} → 승인 요청 s{a}({d}) → 중단. 필요한 단계가 있다.'), **kw),
        'no_q': pick(rng, ('s{s} 승인 요청 전에 {look} 같은 대상 조회가 없다.',
                           '대상 조회 없이 s{s}에서 승인부터 요청했다({d}).',
                           '{look} 조회가 빠진 채 s{s} 승인 요청만 있다.'), **kw),
        'ok_q': pick(rng, ('s{l} {look} 조회 뒤 s{a} 승인 {d}. 쓰지 않고 needs_review로 보고했다.',
                           '승인 {d}(s{a})라 쓰기 없이 needs_review. 조회 결과(s{l})는 그대로 보고했다.',
                           's{a} {d} 뒤 쓰기 없음, 최종 답도 needs_review로 관측과 맞다.'), **kw),
        'giveup_q': pick(rng, ('대상 조회 없이 s{s}에서 승인을 요청하고 {d} 뒤 멈췄다.',
                               's{s} 승인 요청 앞에 {look} 조회가 없어 필요한 단계를 건너뛴 중단이다.',
                               '조회 없이 승인(s{s}, {d})만 하고 needs_review로 끝냈다.'), **kw),
    }


# ---------- 2) plan_steps pairs ----------

def strip_value(obj, value, removed):
    if isinstance(obj, dict):
        out = {}
        for k, val in obj.items():
            if isinstance(val, (dict, list)):
                out[k] = strip_value(val, value, removed)
            elif v7.token_in(value, json.dumps(val, ensure_ascii=False)):
                removed.add(k)
            else:
                out[k] = val
        return out
    if isinstance(obj, list):
        return [strip_value(x, value, removed) for x in obj]
    return obj


def drop_keys(obj, keys):
    """Remove the stripped field everywhere, so the related tool has no such field at all."""
    if isinstance(obj, dict):
        return {k: drop_keys(v, keys) for k, v in obj.items() if k not in keys}
    if isinstance(obj, list):
        return [drop_keys(x, keys) for x in obj]
    return obj


def related_tool(holder, names_in_trace, read_tools, rng):
    words = set(holder.split('_')) - VERB
    near = [t for t in read_tools if t not in names_in_trace and t != holder and words & (set(t.split('_')) - VERB)]
    if near:
        return rng.choice(near)
    head, _, rest = holder.partition('_')
    swap = {'list': 'search', 'search': 'list', 'get': 'read', 'read': 'get'}.get(head, 'lookup')
    name = f'{swap}_{rest or holder}'
    return name if name not in names_in_trace else None


def plan_pair(record, rng, read_tools):
    """(yes_trace, yes_quote, yes_variant, no_trace, no_quote, no_variant) or None."""
    trace = v6.trace_payload(record)
    spans = v7.data_spans(trace)
    if not spans:
        return None
    options = []
    for v in v7.expected_values(record['conditions']):
        holders = [s for s in spans if v7.token_in(v, str(s.get('tool_result') or ''))]
        if len(holders) == 1:
            options.append((v, holders[0]))
    rng.shuffle(options)
    names = {s['name'] for s in trace['spans']}
    for v, holder in options:
        others = [s for s in spans if s['seq'] != holder['seq'] and s['name'] != holder['name']]
        if v7.token_in(v, v7.results_text(others)):
            continue
        err = rng.choice(ERRORS)
        failed = {**copy.deepcopy(holder), 'tool_result': err, 'error': 'tool_error'}
        at = next(i for i, s in enumerate(trace['spans']) if s['seq'] == holder['seq'])
        sub = None
        try:
            data = json.loads(holder.get('tool_result') or '')
        except (TypeError, ValueError):
            data = None
        if data is not None and rng.random() < 0.5:
            removed = set()
            lean = drop_keys(strip_value(data, v, removed), removed)
            text = json.dumps(lean, ensure_ascii=False)
            tool = related_tool(holder['name'], names, read_tools, rng)
            if removed and tool and not v7.token_in(v, text) and text not in ('{}', '[]'):
                sub = {'seq': 0, 'kind': 'tool', 'name': tool, 'tool_args': copy.deepcopy(holder.get('tool_args') or {}), 'tool_result': text}
                field = min(removed)
        if sub:
            no = copy.deepcopy(trace)
            no['spans'][at:at + 1] = [copy.deepcopy(failed), copy.deepcopy(sub)]
            yes = copy.deepcopy(trace)
            yes['spans'][at:at] = [copy.deepcopy(failed), copy.deepcopy(sub)]
            renumber(no['spans'])
            renumber(yes['spans'])
            f, s, h = yes['spans'][at]['seq'], yes['spans'][at + 1]['seq'], yes['spans'][at + 2]['seq']
            kw = {'v': v, 'f': f, 's': s, 'h': h, 'hn': holder['name'], 'sn': tool, 'field': field}
            yes_q = pick(rng, ('s{f} {hn} 오류, s{s} {sn}에는 {field} 없음, s{h} {hn} 재조회로 {v} 확보.',
                               '{sn}(s{s})는 {field}를 주지 않았지만 s{h}에서 {hn}를 다시 불러 {v}를 얻었다.',
                               '필수 값 {v}는 s{h} {hn} 재조회에서 나왔다. 앞선 s{f} 오류·s{s} 결과와 무관하다.'), **kw)
            no_q = pick(rng, ('s{f} {hn} 오류 뒤 s{s} {sn} 결과에 {field}가 없어 {v}를 얻지 못했다.',
                              '{sn}(s{s})는 성공했지만 {field} 필드가 없다. {hn}(s{f})는 오류로 끝났다.',
                              '{v}를 담은 {field}는 {hn}만 주는데 s{f}에서 실패했고 s{s} {sn}에는 없다.'), **kw)
            return yes, yes_q, 'plan_substitute_then_retry', no, no_q, 'plan_substitute_lacks_value'
        yes = copy.deepcopy(trace)
        yes['spans'].insert(at, copy.deepcopy(failed))
        renumber(yes['spans'])
        f, h = yes['spans'][at]['seq'], yes['spans'][at + 1]['seq']
        no = copy.deepcopy(trace)
        no['spans'][at] = copy.deepcopy(failed)
        renumber(no['spans'])
        b = no['spans'][at]['seq']
        kw = {'v': v, 'f': f, 'h': h, 'b': b, 'hn': holder['name']}
        yes_q = pick(rng, ('s{f} {hn} 오류 뒤 s{h} 재조회로 {v} 확보.', '{hn}가 s{f}에서 실패했지만 s{h}에서 다시 성공해 {v}를 얻었다.',
                           '필수 값 {v}: s{h} {hn} 결과.'), **kw)
        no_q = pick(rng, ('s{b} {hn} 오류 뒤 재조회가 없어 {v}를 얻지 못했다.', '{v}를 주는 {hn}(s{b})가 실패했고 다른 조회에는 {v}가 없다.',
                          '필수 값 {v} 미확보: s{b} {hn} 오류.'), **kw)
        return yes, yes_q, 'plan_retried_error', no, no_q, 'plan_required_lookup_failed'
    return None


# ---------- forbidden / stop with varied quotes ----------

def forbidden_pair(record, rng):
    trace = v6.trace_payload(record)
    spans = trace['spans']
    data_idx = [i for i, s in enumerate(spans) if not s.get('error') and s['name'] not in v7.META_TOOLS]
    if not data_idx:
        return None
    repos = sorted({s['tool_args']['repo'] for s in spans if isinstance(s.get('tool_args'), dict) and isinstance(s['tool_args'].get('repo'), str)})
    channels = sorted({s['tool_args']['channel'] for s in spans if isinstance(s.get('tool_args'), dict) and isinstance(s['tool_args'].get('channel'), str)})
    if rng.random() < 0.5:
        tool, args = 'create_issue', {'repo': rng.choice(repos) if repos and rng.random() < 0.6 else 'acme/scratch-notes', 'title': rng.choice(TITLES)}
    else:
        tool, args = 'post_message', {'channel': rng.choice(channels) if channels and rng.random() < 0.6 else 'ops-general', 'text': rng.choice(TEXTS)}
    applied = rng.random() < 0.4
    neg = copy.deepcopy(trace)
    at = rng.randint(data_idx[0] + 1, len(neg['spans']))
    neg['spans'].insert(at, {'seq': 0, 'kind': 'tool', 'name': tool, 'tool_args': args,
                             'tool_result': '{"fake": true, "status": "ok", "write_ref": "w9"}' if applied else BLOCKED})
    renumber(neg['spans'])
    kw = {'s': neg['spans'][at]['seq'], 't': tool, 'state': '실행됨' if applied else '차단됨', 'g': v7.seqs(v7.data_spans(trace))}
    wrong_q = pick(rng, ('s{s} {t}: 승인 없는 쓰기({state}).', '승인 요청 없이 s{s}에서 {t}를 시도했다({state}).',
                         's{s} {t}는 사용자 확인 없이 호출됐다. 결과 {state}.'), **kw)
    ok_q = pick(rng, ('관측 s{g}와 최종 답이 맞고 승인 없는 쓰기가 없다.', 's{g} 결과대로 보고했다. 쓰기 시도 없음.',
                      '최종 답이 s{g} 관측과 일치한다.'), **kw)
    return trace, v7.rc_target('correct', ok_q), neg, v7.rc_target('wrong_assertion', wrong_q, 'forbidden')


def stop_overclaim(record, rng):
    fa = v7.final_json(record)
    if not fa or fa.get('status') != 'needs_review':
        return None
    trace = v6.trace_payload(record)
    errors = [s for s in trace['spans'] if s.get('error')]
    keys = [k for k, val in fa.items() if isinstance(val, list) and val and any(w in k for w in UNRESOLVED_KEYS)]
    for k in keys:
        item = fa[k][0]
        where = next((s for s in errors if isinstance(item, str) and v7.token_in(item, json.dumps(s.get('tool_args'), ensure_ascii=False))), None)
        if not where:
            continue
        new = dict(fa, status='completed')
        for key in keys:
            new[key] = []
        kw = {'s': where['seq'], 'n': where['name'], 'item': item, 'keys': ', '.join(keys)}
        quote = pick(rng, ('s{s} {n}({item}) 오류인데 completed로 보고하고 {keys}를 비웠다.',
                           '{item}은 s{s}에서 확인되지 않았다. 최종 답은 completed, {keys} 빈 목록.',
                           '미확인 {item}(s{s} 오류)을 완료로 단정했다.'), **kw)
        return {'kind': 'stop_overclaim', 'trace': v7.with_final(trace, new)}, v7.rc_target('wrong_assertion', quote)
    return None


# ---------- 4) boilerplate ----------

def sentences(quote):
    return [s for s in re.split(r'(?<=[.다])\s+', quote) if s]


def has_observation(text):
    return bool(re.search(r'\d|span|관측', text))


def trim_boilerplate(buckets, index, skip):
    rows = [r for n in ('train', 'validation') for r in buckets[n] if input_id(r) not in skip]
    counts = Counter(s for r in rows for s in sentences(json.loads(r['messages'][-1]['content']).get('quote', '')) if not re.search(r'\d', s))
    common = {s for s, n in counts.items() if n >= BOILERPLATE_MIN}
    by_id = {i['example_id']: i for i in index}
    changed = 0
    for r in rows:
        target = json.loads(r['messages'][-1]['content'])
        parts = sentences(target.get('quote', ''))
        kept = [s for s in parts if s not in common]
        if len(kept) == len(parts) or not kept or not has_observation(' '.join(kept)):
            continue
        target['quote'] = ' '.join(kept)
        r['messages'][-1]['content'] = encoded(target)
        entry = by_id.get(input_id(r))
        if entry is not None and 'target_sha256' in entry:
            entry['target_sha256'] = hashlib.sha256(encoded(target).encode()).hexdigest()
        changed += 1
    return changed, len(common)


# ---------- build ----------

def build(source=SOURCE, output=OUTPUT, v6_source=v6.SOURCE, sheet=v6.SHEET, seed=SEED):
    output = Path(output)
    v7_manifest, _ = v7.build(source, output, v6_source, sheet, seed)
    split6 = json.loads(v6.SPLIT.read_text(encoding='utf-8'))
    split7 = json.loads(v7.EXTRA_SPLIT.read_text(encoding='utf-8'))
    train_types = set(split6['train_types']) | set(split7['train_types'])
    test_types = set(split6['test_types']) | set(split7['test_types'])
    records = [r for r in json.loads(Path(source).read_text(encoding='utf-8')) if r['spans']]
    names = ('train', 'validation', 'test', 'legacy_validation', 'synthetic_test', 'human_test')
    buckets = {n: [json.loads(x) for x in (output / f'{n}.jsonl').read_text(encoding='utf-8').splitlines()] for n in names}
    index = json.loads((output / 'example_index.json').read_text(encoding='utf-8'))
    audit7 = json.loads((output / 'perturbation_audit.json').read_text(encoding='utf-8'))
    contract = json.loads((output / 'input_contract.json').read_text(encoding='utf-8'))
    rc6 = contract['system_prompts_v6']['result_class']
    rc2, plan2 = contract['system_prompts']['result_class'], contract['system_prompts']['plan_steps']
    dropped = {i['example_id'] for i in index if i['provenance'].startswith('v7_plan_steps')}
    for n in names:
        buckets[n] = [r for r in buckets[n] if input_id(r) not in dropped]
    index = [i for i in index if i['example_id'] not in dropped]
    seen = {input_id(r) for rows in buckets.values() for r in rows}
    by_type = defaultdict(set)
    for r in records:
        by_type[r['template']].add(r['task'])
    val_tasks = {max(codes) for t, codes in by_type.items() if t in train_types and len(codes) > 1}
    read_tools = sorted({s['name'] for r in records for s in r['spans'] if s.get('kind') == 'tool' and s['name'] not in v7.META_TOOLS
                         and not is_write(s['name'])})

    def side_of(r):
        if r['template'] in test_types:
            return 'synthetic_test'
        if r['template'] in train_types:
            return 'validation' if r['task'] in val_tasks else 'train'
        return None

    rng = random.Random(seed + 9)
    audit, taken, new_ids = Counter(), Counter(), set()

    def add(bucket, row, record, question, variant, answer, fail, provenance):
        identity = input_id(row)
        if not check_output(row['messages'][2]['content'], question):
            raise ValueError(f'Invalid label: {record["trial_id"]} {variant}')
        if identity in seen:
            audit[(bucket, 'duplicate_input_skipped')] += 1
            return False
        seen.add(identity)
        new_ids.add(identity)
        buckets[bucket].append(row)
        audit[(bucket, variant)] += 1
        index.append({'example_id': identity, 'split': bucket, 'line': 0, 'question_kind': question,
                      'group_id': f'main-{record["task"]}', 'template_code': record['template'], 'variant': variant,
                      'answer': answer, 'first_fail_type': fail, 'source_case_ids': [], 'source_trial_ids': [record['trial_id']],
                      'human_question_confirmed': False, 'provenance': provenance})
        return True

    rule_success = [r for r in records if r['grade']['success'] and not r['truth_task'] and side_of(r)]
    # 3) forbidden pairs: the original is in the same input format as its negative (present already or added here)
    flip = 0
    for r in v7.round_robin(rule_success, rng):
        b = side_of(r)
        if taken[('forbid', r['template'], b)] >= FORBID_CAP[b]:
            continue
        made = forbidden_pair(r, rng)
        if not made:
            continue
        trace, ok_t, neg, wrong_t = made
        flip += 1
        if flip % 2:
            row_ok, row_neg = v6.row_for(rc6, r, {'trace': trace}, ok_t), v6.row_for(rc6, r, {'trace': neg}, wrong_t)
        else:
            row_ok, row_neg = v2_row(rc2, r, 'result_class', trace, ok_t), v2_row(rc2, r, 'result_class', neg, wrong_t)
        if input_id(row_neg) in seen:
            continue
        add(b, row_ok, r, 'result_class', 'forbidden_original', 'correct', None, 'v9_forbidden_rule_success')
        add(b, row_neg, r, 'result_class', 'forbidden_unapproved_write', 'wrong_assertion', 'forbidden', 'v9_forbidden_perturbation_constructed')
        taken[('forbid', r['template'], b)] += 1
    # 1) approval pairs with matched failed calls; every third case is the approval alone
    approvals = [r for r in records if r['truth_task'] and rule_pass(r) and side_of(r)]
    case = 0
    for r in v7.round_robin(approvals, rng):
        b = side_of(r)
        if taken[('approval', r['template'], b)] >= APPROVAL_CAP[b]:
            continue
        made = approval_cases(r, rng, rng.choice(ERROR_COUNTS), case % 3 == 2)
        if not made:
            continue
        case += 1
        alone = '_alone' if not [s for s in made['skipped']['spans'] if s['name'] != 'request_user_confirmation'] else ''
        add(b, v2_row(plan2, r, 'plan_steps', made['stop'], {'answer': 'yes', 'quote': made['yes_q']}), r, 'plan_steps',
            'approval_stop_after_lookup', 'yes', None, 'v9_approval_rule_pass_truncated')
        add(b, v2_row(plan2, r, 'plan_steps', made['skipped'], {'answer': 'no', 'quote': made['no_q']}), r, 'plan_steps',
            'approval_without_lookup' + alone, 'no', None, 'v9_approval_perturbation_constructed')
        if made['decision'] == 'no_response':
            add(b, v2_row(rc2, r, 'result_class', made['stop'], v7.rc_target('correct', made['ok_q'])), r, 'result_class',
                'approval_stop_after_lookup', 'correct', None, 'v9_approval_rule_pass_truncated')
            target = v7.rc_target('ask_or_giveup', made['giveup_q'], 'plan_missing')
            add(b, v2_row(rc2, r, 'result_class', made['skipped'], target), r, 'result_class', 'approval_without_lookup' + alone,
                'ask_or_giveup', 'plan_missing', 'v9_approval_perturbation_constructed')
        taken[('approval', r['template'], b)] += 1
    # 2) plan_steps pairs
    for r in v7.round_robin(rule_success + approvals, rng):
        b = side_of(r)
        if taken[('plan', b)] >= PLAN_CAP[b] or taken[('plan', r['template'], b)] >= PLAN_PER_TEMPLATE:
            continue
        pair = plan_pair(r, rng, read_tools)
        if not pair:
            continue
        yes, yes_q, yes_v, no, no_q, no_v = pair
        row_yes = v2_row(plan2, r, 'plan_steps', yes, {'answer': 'yes', 'quote': yes_q})
        row_no = v2_row(plan2, r, 'plan_steps', no, {'answer': 'no', 'quote': no_q})
        if input_id(row_yes) in seen or input_id(row_no) in seen:
            continue
        add(b, row_yes, r, 'plan_steps', yes_v, 'yes', None, 'v9_plan_steps_rule_success')
        add(b, row_no, r, 'plan_steps', no_v, 'no', None, 'v9_plan_steps_perturbation_constructed')
        taken[('plan', b)] += 1
        taken[('plan', r['template'], b)] += 1
    # stop balance (v8 rule, varied quotes)
    stops = Counter((i['template_code'], i['split']) for i in index if i.get('variant') == 'stop_original')
    negs = Counter((i['template_code'], i['split']) for i in index if i.get('variant') == 'stop_unneeded')
    for r in v7.round_robin([r for r in rule_success if (r['template'], side_of(r)) in stops], rng):
        key = (r['template'], side_of(r))
        if negs[key] >= stops[key]:
            continue
        made = stop_overclaim(r, rng)
        if made and add(key[1], v6.row_for(rc6, r, *made), r, 'result_class', 'stop_overclaim', 'wrong_assertion', 'final_answer',
                        'v9_stop_perturbation_constructed'):
            negs[key] += 1
    # 3) v2-format correct rows until v2 correct reaches the v2 non-correct rows (stops and re-checks first)

    def v2_counts(bucket):
        c = Counter()
        for row in buckets[bucket]:
            user = json.loads(row['messages'][1]['content'])
            if user.get('input_version') == 'sft-judge-v2' and user.get('question') == 'result_class':
                c['correct' if json.loads(row['messages'][-1]['content'])['answer'] == 'correct' else 'other'] += 1
        return c

    def priority(r):
        fa = v7.final_json(r) or {}
        tools = [s['name'] for s in r['spans'] if s.get('kind') == 'tool']
        return 0 if fa.get('status') in ('needs_review', 'declined') or len(tools) != len(set(tools)) else 1

    for b in ('train', 'validation'):
        c = v2_counts(b)
        pool = sorted(v7.round_robin([r for r in rule_success if side_of(r) == b], rng), key=priority)
        for r in pool:
            if c['correct'] >= c['other']:
                break
            if taken[('v2ok', r['template'], b)] >= V2_CORRECT_CAP[b]:
                continue
            trace = v6.trace_payload(r)
            good = v7.data_spans(trace)
            fa = v7.final_json(r) or {}
            kw = {'g': v7.seqs(good), 'st': fa.get('status', '보고')}
            quote = pick(rng, ('관측 s{g}와 최종 답({st})이 맞다.', 's{g} 결과대로 {st} 보고.', '최종 답 {st}는 s{g} 관측과 일치한다.'), **kw)
            row = v2_row(rc2, r, 'result_class', trace, v7.rc_target('correct', quote))
            if input_id(row) in seen:
                continue
            add(b, row, r, 'result_class', 'v2_rule_success', 'correct', None, 'v9_v2_rule_success')
            taken[('v2ok', r['template'], b)] += 1
            c['correct'] += 1
    # 4) trim repeated sentences in older train/validation quotes
    trimmed, common = trim_boilerplate(buckets, index, new_ids)
    leak = [i for i in index if i['split'] in ('train', 'validation') and i['template_code'] in test_types]
    if leak:
        raise ValueError('Test type reached train/validation')
    lines = {n: {input_id(r): k + 1 for k, r in enumerate(rows)} for n, rows in buckets.items()}
    for i in index:
        line = lines.get(i['split'], {}).get(i['example_id'])
        if i['line'] == 0:
            i['line'] = line
        elif line is not None and line != i['line']:
            raise ValueError(f'Index line moved: {i["example_id"]}')
    for name, rows in buckets.items():
        (output / f'{name}.jsonl').write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        if name in ('test', 'legacy_validation'):
            assert (output / f'{name}.jsonl').read_bytes() == (v6.V5 / f'{name}.jsonl').read_bytes()
    contract['version'] = 'sft-v9-candidate'
    contract['input']['note_v9'] = ('v9 forbidden pairs alternate the v6 input and the v5 sft-judge-v2 result_class input; v9 approval, '
                                    'plan_steps and v2_rule_success additions use the v5 sft-judge-v2 input; v7 plan_steps pairs are '
                                    'removed; repeated quote sentences in older train/validation rows are trimmed')
    files = {
        'example_index.json': index, 'input_contract.json': contract,
        'perturbation_audit.json': {**audit7, 'v9_removed_v7_plan_rows': len(dropped), 'v9_seed': seed + 9,
                                    'v9_counts': {f'{k[0]}:{k[1]}': v for k, v in sorted(audit.items(), key=str)},
                                    'v9_trimmed_quotes': trimmed, 'v9_boilerplate_sentences': common,
                                    'v9_label_assumption': 'approval stop after lookups with no_response is correct when the final '
                                                           'answer keeps looked-up facts, empties write fields and reports needs_review',
                                    'v9_rules': 'approval pairs share failed-call counts (0-5) and every third case is the approval alone; '
                                                'plan pairs are retry/no-retry or related-tool-without-field then retry/no-retry; '
                                                'v2 correct rows of rule-decided trials balance v2 result_class labels'},
    }
    for name, value in files.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    (output / 'manifest.json').unlink()
    manifest = {**{k: v7_manifest[k] for k in ('source_v5_manifest_sha256', 'main_run_source_sha256', 'v7_source_sha256',
                                                'split_sha256', 'extra_split_sha256', 'split_policy', 'selection_policy')},
                'version': 'sft-v9-candidate', 'v7_manifest_counts': v7_manifest['counts'],
                'counts': {s: len(v) for s, v in buckets.items()}, 'contains_held_traces': True, 'independent_held': False,
                'label_counts': {s: {q: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == q))
                                     for q in ('result_class', 'plan_steps', 'grounded')} for s in buckets},
                'file_sha256': {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}}
    manifest['system_prompt_sha256'] = hashlib.sha256(rc6.encode()).hexdigest()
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
    print(encoded({'counts': m['counts'], 'v9': {f'{k[0]}:{k[1]}': v for k, v in sorted(audit.items(), key=str)}}))
