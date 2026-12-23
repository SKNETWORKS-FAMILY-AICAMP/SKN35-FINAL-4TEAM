"""본실험 2부(외부 에이전트) held 실행 도우미 (①). 1부 run_main_1223.py 와 같은 팩·held·모델(gpt-6.2-sol).

자리 = 에이전트 전체(whole_agent). 후보 (12/21 dev 관문 D:/final_test/ext_gate_1221 과 같은 설정)
  A  우리 엔진 (등록 때 자동 기준, 도구 전부, answer_tool. 12/21 ext_gate 의 E)
  H  HolmesGPT 0.49.0 (이미지 bcd350c7…, 메모 도구 확인 기록 필요)
  D  Docker Agent (이미지 0d975c96…, strict_tools)
외부 둘의 실행 방법은 DB 에 없고 해시(setup_hash)만 있음. 워커는 같은 agents.json 을 --agents 로 받아야 풀이를 가져감.

실행 (backend 폴더에서, .env 의 DATABASE_URL·OPENAI_API_KEY, SLOTAGENT_USER_ID 설정 뒤. AWS 는 워커 컨테이너 안에서):
  python ../scripts/run_main_part2_1223.py <명령> --dir <설정 폴더> [옵션]

설정 폴더(--dir): holmes.yaml · docker_agent.yaml · memo_record_holmes.json. agents 가 agents.json 을 여기에 씀.
AWS 워커는 이 폴더를 호스트와 같이 붙인 곳(/work 아래)에 두어야 함(eng_agent_container: 붙인 폴더 밖 파일은 거절).

명령 (순서대로):
  agents                   agents.json 쓰기 + 후보 해시 출력 (DB 안 씀)
  register                 에이전트 등록 + H·D 후보 (이미 있으면 재사용)
  create-held --reps N --budget 원 --detectable SUP,NI --i-registered
                           held 200문항 × A·H·D × N회. 1부 held 와 같이, 둘 다 시작하기 전에 만들어야 함
  create-held … --restart-of ID
                           멈춘 2부 held 실험 ID 를 버리고 새로 만듦(4명 동의·사전 등록 변경 기록 뒤에만).
                           1부 held 와 버린 실험의 풀이만 허용. 버린 실험은 상태 파일 discarded_held 에 남음
  run [--with-held ID ...] 시작. held 재검사에서 1부 held 실험(MAIN_STATE 의 held_experiment_id)과 --with-held 의 풀이는 허용
  status / report [--out 파일]

held 는 한 번만: 1부·2부 held 실험을 모두 만든 뒤 시작합니다. 한쪽을 먼저 시작하면 그 풀이 때문에 다른 쪽 create-held 가 거절됨.
상태 파일은 지금 폴더의 main2_state_1223.json (MAIN2_STATE 로 바꿀 수 있음).
워커 (2부 풀이를 가져갈 워커만 --agents):
  python -m slotagent.workers.eng_serve --stdio <servers 파일> --agents <설정 폴더>/agents.json --grade --stats
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_main_1223 as main_run  # noqa: E402
import run_model_gates as gates  # noqa: E402
import run_pilot_1205 as pilot  # noqa: E402

from slotagent.engine.eng_external import AgentSetups  # noqa: E402

NAME = "본실험 2부 1223"
TAG = "main1223p2"
LABELS = ["A", "H", "D"]
IMAGES = {"holmes": "sha256:bcd350c70bbf514a1410f547c8a187a56ced5e2723ebf4808b659f51a8ffb11f",
          "docker": "sha256:0d975c961be29dca25545b8f42d8b753c6ad588166c05528190897192e2ca277"}
SOL = [{"provider": "openai", "name": "gpt-6.2-sol"}]


def setups(folder: Path) -> dict[str, dict]:
    """12/21 ext_gate.py 와 같은 명령. 파일 이름·내용이 같으면 경로가 달라도 setup_hash 가 같음."""
    holmes = {"command": ["env", "TEMPERATURE=none", "OVERRIDE_MAX_OUTPUT_TOKEN=8000", "LITELLM_LOCAL_MODEL_COST_MAP=True",
                          "PYTHONDONTWRITEBYTECODE=1", "holmes", "ask", "{prompt}", "--config", "/agent/holmes.yaml",
                          "--no-interactive"],
              "env": {"OPENAI_API_BASE": "{model_url}", "OPENAI_API_KEY": "{model_key}"},
              "files": [str(folder / "holmes.yaml")]}
    docker = {"command": ["/docker-agent", "run", "--exec", "--safety", "autonomous", "--working-dir", "/work",
                          "/agent/docker_agent.yaml", "{prompt}"],
              "files": [str(folder / "docker_agent.yaml")], "strict_tools": True}   # sol 은 Responses(strict)만 (12/21)
    return {"H": holmes, "D": docker}


def candidates(folder: Path) -> dict[str, dict]:
    items = setups(folder)
    memo = json.loads((folder / "memo_record_holmes.json").read_text(encoding="utf-8"))
    if memo["image_id"] != IMAGES["holmes"]:
        raise SystemExit("메모 도구 확인 기록의 이미지가 HolmesGPT 이미지와 다릅니다.")
    return {
        "H": {"schema_version": 1, "kind": "whole_agent", "run_by": "cli", "agent": {"name": "holmesgpt", "version": "0.49.0"},
              "setup_hash": AgentSetups.hash_of(items["H"]), "image_digest": IMAGES["holmes"], "network": "sealed",
              "model_access": "relay", "models": SOL, "memo_tools": [{**t, "basis": memo["basis"]} for t in memo["tools"]]},
        "D": {"schema_version": 1, "kind": "whole_agent", "run_by": "cli", "agent": {"name": "docker-agent", "version": "0d975c96"},
              "setup_hash": AgentSetups.hash_of(items["D"]), "image_digest": IMAGES["docker"], "network": "sealed",
              "model_access": "relay", "models": SOL},
    }


def cmd_agents(args) -> int:
    items = setups(args.dir)
    path = args.dir / "agents.json"
    path.write_text(json.dumps({"agents": list(items.values())}, ensure_ascii=False, indent=1), encoding="utf-8")
    AgentSetups.load(path)   # 워커와 같은 검사
    for label, comp in candidates(args.dir).items():
        print(label, comp["agent"]["name"], comp["setup_hash"])
    print("썼음:", path)
    return 0


def spec_and_instructions() -> tuple[dict, str]:
    spec = pilot.agent_spec()
    spec["runtime"]["answer_tool"] = True   # 외부 에이전트와 같은 제출 방식(submit_answer)
    return spec, (main_run.PACK / "practice/instructions.txt").read_text(encoding="utf-8")


def cmd_register(args) -> int:
    if "candidates" in pilot.state():
        print("이미 등록됨:", pilot.state())
        return 0
    client, comps = pilot.api(), candidates(args.dir)
    spec, instructions = spec_and_instructions()
    reg = pilot.registered(NAME, pilot.MODEL, instructions, spec)   # 상태 파일을 잃어도 같은 에이전트를 다시 씀
    if reg is None:
        reg = pilot.call(client, "POST", "/api/agents", {"name": NAME, "domain_code": "it_ops", "version": {
            "connection_type": "spec_upload", "control_level": "C2", **pilot.MODEL, "instructions": instructions, "spec": spec}})
    slot = next(s for s in reg["slots"] if s["service"] is None)   # 에이전트 전체 자리
    ids = {"A": slot["baseline_candidate_id"]}
    for label, comp in comps.items():
        ids[label] = pilot.call(client, "POST", f"/api/slots/{slot['slot_id']}/candidates", {
            "label": label, "name": comp["agent"]["name"], "component_spec": comp,
            "idempotency_key": f"{TAG}-{reg['agent_version_id']}-{label}"})["candidate_id"]
    pilot.save(agent_version_id=reg["agent_version_id"], slot_id=slot["slot_id"], candidates=ids)
    print("등록:", pilot.state())
    return 0


def cmd_create_held(args) -> int:
    if not args.i_registered:
        raise SystemExit("사전 등록 확정·팩 잠금이 끝났을 때만 --i-registered 로 부르세요 (held 는 한 번만 씀).")
    st = pilot.state()
    old, discarded = args.restart_of, st.get("discarded_held", [])
    restart = old is not None and old not in discarded   # 이미 새로 만든 뒤 다시 부르면 아래에서 그 실험을 돌려줌
    if restart:
        if st.get("held_experiment_id") != old:
            raise SystemExit(f"상태 파일의 held 실험은 {st.get('held_experiment_id')} 입니다 (--restart-of {old})")
        with pilot.connect() as conn:
            status = conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (old,)).fetchone()
        if status != ("stopped",):
            raise SystemExit(f"실험 {old} 을 먼저 멈추세요 (지금 {status and status[0]})")
        discarded = [*discarded, old]
    elif "held_experiment_id" in st:
        print("held 실험 이미 있음:", st["held_experiment_id"])
        return 0
    if "candidates" not in st:
        raise SystemExit("먼저 register")
    pilot.HELD_DETECTABLE = main_run.parse_detectable(args.detectable)
    out = pilot.create(pilot.api(), st, LABELS, tasks_per_type="all", reps=args.reps, budget_krw=args.budget,
                       expected_tasks=pilot.SPLITS["held"][1], split="held",
                       key=f"{TAG}-held-{st['agent_version_id']}" + "".join(f"-r{i}" for i in discarded),
                       held_allowed=[*part1_held(), *discarded] if discarded else [])
    pilot.save(held_experiment_id=out["experiment_id"], **({"discarded_held": discarded} if discarded else {}))
    return 0


def held_experiment() -> int:
    if "held_experiment_id" not in pilot.state():
        raise SystemExit("held 실험이 없습니다 (먼저 create-held)")
    return pilot.state()["held_experiment_id"]


def part1_held() -> list[int]:
    """1부 상태 파일의 held 실험. 같은 held 를 나눠 쓰는 묶음이라 재검사에서 그 풀이는 허용."""
    path = Path(os.environ.get("MAIN_STATE", "main_state_1223.json"))
    found = json.loads(path.read_text(encoding="utf-8")).get("held_experiment_id") if path.exists() else None
    return [found] if found else []


def cmd_run(args) -> int:
    exp = held_experiment()
    allowed = [exp, *part1_held(), *pilot.state().get("discarded_held", []), *args.with_held]
    print("held 재검사에서 허용하는 실험:", allowed)
    with pilot.connect() as conn:
        pilot.check_held_before_run(conn, allowed)
    print(pilot.call(pilot.api(), "POST", f"/api/experiments/{exp}/run"))
    return 0


def cmd_status(_args) -> int:
    print(json.dumps(pilot.call(pilot.api(), "GET", f"/api/experiments/{held_experiment()}/status"),
                     ensure_ascii=False, indent=2))
    return 0


def cmd_report(args) -> int:
    exp = held_experiment()
    with pilot.connect() as conn:
        text = json.dumps({"experiment_id": exp, **gates.report_one(conn, exp)}, ensure_ascii=False, indent=2, default=str)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("agents", "register", "create-held", "run", "status", "report"):
        p = sub.add_parser(name)
        p.add_argument("--dir", type=Path, required=name in ("agents", "register"), help="설정 폴더")
    held = sub.choices["create-held"]
    held.add_argument("--reps", type=int, required=True)
    held.add_argument("--budget", type=int, required=True, help="held 실험 예산(원)")
    held.add_argument("--detectable", required=True, help="③ 최소 판별 차이 우월,비열등 %%p")
    held.add_argument("--i-registered", action="store_true")
    held.add_argument("--restart-of", type=int, help="버리고 새로 만들 2부 held 실험 번호 (멈춘 것만)")
    sub.choices["run"].add_argument("--with-held", type=int, nargs="*", default=[], help="같이 허용할 다른 held 실험 번호")
    sub.choices["report"].add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.dir is not None:
        args.dir = args.dir.resolve()
    if pilot.PACK != main_run.PACK:
        main_run.configure()
    pilot.STATE = Path(os.environ.get("MAIN2_STATE", "main2_state_1223.json")).resolve()
    pilot.TAG = TAG
    return globals()["cmd_" + args.cmd.replace("-", "_")](args)


if __name__ == "__main__":
    raise SystemExit(main())
