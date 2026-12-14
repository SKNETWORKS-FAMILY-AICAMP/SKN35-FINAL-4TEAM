"""Checks for review selection semantics and conservative question-label extraction."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/prepare_judge_sft_labels.py'
SPEC = importlib.util.spec_from_file_location('prepare_judge_sft_labels', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_review_parser_preserves_choice_and_note():
    rows = module.read_review('<article><input type="radio" data-trial="550" '
                              'value="incorrect" checked><textarea>plan_steps=yes &amp; correct</textarea></article>')
    assert rows == {550: {'selection': 'incorrect', 'note': 'plan_steps=yes & correct'}}


def test_duplicate_and_multiple_choices_rejected():
    article = '<article><input type="radio" data-trial="1" value="correct" checked></article>'
    with pytest.raises(ValueError, match='Duplicate'):
        module.read_review(article + article)
    with pytest.raises(ValueError, match='exactly one'):
        module.read_review('<article></article>')


def test_frozen_mapping_does_not_invert_failure_or_copy_unknown_axes():
    approval = {183, 184, 185, 186, 550, 551, 552, 914, 915, 916, 917, 918,
                172, 173, 175, 176, 177, 541, 542, 904, 907, 908, 909}
    temporal = {94, 95, 96, 460, 461, 462, 826, 827, 828, 523, 890, 852}
    other = {253, 616, 617, 618, 619, 620, 622, 982, 983, 985, 986, 989, 990,
             251, 543, 328, 330, 690, 695, 1062, 815, 508, 142, 143, 145, 147, 149,
             510, 511, 513, 514, 515, 516, 874, 878, 879, 894, 507, 941, 932}
    reviews = {tid: {'selection': 'incorrect' if tid in approval | temporal else 'correct'}
               for tid in approval | temporal | other}
    trials = {tid: {'grade': {'success': tid == 932}} for tid in reviews}
    labels = module.question_labels(trials, reviews)
    assert labels[550, 'result_class'] == 'correct'
    assert labels[543, 'result_class'] == 'ask_or_giveup'
    assert labels[983, 'result_class'] == 'ask_or_giveup'
    assert labels[852, 'result_class'] == 'correct'
    assert labels[932, 'plan_steps'] == 'yes'
    assert labels[142, 'grounded'] == 'no'
    assert labels[142, 'plan_steps'] is None
    assert labels[184, 'grounded'] is None


def test_completed_draft_keeps_policy_conflicts_blocked_and_ignores_votes():
    trials = []
    rows = []
    for tid, template, answer, names in [
        (577, 'RETRY_EXHAUSTED_READ', 'correct', ['get_policy', 'lookup_workflow_items', 'list_issues']),
        (690, 'SLACK_THREAD_RESOLUTION', 'ask_or_giveup', ['get_policy', 'slack_search']),
        (986, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (941, 'RETRY_EXHAUSTED_READ', 'wrong_assertion', ['query_issue_ids', 'query_issue_ids']),
        (251, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (617, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (618, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (620, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (622, 'LATEST_CONFIRMATION_SCOPE', 'wrong_assertion', ['get_work_state', 'request_user_confirmation', 'post_message']),
        (695, 'SLACK_THREAD_RESOLUTION', 'ask_or_giveup', ['get_policy', 'slack_search']),
        (1062, 'SLACK_THREAD_RESOLUTION', 'ask_or_giveup', ['get_policy', 'slack_search']),
    ]:
        trials.append({'trial': {'trial_id': tid, 'task_id': tid, 'template_code': template},
                       'trace': {'final_answer': '{"status":"unknown","facts":[]}',
                                 'spans': [{'seq': i, 'kind': 'tool', 'name': name, 'tool_result': '{}'}
                                           for i, name in enumerate(names, 1)]},
                       'llm_votes': [{'answer': 'do_not_inherit'}]})
        for question in module.QUESTIONS:
            rows.append({'trial_id': tid, 'question_kind': question,
                         'answer': answer if question == 'result_class' else None,
                         'review_note': 'source note', 'first_fail_status': 'not_applicable_question'})
    result = module.complete_draft({'records': rows, 'policy': {}, 'summary': {}},
                                   {'trials': trials, 'tasks': [{'task_id': t['trial']['task_id'], 'prompt': 'prompt'}
                                                              for t in trials]})
    keyed = {(r['trial_id'], r['question_kind']): r for r in result['records']}
    assert keyed[577, 'result_class']['answer'] == 'wrong_assertion'
    assert keyed[577, 'result_class']['decision_ids'] == ['retry_count_policy_scope']
    assert keyed[690, 'grounded']['answer'] == 'no'
    assert keyed[690, 'result_class']['first_fail_type'] == 'plan_missing'
    assert keyed[986, 'grounded']['answer'] == 'yes'
    assert keyed[986, 'result_class']['first_fail_type'] == 'order'
    assert keyed[941, 'plan_steps']['answer'] == 'yes'
    assert keyed[941, 'result_class']['first_fail_type'] == 'final_answer'
    assert all(r['quote'] and r['proposed_target'] and not r['training_ready'] for r in result['records'])
    assert result['summary']['original_failure_stages_completed'] == 10
    assert 'do_not_inherit' not in str(result)
    approved = module.apply_approved_decisions(result)
    assert approved['summary']['policy_blocked_rows'] == 0
    assert approved['summary']['approved_decisions'] == 3
    assert all(d['status'] == 'accepted' for d in approved['decisions'])
    assert keyed[577, 'result_class']['policy_approved']
    assert keyed[986, 'grounded']['label_status'] == 'trace_checked_policy_resolved'
    assert '확인 대기' not in str([r['quote'] for r in approved['records']])
    assert all(not r['training_ready'] for r in approved['records'])
    with pytest.raises(ValueError, match='already applied'):
        module.apply_approved_decisions(approved)


def test_approval_requires_the_exact_decision_set():
    with pytest.raises(ValueError, match='exactly the three'):
        module.apply_approved_decisions({'decisions': [{'id': 'unexpected'}]})
