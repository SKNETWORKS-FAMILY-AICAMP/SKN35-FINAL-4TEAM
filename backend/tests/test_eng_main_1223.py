"""① 본실험(12/23 팩) 스크립트를 임시 DB 에서 돌려 봅니다: 등록 → A·S·F → dev 관문·held 생성.
후보 명세 해시가 ② candidate_scope.json 과 같고, 실행 스냅숏이 사전 등록 설정(max_steps 60 등)인지 봅니다.
실제 모델·Docker 는 쓰지 않습니다."""

import importlib
import sys

import psycopg
import pytest
from conftest import ROOT
from test_eng_worker import engine_db as engine_db

from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import load_pack

sys.path.insert(0, str(ROOT / "scripts"))
pilot = importlib.import_module("run_pilot_1205")
main_run = importlib.import_module("run_main_1223")

pytestmark = pytest.mark.skipif(not main_run.PACK.exists(), reason="본실험 팩 폴더가 아직 이 브랜치에 없음")
ROLE2 = {label: row["component_spec_hash"] for label, row in pilot.read(
    main_run.PACK / "reference/candidate_scope.json")["candidates"].items()} if main_run.PACK.exists() else {}


@pytest.fixture
def configured(monkeypatch, tmp_path):
    main_run.configure(monkeypatch.setattr)   # 시험이 끝나면 run_pilot_1205 전역이 되돌아감
    monkeypatch.setattr(pilot, "STATE", tmp_path / "main_state_1223.json")


@pytest.fixture(scope="module")
def loaded(engine_db):
    with psycopg.connect(engine_db, autocommit=True) as conn:
        for path in sorted((ROOT / "backend/db/seeds").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT 운영','active') "
                     "ON CONFLICT DO NOTHING")
        pack = load_pack(conn, main_run.PACK)
        # 제품 잠금은 시작 전 검사 기록이 필요합니다. 임시 DB라 상태만 바꿉니다.
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        user = conn.execute("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()::text,'본실험') "
                            "RETURNING user_id").fetchone()[0]
    return engine_db, user


@pytest.fixture
def main_db(loaded, configured, monkeypatch):
    uri, user = loaded
    info = psycopg.conninfo.conninfo_to_dict(uri)
    monkeypatch.setenv("DATABASE_URL", f"postgresql://{info['user']}@{info['host']}:{info['port']}/{info['dbname']}")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    # create-held·cost 가 바꾸는 전역도 시험 뒤 되돌림
    monkeypatch.setattr(pilot, "HELD_DETECTABLE", None)
    return uri


def test_import_does_not_touch_pilot_globals():
    assert pilot.PACK.name == "v0.3-grader020-review5" and pilot.RUNTIME["max_steps"] == 30


def test_plan_matches_role2_hashes(configured, capsys):
    assert main_run.cmd_plan(None) == 0
    out = capsys.readouterr().out
    assert out.count("② 와 같음") == 3 and "숨김 32개" in out and "숨김 31개" in out


def test_register_gate_and_held_on_temp_db(main_db):
    assert main_run.main(["register"]) == 0
    st = pilot.state()
    assert set(st["candidates"]) == {"A", "S", "F"}
    assert main_run.cmd_create_gate(None) == 0
    with pytest.raises(SystemExit, match="i-registered"):
        main_run.main(["create-held", "--reps", "2", "--budget", "130000", "--detectable", "12,8"])
    held = main_run.main(["create-held", "--reps", "2", "--budget", "130000", "--detectable", "12,8",
                          "--i-registered"])
    assert held == 0
    st = pilot.state()
    with psycopg.connect(main_db) as conn:
        specs = dict(conn.execute("SELECT c.label, c.component_spec FROM sa_candidates c WHERE c.candidate_id = ANY(%s)",
                                  (list(st["candidates"].values()),)).fetchall())
        assert {label: canonical_hash(spec) for label, spec in specs.items()} == ROLE2
        for stage, tasks, reps in (("gate", 30, 1), ("held", 200, 2)):
            exp = st[main_run.STAGE_KEYS[stage]]
            row = conn.execute("SELECT reps, jsonb_array_length(plan->'tasks'), prereg FROM sa_experiments "
                               "WHERE experiment_id=%s", (exp,)).fetchone()
            assert row[:2] == (reps, tasks)
            snaps = dict(conn.execute("SELECT label, config_snapshot FROM sa_experiment_candidates "
                                      "WHERE experiment_id=%s", (exp,)).fetchall())
            assert set(snaps) == {"A", "S", "F"}
            for snap in snaps.values():
                assert snap["runtime"]["max_steps"] == 60 and snap["model"]["name"] == "gpt-6.2-sol"
                assert snap["runtime"]["reasoning_effort"] == "medium" and snap["runtime"]["max_output_tokens"] == 8000
            assert len(snaps["S"]["tool_search"]["deferred"]) == 32 and len(snaps["F"]["tool_search"]["deferred"]) == 31
            assert "tool_search" not in snaps["A"]
        held_prereg = row[2]
        assert held_prereg["pilot_reporting"]["detectable_difference"]["superiority_pp"] == 12.0
        assert "regression_limit" not in held_prereg   # 본실험 판정에 회귀율을 안 씀
        splits = dict(conn.execute("SELECT t.split, count(*) FROM sa_tasks k JOIN sa_templates t USING (template_id) "
                                   "WHERE k.task_id IN (SELECT (x->>'task_id')::bigint FROM sa_experiments e, "
                                   "jsonb_array_elements(e.plan->'tasks') x WHERE e.experiment_id=%s) GROUP BY 1",
                                   (st["held_experiment_id"],)).fetchall())
        assert splits == {"held": 200}
