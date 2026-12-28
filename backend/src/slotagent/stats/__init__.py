"""[조현주 통계] 분석과 판정.

읽는 것: trial_grades (끝난 grading_run), analysis_units(), prereg.outcome_rules
쓰는 테이블: analyses(method), comparisons(exclusions, extra_needed)
넘겨주는 것: analysis_id → report 작업
지킬 것: analyses.input_hash = 넣은 trial_grades 행 목록의 canonical_hash, code_version = 커밋
"""
