"""① 본실험 2부(외부 에이전트) 스크립트를 임시 DB 에서 돌려 봅니다: 실행 설정 해시 → 등록 → held 생성·시작 순서.
1부와 같은 held 를 쓰므로 두 held 실험을 모두 만든 뒤 시작해야 하고, 2부 시작 재검사는 1부 held 풀이를 허용해야 합니다.
실제 모델·Docker 는 쓰지 않습니다."""

import importlib
import json
import sys

import psycopg
import pytest
from conftest import ROOT
from test_eng_main_1223 import configured as configured
from test_eng_main_1223 import loaded as loaded
from test_eng_main_1223 import main_db as main_db
from test_eng_main_1223 import main_run, pilot
from test_eng_worker import engine_db as engine_db

sys.path.insert(0, str(ROOT / "scripts"))
part2 = importlib.import_module("run_main_part2_1223")

pytestmark = pytest.mark.skipif(not main_run.PACK.exists(), reason="본실험 팩 폴더가 아직 이 브랜치에 없음")
HELD = ["--reps", "1", "--budget", "100000", "--detectable", "12,8", "--i-registered"]


@pytest.fixture
def folder(tmp_path):
    """설정 폴더: 저장소 밖(tmp)이어야 AgentSetups 가 받음."""
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "holmes.yaml").write_text("model: openai/gpt-6.2-sol\n", encoding="utf-8")
    (cfg / "docker_agent.yaml").write_text("agents: {}\n", encoding="utf-8")
    memo = {"image_id": part2.IMAGES["holmes"], "basis": "시험용 확인 근거",
            "tools": [{"name": "TodoWrite", "description": "할 일 목록을 그대로 돌려줌",
                       "parameters": {"type": "object", "properties": {"todos": {"type": "array"}}}}]}
    (cfg / "memo_record_holmes.json").write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
    return cfg


def test_agents_hash_ignores_folder_path(folder, tmp_path, capsys, configured):
    assert part2.main(["agents", "--dir", str(folder)]) == 0
    first = capsys.readouterr().out
    moved = tmp_path / "moved"
    moved.mkdir()
    for f in folder.iterdir():
        (moved / f.name).write_bytes(f.read_bytes())
    assert part2.main(["agents", "--dir", str(moved)]) == 0
    second = capsys.readouterr().out
    hashes = [line.split()[-1] for line in first.splitlines()[:2]]
    assert hashes == [line.split()[-1] for line in second.splitlines()[:2]]   # AWS(/work)·내 PC 경로가 달라도 같은 후보
    assert json.loads((folder / "agents.json").read_text(encoding="utf-8"))["agents"][1]["strict_tools"] is True


def test_both_held_experiments_are_created_before_either_starts(main_db, folder, tmp_path, monkeypatch):
    monkeypatch.setenv("MAIN_STATE", str(pilot.STATE))   # 1부 상태 파일 (configured 가 정한 곳)
    monkeypatch.setenv("MAIN2_STATE", str(tmp_path / "main2_state_1223.json"))
    assert main_run.main(["register"]) == 0
    assert main_run.main(["create-held", *HELD]) == 0
    part1 = pilot.state()["held_experiment_id"]

    assert part2.main(["register", "--dir", str(folder)]) == 0
    assert set(pilot.state()["candidates"]) == {"A", "H", "D"}
    assert part2.main(["create-held", *HELD]) == 0   # 1부 held 가 아직 초안이라 됨
    exp = pilot.state()["held_experiment_id"]
    with psycopg.connect(main_db) as conn:
        labels = dict(conn.execute("SELECT label, config_snapshot->>'kind' FROM sa_experiment_candidates "
                                   "WHERE experiment_id=%s", (exp,)).fetchall())
        assert set(labels) == {"A", "H", "D"}
        tasks = conn.execute("SELECT jsonb_array_length(plan->'tasks') FROM sa_experiments WHERE experiment_id=%s",
                             (exp,)).fetchone()[0]
        assert tasks == 200

    # 1부를 먼저 시작해도 2부는 1부 held 를 허용 목록에 넣어 시작함
    monkeypatch.setattr(pilot, "STATE", pilot.STATE.parent / "main_state_1223.json")
    assert main_run.main(["run", "--stage", "held"]) == 0
    monkeypatch.setattr(pilot, "STATE", tmp_path / "main2_state_1223.json")
    monkeypatch.setenv("MAIN_STATE", str(tmp_path / "none.json"))   # 1부 상태를 모르면 거절
    with pytest.raises(SystemExit, match="held 문항 풀이"):
        part2.main(["run"])
    assert part2.main(["run", "--with-held", str(part1)]) == 0
    with psycopg.connect(main_db) as conn:
        assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0] == "running"

    # 2부만 버리고 새로: 멈춘 뒤에만, 1부·버린 실험의 풀이만 허용
    monkeypatch.setenv("MAIN_STATE", str(pilot.STATE.parent / "main_state_1223.json"))
    restart = ["create-held", *HELD, "--restart-of", str(exp)]
    with pytest.raises(SystemExit, match="먼저 멈추세요"):
        part2.main(restart)
    pilot.call(pilot.api(), "POST", f"/api/experiments/{exp}/stop")
    assert part2.main(restart) == 0
    new = pilot.state()["held_experiment_id"]
    assert new != exp and pilot.state()["discarded_held"] == [exp]
    assert part2.main(restart) == 0 and pilot.state()["held_experiment_id"] == new   # 다시 불러도 하나만
    assert part2.main(["run"]) == 0
    with psycopg.connect(main_db) as conn:
        assert dict(conn.execute("SELECT experiment_id, status FROM sa_experiments WHERE experiment_id=ANY(%s)",
                                 ([part1, exp, new],)).fetchall()) == {part1: "running", exp: "stopped", new: "running"}
