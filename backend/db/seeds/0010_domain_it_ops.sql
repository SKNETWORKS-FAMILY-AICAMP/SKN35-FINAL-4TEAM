-- it_ops 도메인 행. 새 DB 에서 load_pack(sa_pack_versions.domain_code FK)이 실패하지 않게 함 (12/06 로컬 리허설에서 발견).
-- 이미 있는 DB(공용 포함)에서는 아무것도 안 바꿈. 새 도메인은 행 추가만 (NFR-EXT-01).
INSERT INTO sa_domains (domain_code, name, status) VALUES ('it_ops', 'IT 운영', 'active')
ON CONFLICT (domain_code) DO NOTHING;
