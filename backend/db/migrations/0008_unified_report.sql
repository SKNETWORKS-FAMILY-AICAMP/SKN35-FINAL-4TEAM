ALTER TABLE sa_reports DROP CONSTRAINT sa_reports_kind_check;

ALTER TABLE sa_reports ADD CONSTRAINT sa_reports_kind_check
  CHECK (kind IN ('one_pager', 'detail', 'unified'));

COMMENT ON COLUMN sa_reports.kind IS 'unified 요약·상세 통합 리포트 / one_pager·detail 기존 리포트';
