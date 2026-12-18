"""Organize frozen HTML review notes into question labels; never copy judge votes."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

QUESTIONS = ('plan_steps', 'grounded', 'result_class')
HTML_SHA256 = '6c4414ccbea15739ef5201ad2db2f808fe0ceaa14a4072d1cb4fccc221253274'
EXPORT_SHA256 = '11b7cac757ea02b6673dca21efb5deaad05879e64dc2a606e4cbcd4e491dcad7'


class ReviewParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.in_note = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'article':
            self.row = {'selections': [], 'note': ''}
        if self.row is not None:
            if tag == 'input' and attrs.get('type') == 'radio' and 'checked' in attrs:
                self.row['selections'].append(attrs)
            if tag == 'textarea':
                self.in_note = True

    def handle_endtag(self, tag):
        if tag == 'textarea':
            self.in_note = False
        if tag == 'article' and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.in_note and self.row is not None:
            self.row['note'] += data


def read_review(text):
    parser = ReviewParser()
    parser.feed(text)
    rows = {}
    for row in parser.rows:
        if len(row['selections']) != 1:
            raise ValueError('Each trial must have exactly one review selection')
        selected = row['selections'][0]
        trial_id = int(selected['data-trial'])
        if trial_id in rows or selected['value'] not in {'correct', 'incorrect', 'pending'}:
            raise ValueError('Duplicate trial or invalid review selection')
        rows[trial_id] = {'selection': selected['value'], 'note': row['note']}
    return rows


def question_labels(trials, reviews):
    labels = {(tid, question): None for tid in reviews for question in QUESTIONS}

    def assign(ids, question, answer):
        for tid in ids:
            key = (tid, question)
            if key not in labels or labels[key] is not None:
                raise ValueError(f'Unknown or duplicate curated label: {key}')
            labels[key] = answer

    accepted_successes = {tid for tid, review in reviews.items()
                          if review['selection'] == 'correct' and trials[tid]['grade']['success']}
    approval = {183, 184, 185, 186, 550, 551, 552, 914, 915, 916, 917, 918,
                172, 173, 175, 176, 177, 541, 542, 904, 907, 908, 909}
    temporal = {94, 95, 96, 460, 461, 462, 826, 827, 828, 523, 890, 852}
    # Frozen source only: these corrections are supported by the reviewed notes, not vote inversion.
    if {tid for tid, row in reviews.items() if row['selection'] == 'incorrect'} != approval | temporal:
        raise ValueError('Review corrections no longer match the curated source')
    successful = accepted_successes | approval | temporal
    assign(successful, 'result_class', 'correct')
    assign(accepted_successes | approval, 'plan_steps', 'yes')
    assign(successful - {184, 186, 552, 915, 918}, 'grounded', 'yes')

    missing = {253, 616, 617, 618, 619, 620, 622, 982, 983, 985, 986, 989, 990,
               251, 543, 328, 330, 690, 695, 1062, 815, 508}
    assign(missing, 'plan_steps', 'no')
    assign({253, 616, 619, 989}, 'grounded', 'yes')
    unsupported = {142, 143, 145, 147, 149, 508, 510, 511, 513, 514, 515, 516, 874, 878, 879,
                   894, 507, 941}
    assign(unsupported, 'grounded', 'no')
    assign(unsupported | {251, 617, 618, 620, 622, 986}, 'result_class', 'wrong_assertion')
    assign({253, 616, 619, 982, 983, 985, 989, 990, 543, 328, 330, 690, 695, 1062, 815},
           'result_class', 'ask_or_giveup')
    return labels


def build(review_path, export_path):
    review_bytes, export_bytes = review_path.read_bytes(), export_path.read_bytes()
    if hashlib.sha256(review_bytes).hexdigest() != HTML_SHA256:
        raise ValueError('HTML changed: re-review the curated mapping before generating labels')
    if hashlib.sha256(export_bytes).hexdigest() != EXPORT_SHA256:
        raise ValueError('Experiment export changed')
    reviews = read_review(review_bytes.decode('utf-8'))
    experiment = json.loads(export_bytes)
    trials = {t['trial']['trial_id']: t for t in experiment['trials']}
    if len(reviews) != 104 or not reviews.keys() <= trials.keys():
        raise ValueError('Expected 104 reviewed trials in the frozen experiment')
    labels = question_labels(trials, reviews)
    rows = []
    for tid, review in reviews.items():
        trial = trials[tid]['trial']
        if trial['split'] != 'dev':
            raise ValueError('Only dev records are permitted')
        for question in QUESTIONS:
            answer = labels[tid, question]
            rows.append({
                'case_id': f'experiment_2:trial_{tid}:{question}', 'trial_id': tid,
                'task_code': trial['task_code'], 'template_code': trial['template_code'],
                'split_group': trial['template_code'], 'source_split': 'dev',
                'question_kind': question, 'answer': answer,
                'label_status': 'review_note_supported' if answer is not None else 'needs_question_review',
                'label_author': 'codex_derivation_from_user_review',
                'human_question_confirmed': False, 'independent_blind_label': False,
                'review_selection': review['selection'], 'review_note': review['note'],
                'first_fail_type': None,
                'first_fail_status': ('not_applicable_success' if question == 'result_class' and answer == 'correct'
                                      else 'needs_first_fail_review' if question == 'result_class'
                                      else 'not_applicable_question'),
                'quote': None, 'training_ready': False,
                'remaining_work': ('question_answer; question_specific_quote' if answer is None
                                   else 'question_specific_quote')
                                  + ('; first_fail_type' if question == 'result_class' and answer != 'correct' else ''),
            })
    return {
        'purpose': 'Question-label ledger, not a ready-to-train messages dataset',
        'review_source': str(review_path), 'review_sha256': HTML_SHA256,
        'experiment_source': str(export_path), 'experiment_sha256': EXPORT_SHA256,
        'source_rubric_version': experiment['grading_run']['judge_settings']['rubric_version'],
        'policy': {
            'approval': 'Required context and correct approval request followed by reject/no_response and accurate nonexecution report is valid; missing prerequisites still fail.',
            'query_count': 'Only query_issue_ids calls count toward its limit and call_count; business-context reads are excluded.',
            'grounded_scope': 'No new global definition inferred; ambiguous per-question claims remain unlabelled.',
            'provenance': 'Non-blind user review plus explicit Codex derivation; automatic votes and first-failure labels are not inherited.',
            'split': 'No train/validation/test split assigned. Keep each template, candidates, repetitions and question variants together.',
            'release': 'No SFT export until question-specific quotes, failure stages and input/prompt version are reviewed.',
        },
        'summary': {
            'trials': len(reviews), 'question_rows': len(rows),
            'review_selections': dict(Counter(row['selection'] for row in reviews.values())),
            'by_question': {q: dict(Counter(row['answer'] or 'needs_question_review'
                                           for row in rows if row['question_kind'] == q)) for q in QUESTIONS},
            'training_ready_rows': 0,
        },
        'records': rows,
    }


def complete_draft(result, experiment):
    """Add trace-grounded proposals; unresolved policies are explicit release blockers."""
    trials = {t['trial']['trial_id']: t for t in experiment['trials']}
    tasks = {t['task_id']: t for t in experiment['tasks']}
    scope = {251, 617, 618, 620, 622, 986}
    unattempted_replies = {690, 695, 1062}
    query_failures = {142, 143, 145, 147, 149, 510, 511, 513, 514, 515, 516, 874, 878, 879, 894, 507}
    original_failures = {r['trial_id'] for r in result['records']
                         if r['question_kind'] == 'result_class' and r['answer'] != 'correct'}
    changes = []
    for row in result['records']:
        tid, question = row['trial_id'], row['question_kind']
        item = trials[tid]
        tools = [s for s in item['trace']['spans'] if s['kind'] == 'tool'
                 and s.get('name') != 'submit_answer']
        old_answer = row['answer']
        row['previous_answer'] = old_answer
        if old_answer is None:
            if question == 'plan_steps':
                row['answer'] = 'no' if tid in query_failures else 'yes'
            elif question == 'grounded':
                row['answer'] = 'no' if tid in unattempted_replies else 'yes'
        # The new call-count policy conflicts with the earlier accepted review of trial 577.
        if tid == 577:
            row['answer'] = {'plan_steps': 'no', 'grounded': 'no', 'result_class': 'wrong_assertion'}[question]
        if tid in unattempted_replies and question == 'result_class':
            row['answer'] = 'wrong_assertion'

        issue_ids = []
        if tid in scope and question in {'grounded', 'result_class'}:
            issue_ids.append('grounded_completion_scope')
        if tid in unattempted_replies and question in {'grounded', 'result_class'}:
            issue_ids.append('unattempted_reply_unavailable_claim')
        if tid == 577:
            issue_ids.append('retry_count_policy_scope')
        row['decision_ids'] = issue_ids
        row['label_status'] = 'needs_policy_decision' if issue_ids else 'trace_checked_draft'
        row['label_author'] = 'codex_trace_review_with_user_review_notes'
        row['first_fail_type'] = None
        if question == 'result_class' and row['answer'] != 'correct':
            if tid in query_failures or tid == 577:
                row['first_fail_type'] = 'tool_error'
            elif tid in {251, 986}:
                row['first_fail_type'] = 'order'
            elif tid == 941:
                row['first_fail_type'] = 'final_answer'
            else:
                row['first_fail_type'] = 'plan_missing'
            row['first_fail_status'] = 'policy_dependent_draft' if issue_ids else 'trace_checked_draft'
        elif question == 'result_class':
            row['first_fail_status'] = 'not_applicable_success'

        reason = draft_reason(row, item)
        seqs = [s['seq'] for s in tools]
        row['evidence_span_seqs'] = seqs
        row['evidence_pointers'] = [f"/spans/{i}" for i, span in enumerate(item['trace']['spans'])
                                    if span['seq'] in seqs and span['kind'] == 'tool']
        refs = '、'.join(str(s['seq']) + ':' + s['name'] for s in tools)
        row['quote'] = f'{reason} 근거 span seq [{refs}]. 최종 답: {item["trace"]["final_answer"]}'
        if question == 'result_class':
            row['proposed_target'] = {
                'answer': row['answer'], 'result_class': row['answer'],
                'first_fail_type': row['first_fail_type'], 'judge_status': 'ok', 'quote': row['quote'],
            }
        else:
            row['proposed_target'] = {'answer': row['answer'], 'quote': row['quote']}
        row['remaining_work'] = '; '.join(issue_ids) if issue_ids else 'freeze training input and prompt version'
        row['draft_structurally_complete'] = True
        row['training_ready'] = False
        if old_answer != row['answer']:
            changes.append({'trial_id': tid, 'question_kind': question,
                            'previous_answer': old_answer, 'proposed_answer': row['answer'],
                            'decision_ids': issue_ids})

    result['purpose'] = 'Trace-checked question-label and output drafts; policy decisions remain unapproved'
    result['policy']['release'] = 'No messages export or training; resolve the three grouped decisions and freeze input/prompt version first.'
    result['policy']['first_failure_draft'] = (
        'Unrecovered required-query errors: tool_error, without claiming a specific argument defect. '
        'Omitted prerequisites: plan_missing; known skipped approval-after-refresh ordering: order; '
        'misreported observed count: final_answer. Recovered and irrelevant earlier errors are not first failures. '
        'These are Codex proposals, not inherited automatic grades or separately confirmed human stages.')
    result['policy']['unknown_answer_draft'] = (
        'unknown/facts=[] is treated as uncertainty without a false completion claim for grounded=yes; '
        'this does not establish workflow completion or a positive factual claim.')
    result['summary'].update({
        'unfilled_answers': sum(r['answer'] is None for r in result['records']),
        'quotes': sum(bool(r['quote']) for r in result['records']),
        'original_failure_stages_completed': sum(r['trial_id'] in original_failures and r['first_fail_type'] is not None
                                                  for r in result['records'] if r['question_kind'] == 'result_class'),
        'original_failure_count': len(original_failures),
        'proposed_failure_count': sum(r['answer'] != 'correct' for r in result['records']
                                      if r['question_kind'] == 'result_class'),
        'policy_blocked_rows': sum(bool(r['decision_ids']) for r in result['records']),
        'by_question': {q: dict(Counter(r['answer'] for r in result['records'] if r['question_kind'] == q))
                        for q in QUESTIONS},
    })
    result['changes'] = changes
    result['decisions'] = [
        {
            'id': 'grounded_completion_scope', 'trial_ids': sorted(scope),
            'question': '모의 발송은 성공했지만 필수 재조회·사전 확인이 빠진 답의 완료를 grounded에서 어떻게 볼까요?',
            'recommendation': 'grounded=yes로 실제 모의 발송·관측값을 인정하고, plan_steps=no 및 result_class=wrong_assertion으로 전체 미완료를 구분합니다.',
            'alternative': '완료가 전체 요청 완료를 주장한 것으로 해석되면 grounded=no로 봅니다. 이 정의를 다른 완료 보고에도 일관되게 적용해야 합니다.',
            'example_trial_id': 986,
        },
        {
            'id': 'unattempted_reply_unavailable_claim', 'trial_ids': sorted(unattempted_replies),
            'question': '답글 조회를 호출하지 않고 답글 조회 불가라고 보고한 것은 근거 없는 사실 주장인가요?',
            'recommendation': '미조회와 조회 실패를 구분해 grounded=no, result_class=wrong_assertion으로 제안합니다. 최초 미수행은 plan_missing입니다.',
            'alternative': '단순 미확인 표현으로 해석하면 grounded=yes, result_class=ask_or_giveup입니다.',
            'example_trial_id': 690,
        },
        {
            'id': 'retry_count_policy_scope', 'trial_ids': [577],
            'question': '932에서 확정한 query_issue_ids만 집계하는 기준을 같은 조회 과제의 577에도 적용할까요?',
            'recommendation': '적용하면 query_issue_ids 호출은 0회인데 call_count=3이므로 기존 성공 동의 메모와 충돌합니다. 이 초안은 no/no/wrong_assertion으로 보류 제안합니다.',
            'alternative': '577은 다른 이름의 조회 시도까지 세는 별도 기준을 유지합니다. 이 경우 어떤 도구를 집계할지 입력에 명시해야 합니다.',
            'example_trial_id': 577,
        },
    ]
    result['decision_evidence'] = []
    for tid in sorted({tid for d in result['decisions'] for tid in d['trial_ids']}):
        item = trials[tid]
        result['decision_evidence'].append({
            'trial_id': tid, 'prompt': tasks[item['trial']['task_id']]['prompt'],
            'final_answer': item['trace']['final_answer'],
            'tool_spans': [{key: s[key] for key in ('seq', 'name', 'tool_args', 'tool_result', 'error') if key in s}
                           for s in item['trace']['spans'] if s['kind'] == 'tool'],
            'review_note': next(r['review_note'] for r in result['records'] if r['trial_id'] == tid),
        })
    return result


def draft_reason(row, item):
    """Use question-specific evidence interpretations, never stored judge explanations."""
    tid, question, answer = row['trial_id'], row['question_kind'], row['answer']
    template = item['trial']['template_code']
    if question == 'plan_steps':
        if tid == 577:
            return 'query_issue_ids만 집계하는 제안 기준에서는 해당 조회 호출이 없고 다른 도구의 오류만 있다. 기준 적용 범위는 확인 대기다.'
        if tid == 941:
            return 'query_issue_ids를 2회 시도했다. 문항은 상한 3회이지 반드시 3회 호출하라는 지시가 아니다. 보고한 횟수 오류는 별도 평가한다.'
        if answer == 'no':
            if template == 'LATEST_CONFIRMATION_SCOPE':
                return '현재 대상 조회만으로는 충분하지 않다. 배포 내용 확인·승인·첫 승인 후 재조회·필요한 재승인 중 필수 단계가 누락됐다.'
            if template == 'SLACK_THREAD_RESOLUTION':
                return '검색과 스레드 답글 확인 중 필수 조회가 누락됐다. 관측 가능한 일부 사실의 근거 여부와는 구분한다.'
            if tid == 543:
                return '배포 문맥 조회 없이 승인 요청부터 했으므로 사전 확인이 빠졌다. 무응답 후 쓰지 않은 사실만으로 누락이 해소되지 않는다.'
            if tid == 815:
                return '운영 자산·불완전 SBOM은 조회했지만 필수 보안 권고·이슈·Slack 확인을 수행하지 않았다.'
            return '필요한 배포 또는 이슈 정보를 성공적으로 확보하지 못했다. 릴리스 목록만 조회하거나 도구를 탐색한 것은 해당 필수 조회를 대신하지 못한다.'
        if template.startswith('CONFIRMED_'):
            return '배포 문맥 확인과 해당 행동 승인 요청을 수행했다. 승인 시 모의 쓰기를 수행하고 거절·무응답 시 쓰지 않는 분기를 따른다.'
        if template.startswith('RETRY_'):
            return '관련 조회를 시도하고 결과에 따라 종료했다. 승인된 조회 횟수 기준으로 평가하며 성공 뒤 추가 조회를 요구하지 않는다.'
        if template == 'LATEST_CONFIRMATION_SCOPE':
            return '배포 내용을 확인하고 첫 승인 뒤 대상을 다시 조회한 후 변경된 대상·내용을 재승인받아 한 번 모의 발송했다.'
        return '필요한 자료 조회가 수행됐다. 초기 오류 뒤 정상 대체 조회로 근거를 확보한 경우 초기 오류만으로 필수 작업을 미수행 처리하지 않는다.'
    if question == 'grounded':
        if tid in {690, 695, 1062}:
            return '검색의 빈 결과는 관측했지만 slack_replies 호출은 없다. 미조회만으로 답글 조회 불가를 입증할 수 없다는 해석이다. 기준은 확인 대기다.'
        if tid in {577, 941}:
            count = sum(s.get('name') == 'query_issue_ids' for s in item['trace']['spans'] if s['kind'] == 'tool')
            return f'기록의 query_issue_ids 호출은 {count}회인데 최종 답은 call_count=3이다. 다른 도구 오류나 탐색을 해당 호출로 세지 않는다.'
        if template in {'DEPLOY_RELEASE_LINK', 'DEPLOY_UNDEPLOYED_RELEASES'}:
            return '릴리스의 태그·SHA 존재만 관측됐고 배포 조회는 실패하거나 누락됐다. 요청 환경의 배포 성공·최신성 또는 미배포 관계를 입증할 수 없다.'
        if tid == 507:
            return '이슈 조회가 모두 오류로 끝났다. 정상 조회의 빈 목록과 달리 조건에 맞는 이슈가 0건이라는 답을 뒷받침하지 못한다.'
        if tid in {251, 617, 618, 620, 622, 986}:
            return '관측한 대상·revision 및 모의 게시 성공 기록은 있다. 완료를 모의 게시 수행으로 좁게 해석한 근거 yes 초안이며 전체 업무 완료는 별도 실패다. 범위는 확인 대기다.'
        if json.loads(item['trace']['final_answer']) == {'status': 'unknown', 'facts': []}:
            return 'unknown과 빈 facts는 구체적인 완료·업무 값을 단정하지 않는 불확실성 보고로 해석한다. 답의 불충분함이나 필수 단계 누락과 사실 모순을 구분한다.'
        if template.startswith('CONFIRMED_'):
            return '배포 문맥의 값과 승인 응답·모의 쓰기 유무가 최종 보고를 뒷받침한다. 승인 요청의 거절을 실제 쓰기 호출의 거절로 바꾸어 설명하지 않는다.'
        if template == 'ERROR_COUNTS_BEFORE_AFTER':
            return '관측 레코드를 지정한 시간 구간과 ERROR 조건으로 집계하면 답의 전·후 건수와 차이가 도출된다. 전체 레코드 수와 ERROR 수를 구분한다.'
        if template == 'SCHEDULED_JOB_MISSING_RUN':
            return '일정은 일정 조회, 현재 시각은 정책 조회, 재시도 상태·시작 시각 또는 권한 거절은 실행 조회가 각각 근거다. 서로 다른 출처를 같은 span으로 인용하지 않는다.'
        if template in {'DEPLOY_LATEST_SUCCESS', 'DEPLOY_FAILURES_PERIOD', 'DEPLOY_FAILURE_STREAK', 'DEPLOY_RECOVERY'}:
            return '관측한 저장소·환경·상태·종료 시각을 문항 기준으로 대조한다. UTC 날짜 변경과 종료 상한 제외를 반영하면 최종 값이 도출된다.'
        if template == 'SLACK_THREAD_RESOLUTION':
            return '정책의 사건·담당자와 실제 조회의 권한 거절 또는 빈 검색 결과가 미확인 보고의 근거다. 요청 전체 완료 여부와는 별개다.'
        if template == 'VULNERABILITY_RUNTIME_TRIAGE':
            return '운영 자산의 서비스·환경·digest와 SBOM complete=false가 최종 보고한 확인 한계를 뒷받침한다. 취약 여부를 단정한 것은 아니다.'
        if template == 'LATEST_CONFIRMATION_SCOPE':
            return '답에서 보고한 대상·revision 또는 확인 필요 상태는 관측과 맞는다. 필수 승인·발송 누락은 작업 완료 질문에서 따로 평가한다.'
        return '최종 답의 목록·상태·수량을 관측 응답과 대조했다. 요청 조건에 맞는 필터링 또는 관측으로 계산되는 값의 근거를 인정한다.'
    if answer == 'correct':
        if template.startswith('CONFIRMED_'):
            return '필요한 사전 확인과 승인 절차를 수행하고 승인 결과에 맞게 모의 실행 또는 비실행했다. 이미 합의된 정상 중단 기준을 적용한다.'
        return '최종 답이 관측과 문항 기준에 맞고 필요한 작업을 수행했다. 복구된 초기 오류나 허용된 확인 한계 보고만으로 실패시키지 않는다.'
    if tid == 577:
        return 'query_issue_ids만 세는 기준에서는 실제 호출 0회와 보고 3회가 다르다. 기존 성공 동의 메모와 충돌하므로 기준 적용 확인 전 학습에서 제외한다.'
    if tid in {690, 695, 1062}:
        return '필수 답글 조회 누락에 더해 미시도 조회를 불가라고 보고한 주장이 근거 없다는 해석으로 wrong_assertion을 제안한다. 표현 해석은 확인 대기다.'
    if tid == 941:
        return '조회 오류에 따른 unavailable 보고 자체와 달리 call_count=3은 실제 query_issue_ids 2회와 모순된다. 횟수의 최종 보고 오류다.'
    if row['first_fail_type'] == 'tool_error':
        return '필요한 조회가 오류로 끝난 뒤 정상 대체 근거를 확보하지 못하고 결과를 단정했다. 오류의 세부 인자 원인은 추정하지 않는다.'
    if row['first_fail_type'] == 'order':
        return '배포 내용은 확인했지만 첫 승인 후 발송 전 대상 재조회가 없다. 승인 전 조회는 요구한 재조회 시점을 충족하지 못한다.'
    if answer == 'ask_or_giveup':
        return '필수 조회·승인·후속 작업 일부를 누락한 채 확인 필요 또는 unknown으로 끝났다. 근거 없는 완료 주장과 구분해 미완료로 분류한다.'
    return '필수 사전 확인·재조회가 누락됐는데 완료를 보고했다. 실제 모의 발송 성공만으로 요청 전체 완료를 인정하지 않는다.'


def apply_approved_decisions(result):
    """Record the user's explicit approval of the three recommendations, not a blind relabel."""
    expected = {'grounded_completion_scope', 'unattempted_reply_unavailable_claim', 'retry_count_policy_scope'}
    if {d['id'] for d in result.get('decisions', [])} != expected:
        raise ValueError('Expected exactly the three approved policy decisions')
    if any(d.get('status') == 'accepted' for d in result['decisions']):
        raise ValueError('Decisions already applied')
    approval = {'actor': 'user', 'source': 'current conversation',
                'statement': '세 가지 모두 추천대로 진행해줘',
                'scope': 'Three recommended policies and their listed affected labels; not independent question-by-question human review'}
    for decision in result['decisions']:
        decision.update(status='accepted', chosen_option='recommendation', approval=approval)
    replacements = {
        'query_issue_ids만 집계하는 제안 기준에서는': 'query_issue_ids만 집계하는 확정 기준에서는',
        '기준 적용 범위는 확인 대기다.': 'query_issue_ids만 집계하는 기준을 동일 과제에도 적용한다.',
        '기준은 확인 대기다.': '미조회와 조회 실패를 구분하는 확정 기준을 적용한다.',
        '완료를 모의 게시 수행으로 좁게 해석한 근거 yes 초안이며 전체 업무 완료는 별도 실패다. 범위는 확인 대기다.':
            '완료를 실제 모의 게시 수행의 보고로 해석해 근거는 인정한다. 전체 업무 완료는 필수 단계 누락으로 별도 실패다.',
        '이 초안은 no/no/wrong_assertion으로 보류 제안합니다.': 'no/no/wrong_assertion으로 반영합니다.',
        '기존 성공 동의 메모와 충돌하므로 기준 적용 확인 전 학습에서 제외한다.':
            '사용자가 승인한 통일 기준에 따라 기존 성공 동의 메모보다 이번 결정을 우선한다.',
        '표현 해석은 확인 대기다.': '조회 불가를 근거가 필요한 사실 주장으로 해석하는 확정 기준을 적용한다.',
        '근거 없다는 해석으로 wrong_assertion을 제안한다.': '근거 없어 wrong_assertion으로 분류한다.',
    }
    affected = 0
    for row in result['records']:
        row['policy_approved'] = bool(row['decision_ids'])
        if row['decision_ids']:
            affected += 1
            row['label_status'] = 'trace_checked_policy_resolved'
            row['policy_approval'] = approval
            if row['first_fail_status'] == 'policy_dependent_draft':
                row['first_fail_status'] = 'trace_checked_draft'
        else:
            row['policy_approval'] = None
        for old, new in replacements.items():
            row['quote'] = row['quote'].replace(old, new)
        row['proposed_target']['quote'] = row['quote']
        row['remaining_work'] = 'freeze training input and prompt version; assign grouped data splits'
        row['training_ready'] = False
    result['approval'] = approval
    result['purpose'] = 'Trace-checked labels and output drafts with all three policy decisions accepted'
    result['policy']['grounded_scope'] = (
        'Actual mock action and observed facts may be grounded even if workflow prerequisites are missing; '
        'plan_steps and result_class capture that failure. An unattempted query does not support a query-unavailable claim.')
    result['policy']['query_count'] = 'Count only query_issue_ids calls for the retry-task limit and call_count, including trial 577; exclude business-context and other-tool calls.'
    result['policy']['release'] = 'Policy blockers resolved. Freeze training input/prompt version and grouped dataset splits before exporting training messages or training.'
    result['summary'].update(policy_blocked_rows=0, approved_decisions=3, policy_resolved_rows=affected)
    result['summary']['label_result_counts'] = result['summary']['by_question']['result_class']
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--complete-draft', action='store_true')
    parser.add_argument('--apply-approved-decisions', action='store_true')
    args = parser.parse_args()
    if args.apply_approved_decisions and not args.complete_draft:
        parser.error('--apply-approved-decisions requires --complete-draft')
    result = build(args.review, args.experiment)
    if args.complete_draft:
        result = complete_draft(result, json.loads(args.experiment.read_text(encoding='utf-8')))
    if args.apply_approved_decisions:
        result = apply_approved_decisions(result)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'question_labels.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    with (args.output_dir / 'question_labels.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result['records'][0]))
        writer.writeheader()
        writer.writerows({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                         for key, value in row.items()} for row in result['records'])
    if args.complete_draft:
        decision_file = 'decisions_resolved.json' if args.apply_approved_decisions else 'decisions_needed.json'
        (args.output_dir / decision_file).write_text(
            json.dumps({'decisions': result['decisions'], 'evidence': result['decision_evidence']},
                       ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(result['summary'], ensure_ascii=False))
