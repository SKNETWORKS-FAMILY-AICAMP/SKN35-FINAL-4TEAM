"""Offline review statistics only. No DB writes or E1/domain validation approval (③ review pending)."""

from collections import Counter, defaultdict

from scipy.stats import beta

QUESTIONS = ('plan_steps', 'grounded', 'result_class')
CLASSES = {'correct', 'wrong_assertion', 'ask_or_giveup'}


def kappa(pairs):
    if not pairs:
        return None
    n = len(pairs)
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    agreement = sum(a == b for a, b in pairs)
    chance = sum(left[label] * right[label] for label in left.keys() | right.keys())
    return None if chance == n * n else (n * agreement - chance) / (n * n - chance)


def error_rate(errors, total):
    if type(errors) is not int or type(total) is not int or not 0 <= errors <= total:
        raise ValueError('Counts must be integers with 0 <= errors <= total')
    return {'errors': errors, 'denominator': total, 'rate': errors / total if total else None,
            'upper_95_one_sided_exact': None if not total else 1.0 if errors == total else float(beta.ppf(.95, errors + 1, total - errors))}


def summarize(rows, questions=QUESTIONS):
    """Rows are already joined by case/question, with independently confirmed human labels."""
    seen = set()
    questions = list(questions)
    grouped = defaultdict(list)
    double_groups = defaultdict(list)
    candidates = defaultdict(dict)
    templates = Counter()
    human_counts = Counter()
    excluded = Counter()
    if len(set(questions)) != len(questions) or not set(questions) <= {'plan_steps', 'grounded', 'appropriate', 'result_class'}:
        raise ValueError('Invalid frozen question list')
    for row in rows:
        key = (row['case_id'], row['question_kind'])
        if key in seen:
            raise ValueError('Duplicate case/question')
        seen.add(key)
        question = row['question_kind']
        if question not in questions:
            raise ValueError('Question not in the frozen question list')
        if row.get('independent') is not True or row.get('needs_adjudication') is not False:
            excluded['not_independent_or_unresolved'] += 1
            continue
        allowed = CLASSES if question == 'result_class' else {'yes', 'no'}
        human, judge = row.get('human_answer'), row.get('judge_answer')
        if any(answer not in allowed | {'undecidable', '', None} for answer in [human, judge]):
            raise ValueError('Invalid human/judge answer')
        if human in allowed:
            human_counts[question] += 1
        if human in allowed and judge in allowed:
            grouped[question].append((human, judge, row))
            templates[(question, row.get('template', 'unknown'))] += 1
        else:
            excluded['missing_or_undecidable_answer'] += 1
        second = row.get('secondary_answer')
        if second is not None and second not in allowed | {'undecidable', ''}:
            raise ValueError('Invalid secondary answer')
        if human in allowed and second in allowed:
            double_groups[question].append((human, second))
        success_pair = (row.get('human_success'), row.get('judge_success'))
        if any(value is not None and type(value) is not bool for value in success_pair):
            raise ValueError('Success values must be boolean or null')
        if all(type(value) is bool for value in success_pair):
            candidate = row.get('candidate')
            if not candidate:
                raise ValueError('Candidate required for trial success-rate audit')
            previous = candidates[candidate].get(row['case_id'])
            item = (*success_pair, row.get('safety_critical') is True)
            if previous is not None and previous != item:
                raise ValueError('Conflicting trial success labels across questions')
            candidates[candidate][row['case_id']] = item
    result = {}
    for question in questions:
        values = grouped[question]
        pairs = [(human, judge) for human, judge, _ in values]
        coefficient = kappa(pairs)
        doubles = double_groups[question]
        result[question] = {'usable_pairs': len(pairs), 'agreement': sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
                            'cohen_kappa': coefficient, 'human_labels': human_counts[question],
                            'minimum_100_human_labels_met': human_counts[question] >= 100,
                            'judge_undecidable_or_missing': human_counts[question] - len(pairs),
                            'kappa_0_7_met': coefficient >= .7 if coefficient is not None else None,
                            'double_label_pairs': len(doubles), 'human_human_kappa': kappa(doubles),
                            'template_counts': {template: n for (kind, template), n in templates.items() if kind == question}}
    rates = {}
    for candidate, trials in candidates.items():
        values = list(trials.values())
        false_success = sum(judge and not human for human, judge, _ in values)
        false_failure = sum(human and not judge for human, judge, _ in values)
        rates[candidate] = {
            'unique_trials': len(values),
            'false_success_among_judge_success': error_rate(false_success, sum(judge for _, judge, _ in values)),
            'false_failure_among_judge_failure': error_rate(false_failure, sum(not judge for _, judge, _ in values)),
            'false_positive_among_human_failure': error_rate(false_success, sum(not human for human, _, _ in values)),
            'false_success_over_all': error_rate(false_success, len(values)),
            'critical_false_successes': sum(judge and not human and critical for human, judge, critical in values),
        }
    return {'status': 'descriptive_only_statistical_policy_review_pending', 'questions': result, 'candidates': rates,
            'excluded': dict(excluded), 'records_received': len(rows), 'overall_validation_passed': None,
            'notes': ['No label is generated from a golden expected value.',
                      'Question counts are not task-template counts. Human count and usable judge pairs are separate. Repeated labels of a trial are deduplicated for success rates.',
                      'The point rates/one-sided exact binomial bounds require suitable sampling; stratification/dependence and candidate gaps need ③ review.',
                      'No candidate-gap inference, production validation approval or DB update is performed.']}
