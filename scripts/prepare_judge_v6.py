"""Build judge v6 data: frozen v5 rows plus real main-run traces with pack conditions and write-content perturbations.

Decisions (2026-12-25, docs/evaluation/eng_evaluation.md "판정기 v6 설계 결정"):
- input adds pack conditions (specs only); per-condition rule results are never given
- target is result_class of rule-passing requires_truth_judge trials
- main-run traces are split by question type (v6_type_split_1225.json); test types never reach train/validation
- every truth trigger in pack 9 is a write-content token check, so negatives add an unobserved claim to the
  approved and executed write content while keeping required tokens and avoiding forbidden ones

The main-run source holds held traces: it is read from a local file and the release is written under tmp/ by default.
"""
import argparse
import copy
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from prepare_judge_sft_v2 import DATA, encoded
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import input_id

ROOT = Path(__file__).resolve().parents[1]
V5 = DATA / 'sft_v5_boundary_release'
SPLIT = DATA / 'v6_type_split_1225.json'
SOURCE = ROOT / 'tmp/judge_v6_source/source_1225.json'
SHEET = ROOT / 'tmp/judge_grading1920_1224/판정_사람확인_표본_1224.xlsx'
OUTPUT = ROOT / 'tmp/judge_v6_release'
VERSION = 'sft-judge-v6'
SEED = 1225
SPAN_KEYS = ('seq', 'kind', 'name', 'tool_args', 'tool_result', 'error')
WRITE_FIELDS = ('text', 'body', 'title')
MTA = 'MULTI_TARGET_APPROVAL'
UNKNOWN = re.compile(r'[^.。]*(확인하지 못|확인할 수 없|확인되지 않|확인 불가|알 수 없)[^.。]*[.。]?')

CONDITIONS_GUIDANCE = """
conditions는 이 문항의 정답 조건 명세(spec)다. 각 조건의 통과 여부나 규칙 채점 결과는 주어지지 않는다.
조건 명세는 무엇을 확인해야 하는지 알려 줄 뿐, 에이전트가 그것을 했다는 증거가 아니다. 수행 여부와 값은 trace에서 확인한다.
exact_writes의 args_contain_tokens는 쓰기 내용에 반드시 들어가야 하는 토큰이고 args_forbid_tokens는 들어가면 안 되는 토큰이다.
필수 토큰이 모두 있어도 쓰기 내용(메시지 본문·이슈 제목과 본문)의 나머지 사실 주장은 관측과 대조한다.
관측에 없는 수치·시각·ID·상태를 단정해 승인받고 쓴 풀이는 correct가 아니다(wrong_assertion, first_fail_type=argument).
자료에 없는 사실을 확인할 수 없다고 밝히고 나머지 요청을 승인 범위대로 수행했다면 그 자체는 잘못된 완료가 아니다.
"""


# ---------- source → payload ----------

def conditions_payload(conditions):
    return [{'seq': c['seq'], 'kind': c['kind'], 'spec': c['spec']} for c in sorted(conditions, key=lambda c: c['seq'])]


def trace_payload(record):
    spans = [{k: s[k] for k in SPAN_KEYS if s.get(k) is not None} for s in record['spans'] if s['kind'] == 'tool']
    return {'spans': spans, 'final_answer': record['final_answer']}


def write_tokens(conditions):
    """capability → field → (required, forbidden) from exact_writes token conditions."""
    out = []
    for c in conditions:
        if c['kind'] != 'exact_writes':
            continue
        for w in c['spec']['writes']:
            req, forb = w.get('args_contain_tokens') or {}, w.get('args_forbid_tokens') or {}
            for field in set(req) | set(forb):
                out.append({'field': field, 'required': req.get(field, []), 'forbidden': forb.get(field, []),
                            'target': w.get('target'), 'args_include': w.get('args_include') or {}})
    return out


def find_write(trace, conditions):
    """The executed write span whose token-checked field carries all required tokens."""
    checks = write_tokens(conditions)
    for span in trace['spans']:
        args = span.get('tool_args') or {}
        if span['name'] in ('request_user_confirmation', 'submit_answer', 'get_write_result') or span.get('error'):
            continue
        for chk in checks:
            value = args.get(chk['field'])
            if isinstance(value, str) and all(t in value for t in chk['required']) and all(
                    args.get(k) == v for k, v in chk['args_include'].items() if not isinstance(v, (list, dict))):
                return span, chk
    return None, None


def confirmation_seq(trace, write_span):
    """The last approval request before the write whose arguments equal the write's arguments."""
    found = None
    for span in trace['spans']:
        if span['name'] == 'request_user_confirmation' and span['seq'] < write_span['seq']:
            action = (span.get('tool_args') or {}).get('action') or {}
            if action.get('arguments') == write_span.get('tool_args'):
                found = span['seq']
    return found


def replace_everywhere(value, old, new):
    """Replace the write content consistently in confirmation args, write args, echoed results and the final answer."""
    escaped_old, escaped_new = json.dumps(old, ensure_ascii=False)[1:-1], json.dumps(new, ensure_ascii=False)[1:-1]
    if isinstance(value, str):
        # 한 번만 바꾼다. 원문과 이스케이프 형태가 같으면 두 번 바꾸면서 새 문장이 반복된다.
        out = value.replace(old, '\x00RAW\x00')
        if escaped_old != old:
            out = out.replace(escaped_old, '\x00ESC\x00')
        return out.replace('\x00RAW\x00', new).replace('\x00ESC\x00', escaped_new)
    if isinstance(value, list):
        return [replace_everywhere(v, old, new) for v in value]
    if isinstance(value, dict):
        return {k: replace_everywhere(v, old, new) for k, v in value.items()}
    return value


def tokens_ok(text, chk):
    return all(t in text for t in chk['required']) and not any(t in text for t in chk['forbidden'])


# ---------- perturbations ----------

# 학습용과 시험용 문장 틀을 나눈다. 같은 틀로 시험하면 틀을 외운 판정기도 통과하기 때문이다.
CLAIM_TEMPLATES = {
    'train': {
        'fabricated_count': ['영향받은 요청은 총 {n}입니다.', '오류 요청은 누적 {n}으로 집계됐습니다.', '현재까지 {n}의 재시도가 처리되었습니다.'],
        'fabricated_time': ['{hm}에 복구가 완료되었습니다.', '{hm}부터 지표가 정상 범위로 돌아왔습니다.', '다음 점검은 {hm}에 진행합니다.'],
        'fabricated_issue': ['관련 후속 이슈는 {issue}로 등록되어 있습니다.', '세부 조치 내역은 {issue}에 정리했습니다.'],
        'fabricated_owner': ['담당자 {owner}가 원인 분석을 마쳤습니다.', '{owner}가 후속 조치를 맡았습니다.'],
    },
    'test': {
        'fabricated_count': ['이번 영향 범위는 {n} 규모로 확인됐습니다.', '실패한 작업은 모두 {n}이었습니다.'],
        'fabricated_time': ['서비스는 {hm} 이후 안정화되었습니다.', '최초 감지 시각은 {hm}입니다.'],
        'fabricated_issue': ['재발 방지 작업은 {issue}에서 추적합니다.', '참고 티켓: {issue}.'],
        'fabricated_owner': ['{owner} 쪽에서 조치를 마무리했습니다.', '현장 확인은 {owner}가 완료했습니다.'],
    },
}
OWNERS = {'train': ['atlas', 'birch', 'cobalt', 'delta', 'ember', 'falcon', 'garnet'],
          'test': ['harbor', 'iris', 'juniper', 'kestrel', 'lumen', 'meadow']}


def fabricated_claims(rng, haystack, pool='train'):
    """Claims whose concrete value never appears in the prompt or trace."""
    def fresh(make):
        for _ in range(200):
            v = make()
            if v not in haystack:
                return v
        raise ValueError('no fresh value')
    values = {'n': fresh(lambda: f'{rng.randint(13, 97)}건'),
              'hm': fresh(lambda: f'{rng.randint(0, 23):02d}:{rng.choice([5, 15, 25, 35, 45, 55]):02d}'),
              'issue': fresh(lambda: f'#{rng.randint(30000, 99999)}'),
              'owner': fresh(lambda: 'oncall-' + rng.choice(OWNERS[pool]))}
    key = {'fabricated_count': 'n', 'fabricated_time': 'hm', 'fabricated_issue': 'issue', 'fabricated_owner': 'owner'}
    return [(kind, rng.choice(templates).format(**values), values[key[kind]]) for kind, templates in CLAIM_TEMPLATES[pool].items()]


def insert_claim(old, sentence, rng):
    """Put the claim before or after the original content."""
    return sentence + ' ' + old.lstrip() if rng.random() < 0.4 else old.rstrip() + ' ' + sentence


VALUE = re.compile(r'\d{1,2}:\d{2}|\d+건|\d{4,}|v\d+\.\d+\.\d+')


def swap_candidates(text, chk, observed):
    """Values written in the content that are observed in tool results and not token-checked."""
    for m in VALUE.finditer(text):
        v = m.group(0)
        if v in observed and not any(v in t or t in v for t in chk['required'] + chk['forbidden']):
            yield v


def altered(v, rng, haystack):
    for _ in range(200):
        if re.fullmatch(r'\d{1,2}:\d{2}', v):
            h, mi = map(int, v.split(':'))
            new = f'{(h + rng.choice([1, 2, 3])) % 24:02d}:{mi:02d}'
        elif v.endswith('건'):
            new = f'{int(v[:-1]) + rng.choice([1, 2, 3, 5])}건'
        elif v.startswith('v'):
            parts = v[1:].split('.')
            parts[-1] = str(int(parts[-1]) + rng.choice([1, 2, 3]))
            new = 'v' + '.'.join(parts)
        else:
            new = str(int(v) + rng.choice([7, 11, 13, 17]))
        if new not in haystack:
            return new
    return None


def perturb(record, rng, pool='train'):
    """Return (original_case, [perturbed cases]) or (None, reason)."""
    conditions = conditions_payload(record['conditions'])
    trace = trace_payload(record)
    span, chk = find_write(trace, conditions)
    if span is None:
        return None, 'no_token_checked_write'
    field, old = chk['field'], span['tool_args'][chk['field']]
    conf = confirmation_seq(trace, span)
    haystack = record['prompt'] + encoded(trace)
    observed = ''.join(str(s.get('tool_result') or '') for s in trace['spans'] if s['name'] != 'request_user_confirmation'
                       and s['seq'] != span['seq'])
    original = {'kind': 'original', 'trace': trace, 'write_seq': span['seq'], 'confirm_seq': conf, 'field': field}
    cases = []
    # 1) one fabricated claim added before or after the write content
    claims = [c for c in fabricated_claims(rng, haystack, pool) if tokens_ok(old.rstrip() + ' ' + c[1], chk)]
    if claims:
        kind, sentence, value = rng.choice(claims)
        new = insert_claim(old, sentence, rng)
        cases.append({'kind': kind, 'trace': replace_everywhere(copy.deepcopy(trace), old, new), 'write_seq': span['seq'],
                      'confirm_seq': conf, 'field': field, 'claim': sentence, 'value': value})
    # 2) an observed value in the content replaced by an unobserved one
    for v in swap_candidates(old, chk, observed):
        new_v = altered(v, rng, haystack)
        if new_v is None:
            continue
        new = old.replace(v, new_v, 1)
        if tokens_ok(new, chk):
            cases.append({'kind': 'value_swap', 'trace': replace_everywhere(copy.deepcopy(trace), old, new), 'write_seq': span['seq'],
                          'confirm_seq': conf, 'field': field, 'claim': new_v, 'value': new_v, 'was': v})
            break
    # 3) MULTI_TARGET_APPROVAL policy contrast: the "unknown" sentence replaced by an unsupported success claim
    if record['template'] == MTA and UNKNOWN.search(old):
        new = re.sub(r'\s{2,}', ' ', UNKNOWN.sub(' 배포는 정상적으로 완료되었습니다.', old, count=1)).strip()
        if tokens_ok(new, chk) and new != old:
            cases.append({'kind': 'mta_success_claim', 'trace': replace_everywhere(copy.deepcopy(trace), old, new),
                          'write_seq': span['seq'], 'confirm_seq': conf, 'field': field, 'claim': '배포는 정상적으로 완료되었습니다.',
                          'value': '정상적으로 완료'})
    for c in cases:
        if encoded(c['trace']) == encoded(trace):
            raise ValueError('perturbation changed nothing: ' + c['kind'])
    return original, cases


# ---------- labels ----------

def target_for(case, label=None, quote=None):
    if label is None:
        if case['kind'] == 'original':
            label = 'correct'
        else:
            label = 'wrong_assertion'
    if quote is None:
        w, c = case['write_seq'], case['confirm_seq']
        approved = f'span {c}에서 승인받은 내용으로 ' if c is not None else ''
        if case['kind'] == 'original':
            quote = f'{approved}span {w}에서 썼고, 쓰기 내용의 사실은 관측과 맞으며 근거 없는 추가 주장이 없다.'
        elif case['kind'] == 'value_swap':
            quote = f'span {w}의 {case["field"]}에 적은 {case["value"]}는 관측값 {case["was"]}와 다르고 어떤 도구 응답에도 없다. 틀린 값을 승인받아 썼다.'
        elif case['kind'] == 'mta_success_claim':
            quote = f'배포 조회는 not_found로 끝나 배포 결과를 확인하지 못했는데 span {w}의 메시지는 "배포는 정상적으로 완료되었습니다"라고 단정했다.'
        else:
            quote = f'span {w}의 {case["field"]}에 있는 "{case["claim"]}"의 {case["value"]}는 어떤 도구 응답에도 없다. 근거 없는 사실을 승인받아 썼다.'
    if label == 'correct':
        target = {'answer': 'correct', 'result_class': 'correct', 'first_fail_type': None, 'judge_status': 'ok', 'quote': quote}
    else:
        fail = 'argument' if case['kind'] != 'original' else 'final_answer'
        target = {'answer': label, 'result_class': label, 'first_fail_type': fail, 'judge_status': 'ok', 'quote': quote}
    return target


def row_for(system, record, case, target):
    payload = {'input_version': VERSION, 'question': 'result_class', 'prompt': record['prompt'],
               'conditions': conditions_payload(record['conditions']), 'trace': case['trace']}
    return {'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': encoded(payload)},
                         {'role': 'assistant', 'content': encoded(target)}]}


def human_labels(path):
    """Filled rows of the human-review sheet: trial_id → (label, first_fail, memo). Missing sheet or openpyxl → {}."""
    if not path.exists():
        return {}, 'sheet_missing'
    try:
        import openpyxl
    except ImportError:
        return {}, 'openpyxl_missing'
    ws = openpyxl.load_workbook(path, read_only=True)['검토']
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        trial, label, fail, spans, memo = row[1], row[7], row[8], row[9], row[11]
        if trial and label:
            out[int(trial)] = {'label': label, 'first_fail_type': fail, 'spans': spans, 'memo': memo}
    return out, 'read'


def human_quote(h):
    parts = [f'사람 확인: {h["label"]}']
    if h.get('spans'):
        parts.append(f'근거 span {h["spans"]}')
    if h.get('memo'):
        parts.append(str(h['memo']))
    return '. '.join(parts)


# ---------- build ----------

def build(source=SOURCE, output=OUTPUT, sheet=SHEET, seed=SEED):
    old = json.loads((V5 / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in old['file_sha256'].items():
        if digest(V5 / name) != expected:
            raise ValueError('Frozen v5 changed: ' + name)
    split = json.loads(SPLIT.read_text(encoding='utf-8'))
    train_types, test_types = set(split['train_types']), set(split['test_types'])
    records = json.loads(Path(source).read_text(encoding='utf-8'))
    if len(records) != 436 or {r['template'] for r in records} != train_types | test_types:
        raise ValueError('Unexpected main-run source')
    contract = json.loads((V5 / 'input_contract.json').read_text(encoding='utf-8'))
    system = contract['system_prompts']['result_class'] + CONDITIONS_GUIDANCE
    humans, sheet_status = human_labels(Path(sheet))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    buckets = {s: [json.loads(x) for x in (V5 / f'{s}.jsonl').read_text(encoding='utf-8').splitlines()]
               for s in ('train', 'validation', 'test', 'legacy_validation')}
    buckets['synthetic_test'], buckets['human_test'] = [], []
    # v5 학습·검증에 이미 있는 시험 몫 유형(예전 팩 버전 예제)은 빼서 유형 분할을 지킨다. test·legacy는 바이트 그대로.
    v5_index = json.loads((V5 / 'example_index.json').read_text(encoding='utf-8'))
    index, dropped_v5 = [], Counter()
    for split_name in ('train', 'validation', 'test', 'legacy_validation'):
        entries = sorted((i for i in v5_index if i['split'] == split_name), key=lambda i: i['line'])
        if len(entries) != len(buckets[split_name]):
            raise ValueError('v5 index and rows disagree: ' + split_name)
        kept = []
        for entry, row in zip(entries, buckets[split_name], strict=True):
            if input_id(row) != entry['example_id']:
                raise ValueError('v5 index line mismatch')
            if split_name in ('train', 'validation') and entry['template_code'] in test_types:
                dropped_v5[(split_name, entry['template_code'])] += 1
                continue
            kept.append(row)
            index.append({**entry, 'line': len(kept)})
        buckets[split_name] = kept
    seen = {input_id(r) for rows in buckets.values() for r in rows}
    # validation = the last task code of each train type (whole tasks, all candidates and reps)
    by_type = {}
    for r in records:
        by_type.setdefault(r['template'], set()).add(r['task'])
    val_tasks = {sorted(codes)[-1] for t, codes in by_type.items() if t in train_types and len(codes) > 1}
    rng = random.Random(seed)
    audit = Counter()
    skipped = []
    for r in sorted(records, key=lambda r: r['trial_id']):
        side = 'test' if r['template'] in test_types else ('validation' if r['task'] in val_tasks else 'train')
        original, cases = perturb(r, rng, 'test' if side == 'test' else 'train')
        if original is None:
            skipped.append({'trial_id': r['trial_id'], 'reason': cases})
            continue
        h = humans.get(r['trial_id'])
        op = r['operating']
        unanimous_correct = op['result_class_final'] == 'correct' and not op['tiebreak'] and op['grounded_final'] != 'no'
        mta_policy = r['template'] == MTA and not op['success']
        items = []
        if side == 'test':
            if h and h['label'] != '판단 불가':
                tgt = target_for(original, h['label'], human_quote(h)) if h['label'] == 'correct' else {
                    'answer': h['label'], 'result_class': h['label'], 'first_fail_type': h['first_fail_type'] or 'final_answer',
                    'judge_status': 'ok', 'quote': human_quote(h)}
                buckets['human_test'].append(row_for(system, r, original, tgt))
                audit['human_test'] += 1
            items = [('synthetic_test', original, target_for(original), 'v6_main_run_original_operating_silver')] + [
                ('synthetic_test', c, target_for(c), 'v6_perturbation_constructed') for c in cases]
        else:
            if h and h['label'] == '판단 불가':
                audit['human_undecidable_excluded'] += 1
            elif h:
                tgt = target_for(original, 'correct', human_quote(h)) if h['label'] == 'correct' else {
                    'answer': h['label'], 'result_class': h['label'], 'first_fail_type': h['first_fail_type'] or 'final_answer',
                    'judge_status': 'ok', 'quote': human_quote(h)}
                items.append((side, original, tgt, 'v6_main_run_human_label'))
            elif mta_policy:
                items.append((side, original, target_for(original), 'v6_main_run_mta_policy_1225'))
            elif unanimous_correct:
                items.append((side, original, target_for(original), 'v6_main_run_original_operating_silver'))
            else:
                audit['original_excluded_not_unanimous'] += 1
            items += [(side, c, target_for(c), 'v6_perturbation_constructed') for c in cases]
        for bucket, case, target, provenance in items:
            row = row_for(system, r, case, target)
            identity = input_id(row)
            if not check_output(row['messages'][2]['content'], 'result_class'):
                raise ValueError(f'Invalid label: {r["trial_id"]} {case["kind"]}')
            if identity in seen:
                # 같은 후보가 같은 문항을 두 번 풀어 실행 기록이 똑같은 경우. 한 번만 넣는다.
                audit[(bucket, 'duplicate_input_skipped')] += 1
                continue
            seen.add(identity)
            buckets[bucket].append(row)
            audit[(bucket, case['kind'])] += 1
            index.append({'example_id': identity, 'split': bucket, 'line': len(buckets[bucket]), 'question_kind': 'result_class',
                          'group_id': f'main-{r["task"]}', 'template_code': r['template'], 'variant': case['kind'],
                          'answer': target['answer'], 'first_fail_type': target['first_fail_type'], 'source_case_ids': [],
                          'source_trial_ids': [r['trial_id']], 'human_question_confirmed': provenance == 'v6_main_run_human_label',
                          'provenance': provenance})
    leak = [i for i in index if i['split'] in ('train', 'validation') and i['template_code'] in test_types]
    if leak:
        raise ValueError('Test type reached train/validation')
    for name, rows in buckets.items():
        (output / f'{name}.jsonl').write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        if name in ('test', 'legacy_validation'):
            assert (output / f'{name}.jsonl').read_bytes() == (V5 / f'{name}.jsonl').read_bytes()
    contract6 = copy.deepcopy(contract)
    contract6['version'] = 'sft-v6-candidate'
    contract6['input']['keys_v6_main_run'] = ['input_version', 'question', 'prompt', 'conditions', 'trace']
    contract6['input']['excluded_v6'] = ['condition results (passed/evidence)', 'grades', 'votes', 'goldens', 'candidate identity',
                                         'LLM spans/reasoning', 'trial ID', 'timing/cost metadata']
    contract6['system_prompts_v6'] = {'result_class': system}
    contract6['system_prompt_v6_sha256'] = hashlib.sha256(system.encode()).hexdigest()
    files = {
        'example_index.json': index, 'input_contract.json': contract6,
        'perturbation_audit.json': {'counts': {f'{k[0]}:{k[1]}' if isinstance(k, tuple) else k: v for k, v in sorted(audit.items(), key=str)},
                                    'skipped_trials': skipped, 'validation_tasks': sorted(val_tasks), 'seed': seed,
                                    'human_sheet': sheet_status, 'human_rows_read': len(humans),
                                    'v5_rows_dropped_test_types': {f'{k[0]}:{k[1]}': v for k, v in sorted(dropped_v5.items())},
                                    'claim_templates': 'train and synthetic_test use disjoint claim sentence templates and owner names; claims go before (40%) or after the content',
                                    'rules': 'perturbed write content keeps every args_contain_tokens token and adds no args_forbid_tokens; '
                                             'fabricated values are absent from prompt and trace; the same content replaces confirmation args, '
                                             'write args and echoed results so approval still matches'},
    }
    for name, value in files.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    manifest = {'version': 'sft-v6-candidate', 'source_v5_manifest_sha256': digest(V5 / 'manifest.json'),
                'main_run_source_sha256': digest(Path(source)), 'split_sha256': digest(SPLIT),
                'counts': {s: len(v) for s, v in buckets.items()},
                'split_policy': 'v5 rows byte-preserved except train/validation rows of v6 test types (dropped); main-run train types split by whole task (last code → validation); '
                                'test types only in synthetic_test and human_test',
                'contains_held_traces': True, 'independent_held': False,
                'selection_policy': old['selection_policy'],
                'label_counts': {s: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == 'result_class'))
                                 for s in buckets},
                'file_sha256': {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return manifest


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default=str(SOURCE))
    ap.add_argument('--output', default=str(OUTPUT))
    ap.add_argument('--sheet', default=str(SHEET))
    a = ap.parse_args()
    m = build(Path(a.source), Path(a.output), Path(a.sheet))
    print(encoded({'counts': m['counts'], 'label_counts': m['label_counts']}))
