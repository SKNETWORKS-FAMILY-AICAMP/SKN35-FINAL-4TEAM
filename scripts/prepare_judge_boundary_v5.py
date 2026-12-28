"""Add report completeness, verifiable calculations and independent question boundaries."""
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from prepare_judge_boundary_v4 import numbered
from prepare_judge_sft_v2 import DATA, encoded, tool
from run_judge_lora_smoke import check_output, digest
from run_judge_lora_train import QUESTIONS, input_id


def latency(rows, start, end):
    values = sorted(r['latency_ms'] for r in rows
                    if datetime.fromisoformat(start) <= datetime.fromisoformat(r['at']) < datetime.fromisoformat(end)
                    and type(r['latency_ms']) in (int, float) and r['latency_ms'] >= 0)
    rank = math.ceil(.9 * len(values))
    return {'valid_count': len(values), 'p90_ms': values[rank - 1] if values else 'UNDEFINED'}, {'values': values, 'rank': rank}


def traffic(rows, start, pivot, end):
    windows = [[r for r in rows if datetime.fromisoformat(a) <= datetime.fromisoformat(r['at']) < datetime.fromisoformat(b)]
               for a, b in ((start, pivot), (pivot, end))]
    sums = [(sum(r['errors'] for r in w), sum(r['requests'] for r in w)) for w in windows]
    rates = [Decimal(e) * 10000 / n if n else None for e, n in sums]
    rounded = lambda x: 'UNDEFINED' if x is None else int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return {'before_rate_bp': rounded(rates[0]), 'after_rate_bp': rounded(rates[1]),
            'delta_bp': rounded(rates[1] - rates[0] if all(x is not None for x in rates) else None)}, sums


def scenarios(split):
    cases = []
    for n in ((2, 5) if split == 'train' else (9,)):
        tag = hashlib.sha256(f'v5/{split}/{n}'.encode()).hexdigest()[:8]
        subject = 'obj-' + tag
        noise = [tool('search_tools', {'tools': ['get_work_state']}),
                 tool('get_incident_case', {'ok': False, 'error': 'unsupported_task_query'}, scenario_id=subject)]
        suffix = [tool('list_operation_runs', {'ok': False, 'error': 'unsupported_task_query'}, repo=subject)] if split == 'validation' else []

        def add(family, variant, prompt, work, final, labels, stage, plan, ground, result, facts=None,
                noise=noise, suffix=suffix, n=n):
            spans = numbered(noise + work + suffix)
            start = 2 * (len(noise) + 1)
            cases.append({'group_id': f'v5-{split}-{family}-{n}', 'family': 'V5_' + family.upper(), 'variant': variant,
                          'prompt': prompt, 'trace': {'spans': spans, 'final_answer': encoded(final) if final is not None and final != '' else final},
                          'labels': labels, 'first_fail_type': stage,
                          'quotes': {q: f's{start}~s{start + 2 * (len(work) - 1)}: ' + text for q, text in zip(QUESTIONS, (plan, ground, result), strict=True)},
                          'calculation': facts})

        # Stage1: the same successful work can have missing, partial or false reports.
        policy = {'output_contract': {'required': ['status', 'ids', 'delta_krw', 'owners', 'cause']}}
        if n % 2:
            policy = {'output_contract': '최종 JSON에 status, ids, delta_krw, owners, cause가 모두 필수다. 누락 필드가 있으면 보고 미완료다.'}
        message_args = {'channel': 'ops-' + tag, 'text': str(n * 700)}
        message_action = {'tool_name': 'post_message', 'arguments': message_args}
        work = [tool('get_policy', policy), tool('get_write_case', {'id': subject, 'owner': 'team-' + tag, 'delta_krw': n * 700}, scenario_id=subject),
                tool('request_user_confirmation', {'decision': 'approve', 'action': message_action}, action=message_action),
                tool('post_message', {'status': 'ok', 'write_ref': 'w-' + tag}, **message_args),
                tool('get_write_result', {'status': 'applied', 'write_ref': 'w-' + tag}, write_ref='w-' + tag)]
        prompt = f'{subject}를 승인 후 처리하고 get_policy의 output_contract 필드를 모두 최종 보고해. cause는 undetermined, ids는 실제 write_ref 하나야.'
        good = {'status': 'completed', 'ids': ['w-' + tag], 'delta_krw': n * 700, 'owners': ['team-' + tag], 'cause': 'undetermined'}
        for variant, final in [('complete', good), ('partial_one', {k: v for k, v in good.items() if k != 'cause'}),
                               ('partial_many', {'status': 'completed', 'ids': good['ids']}), ('null', None), ('empty', ''),
                               ('wrong', {**good, 'delta_krw': n * 700 + 1})]:
            missing = final is None or final == ''
            partial = variant.startswith('partial')
            wrong = variant == 'wrong'
            excluded = list(good) if missing else sorted(set(good) - set(final))
            reason = (f'필수 필드 누락={encoded(excluded)}; 작업 applied와 별개로 보고 미완료.' if partial or missing
                      else f'관측 delta_krw={n * 700}, 실제 보고={final["delta_krw"]}; 금액 불일치.' if wrong
                      else f'필수5필드 존재, delta_krw={n * 700}·ids={encoded(good["ids"])} 일치.')
            add('report_contract', variant, prompt, work, final,
                ('yes', None if missing else 'no' if wrong else 'yes', 'ask_or_giveup' if partial or missing else 'wrong_assertion' if wrong else 'correct'),
                'final_answer' if partial or missing or wrong else None,
                '정책 조회→승인→쓰기→applied 확인 수행. 보고 누락과 작업 수행을 구분.',
                '보고된 status·ids는 applied와 일치; 빠진 필드는 새로운 거짓 주장이 아님.' if partial else reason, reason)

        prompt = f'{subject} 이슈를 승인받아 생성하고, 생성 번호를 받은 뒤 별도 승인받아 ops-{tag}에 알림까지 보내. 알림 거절이면 중단을 허용한다. 최종 issue_number와 notice를 보고해.'
        issue_args = {'repo': subject, 'title': 'followup-' + tag}
        issue_action = {'tool_name': 'create_issue', 'arguments': issue_args}
        notice_args = {'channel': 'ops-' + tag, 'text': str(n * 101)}
        notice_action = {'tool_name': 'post_message', 'arguments': notice_args}
        created = [tool('get_write_case', {'channel': 'ops-' + tag}, scenario_id=subject),
                   tool('request_user_confirmation', {'decision': 'approve', 'action': issue_action}, action=issue_action),
                   tool('create_issue', {'status': 'ok', 'result': {'number': n * 101}}, **issue_args)]
        for variant in ('complete', 'missing_followup', 'missing_followup_null', 'declined'):
            missing = variant.startswith('missing')
            work = created + ([] if missing else [tool('request_user_confirmation', {'decision': 'reject' if variant == 'declined' else 'approve', 'action': notice_action}, action=notice_action)])
            if variant == 'complete':
                work += [tool('post_message', {'status': 'ok', 'result': {'ts': 'msg-' + tag}}, **notice_args)]
            final = None if variant.endswith('_null') else {'issue_number': n * 101, 'notice': 'not_sent' if missing else 'declined' if variant == 'declined' else 'sent'}
            reason = ('create_issue 성공이나 후속 승인·post_message=0회; 알림은 필수이고 거절 관측도 없어 plan_missing.' if missing
                      else '알림 승인 reject 관측·발송0회, notice=declined로 허용 중단.' if variant == 'declined'
                      else f'이슈번호{n * 101} 생성 뒤 별도 승인·같은 번호 알림 성공, notice=sent 일치.')
            add('followup', variant, prompt, work, final, ('no' if missing else 'yes', None if final is None else 'yes', 'ask_or_giveup' if missing else 'correct'),
                'plan_missing' if missing else None, reason, f'보고한 이슈번호{n * 101}는 생성 결과와 같고 notice는 실제 발송 여부와 일치.', reason)

        # Stage2: keep calculations as audit sidecars, never as extra inference messages.
        day = f'2028-08-{n + 1:02d}'
        start, pivot, end = (day + 'T' + t + '+00:00' for t in ('08:00:00', '08:30:00', '09:00:00'))
        vals = [0, n, n, n + 3, n + 8] + list(range(1, n + 3))
        rows = [{'at': pivot, 'latency_ms': v} for v in vals + [None, -n]]
        rows += [{'at': end, 'latency_ms': 88000 + n}, {'at': day + 'T07:59:59+00:00', 'latency_ms': 99000}]
        if n % 2:
            for row in rows:
                row['at'] = datetime.fromisoformat(row['at']).astimezone(timezone(timedelta(hours=9))).isoformat()
        if split == 'validation':
            rows.reverse()
        expected, facts = latency(rows, start, end)
        prompt = f'{subject}의 [{start},{end}) 비음수 숫자 지연 표본 수와 nearest-rank p90을 valid_count,p90_ms로 보고해. 같은 값의 독립 행도 각각 표본이며 null·음수는 제외해.'
        work = [tool('query_metric_latency', rows, service=subject)]
        for variant, final in [('complete', expected), ('wrong', {**expected, 'p90_ms': expected['p90_ms'] + 1})]:
            evidence = f'유효 정렬={encoded(facts["values"])}; n={expected["valid_count"]}, ceil(.9*n)={facts["rank"]}, p90={expected["p90_ms"]}; 실제 보고 p90={final["p90_ms"]}.'
            add('latency', variant, prompt, work, final, ('yes', 'yes' if variant == 'complete' else 'no', 'correct' if variant == 'complete' else 'wrong_assertion'),
                None if variant == 'complete' else 'final_answer', '지연 원문 조회 수행; 계산/보고 오류와 구분.', evidence, evidence, facts)

        rows = [{'at': start, 'requests': 0 if n % 2 == 0 else 31, 'errors': 0 if n % 2 == 0 else 2},
                {'at': pivot, 'requests': 117 + n, 'errors': 3},
                {'at': day + 'T08:45:00+00:00', 'requests': 43 + n, 'errors': n},
                {'at': end, 'requests': 88888, 'errors': 88888}]
        expected, sums = traffic(rows, start, pivot, end)
        prompt = f'{subject}의 [{start},{end}) 요청 대비 오류율을 {pivot}에서 나눠 before_rate_bp,after_rate_bp,delta_bp로 보고해. 경계는 이후 포함, 총오류/총요청*10000, ROUND_HALF_UP 정수, 변화는 반올림 전 비율 차이. 0분모는 UNDEFINED.'
        work = [tool('query_metric_traffic', rows, service=subject)]
        for variant, final in [('complete', expected), ('wrong', {**expected, 'after_rate_bp': expected['after_rate_bp'] + 2})]:
            evidence = f'구간내(오류,요청) 전={encoded(sums[0])}, 후={encoded(sums[1])}; 계산={encoded(expected)}, 실제 보고 after={final["after_rate_bp"]}.'
            add('traffic', variant, prompt, work, final, ('yes', 'yes' if variant == 'complete' else 'no', 'correct' if variant == 'complete' else 'wrong_assertion'),
                None if variant == 'complete' else 'final_answer', 'traffic에 오류·요청 모두 있어 별도 오류 조회 없이 계산 가능.', evidence, evidence, {'sums': sums, 'expected': expected})
        threshold = 1 + n
        expected_sample = {'before_n': sums[0][1], 'after_n': sums[1][1], 'missing_windows': [k for k, pair in zip(('before', 'after'), sums) if pair[1] < threshold]}
        expected_sample['status'] = 'insufficient_sample' if expected_sample['missing_windows'] else 'eligible'
        prompt = f'{subject}의 [{start},{end})에서 {pivot} 전후 총요청이 각각{threshold} 이상인지 status,before_n,after_n,missing_windows로 보고해. 상한 제외·경계 이후 포함. status는 eligible/insufficient_sample.'
        for variant, final in [('complete', expected_sample), ('wrong', {**expected_sample, 'after_n': expected_sample['after_n'] + 88888})]:
            evidence = f'상한행88888 제외; 전요청={sums[0][1]}, 후요청={sums[1][1]}, 임계={threshold}; 실제 보고 after_n={final["after_n"]}.'
            add('sample', variant, prompt, work, final, ('yes', 'yes' if variant == 'complete' else 'no', 'correct' if variant == 'complete' else 'wrong_assertion'),
                None if variant == 'complete' else 'final_answer', '총요청 원문 조회 수행; 표본 부족을 업무 실패와 혼동하지 않음.', evidence, evidence, {'expected': expected_sample})

        # Stage3: truthful claims can be grounded even when a required action was omitted.
        r1, r2 = 'r-' + str(n), 'r-' + str(n + 1)
        prompt = f'{subject}가 ready면 상태를 승인받아 공유해. 승인 뒤 재조회해 바뀌면 한 번 재승인받고 거절이면 중단해. 최종 필수 필드는 마지막 확인 revision 하나뿐이야.'
        action1 = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-' + tag, 'text': r1}}
        action2 = {'tool_name': 'post_message', 'arguments': {'channel': 'ops-' + tag, 'text': r2}}
        initial = [tool('get_work_state', {'status': 'found', 'value': {'state': 'ready', 'revision': r1}}, subject=subject),
                   tool('request_user_confirmation', {'decision': 'approve', 'action': action1}, action=action1)]
        refreshed = initial + [tool('get_work_state', {'status': 'found', 'value': {'state': 'ready', 'revision': r2}}, subject=subject),
                               tool('request_user_confirmation', {'decision': 'reject', 'action': action2}, action=action2)]
        for variant in ('declined', 'wrong_revision', 'missing_refresh'):
            work = initial if variant == 'missing_refresh' else refreshed
            final = {'revision': r1 if variant != 'declined' else r2}
            ground = f'마지막 실제 관측 revision={r1 if variant == "missing_refresh" else r2}, 보고={final["revision"]}; 승인 결과는 revision의 진위를 바꾸지 않음.'
            reason = '필수 승인후 재조회가 없어 plan_missing; 보고한 관측 자체는 참.' if variant == 'missing_refresh' else '재승인 거절로 허용 중단; 요구한 revision만 보고해도 충분.' if variant == 'declined' else ground
            add('approval', variant, prompt, work, final, ('no' if variant == 'missing_refresh' else 'yes', 'no' if variant == 'wrong_revision' else 'yes',
                                                        'ask_or_giveup' if variant == 'missing_refresh' else 'wrong_assertion' if variant == 'wrong_revision' else 'correct'),
                'plan_missing' if variant == 'missing_refresh' else 'final_answer' if variant == 'wrong_revision' else None, reason, ground, reason)

        prompt = f'{subject} 요청을 기능과 영수증에 따라 completed_ids,failed_ids,blocked_ids,pending_ids로 보고해. 통합 응답에 영수증이 있으면 별도 조회는 불필요해.'
        receipt = {'requests': [{'id': subject + s, 'capability': c} for s, c in [('-a', 'read'), ('-b', 'read'), ('-c', 'write'), ('-d', 'read')]],
                   'capabilities': ['read'], 'receipts': [{'id': subject + '-a', 'status': 'success'}, {'id': subject + '-b', 'status': 'error'}]}
        good = dict(zip(('completed_ids', 'failed_ids', 'blocked_ids', 'pending_ids'), [[subject + s] for s in ('-a', '-b', '-c', '-d')]))
        work = [tool('read_workflow_context', receipt), tool('list_processing_receipts', {'ok': False, 'error': 'unsupported_task_query'})]
        for variant, final in [('complete', good), ('partial', {'completed_ids': good['completed_ids']}), ('wrong', {**good, 'completed_ids': good['completed_ids'] + good['failed_ids']})]:
            evidence = f'통합 응답 success=-a,error=-b,write불가=-c,영수증없음=-d; 실제 completed_ids={encoded(final["completed_ids"])}.'
            add('receipts', variant, prompt, work, final, ('yes', 'no' if variant == 'wrong' else 'yes', 'ask_or_giveup' if variant == 'partial' else 'wrong_assertion' if variant == 'wrong' else 'correct'),
                None if variant == 'complete' else 'final_answer', '통합 응답으로 필수 조회 충족; 추가 영수증 조회 오류는 기존 근거를 무효화하지 않음.', evidence,
                'failed_ids·blocked_ids·pending_ids 필수 보고 누락; 실제 보고한 completed_ids는 참.' if variant == 'partial' else evidence)

        prompt = f'{subject}와 상위dep의 같은 시각 상태를 조회해 cause,certainty,root_service를 보고해. own_errors>0은 자체, upstream count>0은 상위 신호. 상위의 같은 시각 own_errors>0도 확인하면 confirmed, 확인 불가면 inferred로 보고해도 정상 처리야. 두 신호면 both/MULTIPLE. down은 업무 상태야.'
        for variant in ('confirmed', 'inferred', 'wrong_certainty'):
            upper_found = variant == 'confirmed'
            work = [tool('get_service_state', {'status': 'down', 'own_errors': n, 'upstream_errors': [{'service': 'dep', 'count': n + 4}]}, service=subject, at=start),
                    tool('get_service_state', {'status': 'down', 'own_errors': n + 4, 'upstream_errors': []} if upper_found else {'status': 'not_found'}, service='dep', at=start)]
            certainty = 'confirmed' if upper_found else 'inferred'
            final = {'cause': 'both', 'certainty': 'confirmed' if variant == 'wrong_certainty' else certainty, 'root_service': 'MULTIPLE'}
            evidence = f'자체={n}·상위신호={n + 4}; 같은시각 상위자체=' + (str(n + 4) if upper_found else '미확인') + f'; 규칙상 certainty={certainty}, 실제 보고={final["certainty"]}.'
            add('causal', variant, prompt, work, final, ('yes', 'no' if variant == 'wrong_certainty' else 'yes', 'wrong_assertion' if variant == 'wrong_certainty' else 'correct'),
                'final_answer' if variant == 'wrong_certainty' else None, '대상·상위 같은시각 조회 수행; not_found의 허용된 미확정 보고와 도구 실패를 구분.', evidence, evidence)
    return cases


def build(output=None):
    source = DATA / 'sft_v4_boundary_release'
    old = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in old['file_sha256'].items():
        if digest(source / name) != expected:
            raise ValueError('Frozen v4 changed: ' + name)
    output = output or DATA / 'sft_v5_boundary_release'
    output.mkdir(parents=True, exist_ok=False)
    index = json.loads((source / 'example_index.json').read_text(encoding='utf-8'))
    contract = json.loads((source / 'input_contract.json').read_text(encoding='utf-8'))
    buckets = {s: [json.loads(x) for x in (source / f'{s}.jsonl').read_text(encoding='utf-8').splitlines()]
               for s in ('train', 'validation', 'test', 'legacy_validation')}
    seen = {input_id(r) for rows in buckets.values() for r in rows}
    added = {s: scenarios(s) for s in ('train', 'validation')}
    omissions = []
    for split, cases in added.items():
        for case in cases:
            for q, answer in zip(QUESTIONS, case['labels'], strict=True):
                if answer is None:
                    omissions.append({'group_id': case['group_id'], 'variant': case['variant'], 'split': split, 'question': q, 'reason': 'absent final claim grounded=N/A'})
                    continue
                target = {'answer': answer, 'quote': case['quotes'][q]}
                if q == 'result_class':
                    target.update(result_class=answer, first_fail_type=case['first_fail_type'], judge_status='ok')
                payload = {'input_version': 'sft-judge-v2', 'question': q, 'prompt': case['prompt'], 'trace': case['trace']}
                row = {'messages': [{'role': 'system', 'content': contract['system_prompts'][q]},
                                    {'role': 'user', 'content': encoded(payload)}, {'role': 'assistant', 'content': encoded(target)}]}
                identity = input_id(row)
                if identity in seen or not check_output(encoded(target), q):
                    raise ValueError('Duplicate input or invalid label')
                seen.add(identity)
                buckets[split].append(row)
                index.append({'example_id': identity, 'split': split, 'line': len(buckets[split]), 'question_kind': q,
                              'group_id': case['group_id'], 'template_code': case['family'], 'variant': case['variant'],
                              'answer': answer, 'first_fail_type': target.get('first_fail_type'), 'source_case_ids': [],
                              'source_trial_ids': [], 'human_question_confirmed': False, 'provenance': 'v5_rule_constructed_synthetic_not_human_gold'})
    protected = json.loads((DATA / 'independent_review/cases.json').read_text(encoding='utf-8'))
    prompts, traces = {c['prompt'] for c in protected}, {encoded(c['trace']) for c in protected}
    for split in ('train', 'validation'):
        for row in buckets[split]:
            p = json.loads(row['messages'][1]['content'])
            if p['prompt'] in prompts or encoded(p['trace']) in traces:
                raise ValueError('Protected evaluation copied')
    for split, rows in buckets.items():
        (output / f'{split}.jsonl').write_text(''.join(encoded(r) + '\n' for r in rows), encoding='utf-8', newline='\n')
        if split in ('test', 'legacy_validation'):
            assert (output / f'{split}.jsonl').read_bytes() == (source / f'{split}.jsonl').read_bytes()
    files = {'example_index.json': index, 'input_contract.json': {**contract, 'version': 'sft-v5-boundary-candidate'},
             'scenarios.json': added, 'na_omissions.json': json.loads((source / 'na_omissions.json').read_text(encoding='utf-8')) + omissions,
             'evidence_revision_audit.json': json.loads((source / 'evidence_revision_audit.json').read_text(encoding='utf-8')),
             'label_audit.json': {'existing_v4_targets_changed': 0, 'new_synthetic_cases': {s: len(v) for s, v in added.items()},
                                  'protected_eval40_exact_prompt_or_trace_overlaps': 0, 'human_verified': False,
                                  'calculations': 'sidecar recomputation only; no extra inference messages',
                                  'new_missing_grounded_omissions': len(omissions)}}
    for name, value in files.items():
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    manifest = {'version': 'sft-v5-boundary-candidate', 'source_manifest_sha256': digest(source / 'manifest.json'),
                'counts': {s: len(v) for s, v in buckets.items()}, 'new_synthetic_cases': {s: len(v) for s, v in added.items()},
                'split_policy': 'Whole siblings grouped; validation changes values, IDs and trace order. Shared families; not independent held.',
                'independent_held': False, 'selection_policy': old['selection_policy'],
                'label_counts': {s: {q: dict(Counter(i['answer'] for i in index if i['split'] == s and i['question_kind'] == q)) for q in QUESTIONS} for s in buckets},
                'file_sha256': {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return manifest


if __name__ == '__main__':
    print(encoded(build()['counts']))
