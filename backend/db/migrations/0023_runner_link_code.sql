-- 러너 연결 코드(① 12/21, ④ 와 합의): 웹에서 받은 1회용 코드를 러너 login 이 공개키와 바꿔 토큰을 받음.
-- 에이전트마다 살아 있는 코드는 하나. 새로 받으면 옛 코드는 무효. 해시만 저장하고, 교환하면 NULL 로 지움.
ALTER TABLE sa_agents ADD COLUMN runner_link_code_hash text UNIQUE,
                      ADD COLUMN runner_link_expires_at timestamptz,
                      ADD CONSTRAINT sa_agents_runner_link_pair
                          CHECK ((runner_link_code_hash IS NULL) = (runner_link_expires_at IS NULL));
COMMENT ON COLUMN sa_agents.runner_link_code_hash IS '러너 연결 코드의 sha256. 1회용, 교환하면 NULL';
COMMENT ON COLUMN sa_agents.runner_link_expires_at IS '러너 연결 코드 만료 시각 (발급 뒤 10분)';
