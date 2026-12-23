"""예비 실험(12/05) 실행 도우미 (①). 기획서 1.3 11장·실험 탭, "실험을 위한 수정 가이드" 태민 1·2·5절.

제품 API·함수만 부르고 DB 를 손으로 고치지 않습니다. 원본은 D:/final_test/real_pilot/run_pilot.py(15유형 판).

후보 (github 조회 자리만 다르고 나머지 도구 21개·모델·지시문·실행 설정은 같음)
  A  기준. 등록 때 자동으로 생기는 github 조회 도구 29개 전부 (tool_bundle)
  S  같은 29개를 BM25 검색 뒤에 숨김 (tool_search, top_k 5, always_loaded 없음)
  B  dev 30유형의 필수 기능을 하는 github 조회 도구만 (pack.json 필수 기능 × servers.json capabilities, 골든 안 봄)

실행 (backend 폴더에서, .env 의 DATABASE_URL 이 파일럿 DB 를 가리켜야 함):
  $env:SLOTAGENT_USER_ID = "<sa_users.user_id>"
  uv run python ../scripts/run_pilot_1205.py <명령> [옵션]

명령 (순서대로):
  plan                  DB 없이 후보 구성과 dev 30유형 범위(template_scope)를 계산하고 candidates_1205.md 를 씀
  check                 판정 설정·가격·팩 상태·시작 전 검사·dev/held 문항 수 확인. 하나라도 빠지면 종료 코드 1
  lock                  팩(PACK)이 draft 이고 시작 전 검사가 다 있으면 잠금
  register              에이전트(도구 50개) 등록 + github 조회 자리에 후보 S·B 등록
  create --stage gate   시작 관문 실험 (30유형 × 첫 문항 1개 × 후보 3 × 1회 = 90)
  create --stage main --budget 원   본 실행 (122문항 × 후보 3 × 3회 = 1,098). 예산은 cost 명령의 제안값
  run --stage S         실험 시작 (잠금 + 풀이 작업 넣기)
  status --stage S      진행 상태
  gate-check            관문 멈춤 기준 + S 검색 기록 + unsupported_task_query 비율 (멈춤이면 종료 코드 1)
  cost                  관문 후보별 풀이·채점 비용과 본 실행 총예산 제안 (× 1,098 × 1.3)
  servers --image IMG   워커용 Docker 서버 설정(pilot_servers_1205.json) 쓰기

상태 파일(만든 번호)은 지금 폴더의 pilot_state_1205.json (PILOT_STATE 로 바꿀 수 있음). 같은 명령을 다시
부르면 새로 만들지 않습니다(멱등 키). 워커는 따로 띄웁니다:
  $env:PYTHONPATH = "src"; uv run python -m slotagent.workers.eng_serve --stdio pilot_servers_1205.json --grade --stats
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from slotagent.common import checks, contracts
from slotagent.grading.judge_config import MODEL as JUDGE_MODEL
from slotagent.grading.judge_config import SETTINGS as JUDGE_SETTINGS

PACK = ROOT / "packs/it_ops/v0.3-grader020-review5"   # pack 7 (12/11 locked). held 40유형·150문항, 지시문·서버 파일은 v0.3 과 바이트 같음
PACK_HASH = "sha256:a7635501c"   # 사전 등록한 팩의 pack_content_hash 앞부분. PACK 과 같이 바꿈 (check 가 대조)
STATE = Path(os.environ.get("PILOT_STATE", "pilot_state_1205.json")).resolve()
SLOT = ("github", "read")
TAG = "pilot1205"

MODEL = {"model_provider": "openai", "model": "gpt-6.2-sol", "temperature": 1}   # 12/19 결정. gpt-5.4-mini 는 간단한 확인용
RUNTIME = {"max_steps": 30, "timeout_sec": 300, "max_api_retries": 3, "max_output_tokens": 1000,
           "answer_tool": True, "require_tool_call": True}   # 실험 탭 3.4
# 추론을 끌 수 없고 temperature 는 1 만 받는 모델. 추론 토큰이 출력 상한에 들어가 상한을 올림 (12/19 실측)
MODEL_RUNTIME = {"gpt-6.2-sol": {"reasoning_effort": "medium", "max_output_tokens": 8000}}
SEARCH = {"method": "bm25", "top_k": 5}
GATE_BUDGET_KRW = 10000   # 관문 90시행. 12/03 스모크 실측(시행당 수십 원)보다 넉넉히
JUDGE_MODELS = [JUDGE_MODEL]
ENV_RETRIES = 1
EXTRA_ENV_REASON = "llm_api_429"   # 전역 시드는 팀 확정 전이라 이 실험 사전 등록에만 넣음
# 사전 등록 4절(조현주 계산, 예비 실험 S−A·held 40·반복 2 근사). 바꾸면 사전 등록 문서도 같이
DROP_REGRESSION_LIMIT = False   # True 면 held 사전 등록에서 회귀율 한도를 뺌 (본실험 1223). 회귀율 값은 계속 기록됨
HELD_DETECTABLE = {"superiority_pp": 13.9, "noninferiority_pp": 8.9, "method": "approximate"}


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def pack_splits(path: Path) -> dict[str, tuple[int, int]]:
    """팩 파일의 {split: (유형 수, 문항 수)}. check 가 DB 와 대조하는 기대값."""
    pack = read(path / "pack.json")
    split = {t["code"]: t["split"] for t in pack["templates"]}
    return {s: (sum(v == s for v in split.values()), sum(split[t["template"]] == s for t in pack["tasks"]))
            for s in ("dev", "held")}


SPLITS = pack_splits(PACK)
STAGES = {"gate": {"reps": 1, "tasks": SPLITS["dev"][0]}, "main": {"reps": 3, "tasks": SPLITS["dev"][1]}}


def state() -> dict:
    return read(STATE) if STATE.exists() else {}


def save(**values) -> dict:
    data = {**state(), **values}
    STATE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


# ---- 구성 (DB 안 씀) ---------------------------------------------------------

def server() -> dict:
    return read(PACK / "practice/servers.json")


def server_name(srv: dict) -> str:
    # 스냅숏·워커는 도구 origin 으로 서버를 찾음. pack 8 은 server_id(it-ops-fair-dev)가 origin(it-ops-v02)과 다름 (② 12/19: 팩은 그대로)
    (name,) = {t["origin"].removeprefix("mcp:") for t in srv["tools"] if t["origin"].startswith("mcp:")}
    return name


def dev_templates() -> list[dict]:
    return [t for t in read(PACK / "pack.json")["templates"] if t["split"] == "dev"]


def agent_spec(model: dict = MODEL) -> dict:
    """연습 서버 도구 50개 전부. github 조회 자리가 비교 가능(C2·spec_upload·mcp: 출처)해야 함."""
    srv, tools = server(), server()["tools"]
    spec = {"schema_version": 1,
            "services": [{"code": c, "name": c} for c in sorted({t["service"] for t in tools})],
            "mcp_servers": [{"name": server_name(srv), "package": srv["server_id"], "version": srv["version"],
                             "transport": "stdio", "image_digest": None}],
            "tools": tools, "runtime": {**RUNTIME, **MODEL_RUNTIME.get(model["model"], {})}}
    checks.check_registration("spec_upload", spec)
    return contracts.validate("agent_spec", spec)


def slot_tools(spec: dict) -> list[dict]:
    return sorted((t for t in spec["tools"] if (t["service"], t["access"]) == SLOT), key=lambda t: t["name"])


def b_tools(spec: dict) -> tuple[list[dict], list[dict]]:
    """(B 에 넣을 도구, 뺀 도구). 필수 기능 하나라도 하는 도구는 넣음 (여러 기능 도구 포함)."""
    need = set().union(*(set(t["required_capabilities"] or []) for t in dev_templates()))
    picked = [t for t in slot_tools(spec) if need & set(t.get("capabilities") or [])]
    return picked, [t for t in slot_tools(spec) if t not in picked]


def components(spec: dict) -> dict[str, dict]:
    """A(자동 기준과 같은 모양)·S·B 의 component_spec. 설명은 서버 명세 그대로."""
    base = checks.baseline_component(spec, {"service": SLOT[0], "access": SLOT[1]})
    picked, _ = b_tools(spec)
    return {"A": base,
            "S": {**base, "kind": "tool_search", "search": dict(SEARCH)},
            "B": {**base, "tools": picked}}


def snapshot(spec: dict, comp: dict, model: dict = MODEL) -> dict:
    """DB 없이 config_snapshot (merge_snapshot 그대로, id 는 가짜). 범위 계산·BM25 점검용."""
    from slotagent.common.snapshot import merge_snapshot

    version = {"id": 1, "spec": spec, "model": model["model"], "model_provider": model["model_provider"],
               "temperature": model["temperature"],
               "instructions": (PACK / "practice/instructions.txt").read_text(encoding="utf-8")}
    return merge_snapshot(version, {"id": 1, "agent_version_id": 1, "service": SLOT[0], "access": SLOT[1]},
                          {"id": 1, "slot_id": 1, "component_kind": comp["kind"], "component_spec": comp,
                           "is_baseline": comp["kind"] == "tool_bundle" and len(comp["tools"]) == len(slot_tools(spec))})


def scope_problems(spec: dict) -> dict[str, list[str]]:
    """후보별 dev 30유형 중 in_scope 가 아닌 것 (가이드 1절 확인: out_of_scope 0, needs_review 0)."""
    out = {}
    for label, comp in components(spec).items():
        scope = checks.template_scope(snapshot(spec, comp)["tools"], dev_templates())
        out[label] = sorted(f"{code}={s}" for code, s in scope.items() if s != "in_scope")
    return out


# ---- DB·API ----------------------------------------------------------------

def api():
    from fastapi.testclient import TestClient
    from slotagent.api.eng_app import create_app

    if not os.environ.get("SLOTAGENT_USER_ID", "").isdigit():
        raise SystemExit("SLOTAGENT_USER_ID(파일럿 DB 의 sa_users.user_id)를 먼저 설정하세요.")
    return TestClient(create_app(), raise_server_exceptions=True)


def call(client, method: str, url: str, body: dict | None = None) -> dict:
    response = client.request(method, url, json=body)
    if response.status_code >= 400:
        raise SystemExit(f"{method} {url} → {response.status_code}: {response.text}")
    return response.json()


def connect():
    from slotagent.common import db

    return db.connect()


def pack_version_id(conn) -> int:
    row = conn.execute("SELECT pack_version_id FROM sa_pack_versions WHERE pack_code='it_ops' AND version=%s "
                       "ORDER BY pack_version_id DESC LIMIT 1",
                       (read(PACK / "pack.json")["pack_version"]["version"],)).fetchone()
    if row is None:
        raise SystemExit(f"DB 에 {PACK.name} 팩이 없습니다 (② 가 load_pack 으로 넣어야 함).")
    return row[0]


def split_counts(conn, pv: int) -> dict[str, tuple[int, int]]:
    rows = conn.execute("SELECT t.split, count(DISTINCT t.template_id), count(k.task_id) FROM sa_templates t "
                        "JOIN sa_tasks k USING (template_id) WHERE t.pack_version_id=%s GROUP BY t.split", (pv,))
    return {split: (types, tasks) for split, types, tasks in rows.fetchall()}


# ---- 명령 -------------------------------------------------------------------

def cmd_plan(_args) -> int:
    spec = agent_spec()
    picked, dropped = b_tools(spec)
    problems = scope_problems(spec)
    lines = ["# 예비 실험 후보 (12/05, run_pilot_1205.py plan 이 씀)", "",
             f"- 에이전트 도구 {len(spec['tools'])}개, github 조회 자리 {len(slot_tools(spec))}개",
             f"- A: github 조회 {len(slot_tools(spec))}개 전부 (자동 기준)",
             f"- S: 같은 {len(slot_tools(spec))}개, BM25 top_k {SEARCH['top_k']}, always_loaded 없음",
             f"- B: {len(picked)}개 (dev 30유형 필수 기능 × servers.json capabilities, 골든 안 봄)", "",
             "## B 에 넣은 도구", *[f"- {t['name']} ({', '.join(t['capabilities'])})" for t in picked], "",
             "## B 에서 뺀 도구", *[f"- {t['name']} ({', '.join(t['capabilities'])})" for t in dropped], "",
             "## dev 30유형 범위 (in_scope 가 아닌 것)",
             *[f"- {label}: {', '.join(p) if p else '없음'}" for label, p in problems.items()]]
    out = STATE.with_name("candidates_1205.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("\n썼음:", out)
    return 1 if any(problems.values()) else 0


def unregistered_pack() -> list[str]:
    from slotagent.packs.loader import pack_content_hash

    found = pack_content_hash(read(PACK / "pack.json"))
    return [] if found.startswith(PACK_HASH) else [f"{PACK.name} 은 사전 등록한 팩이 아님 (해시 {found[:16]}, 등록 {PACK_HASH})"]


def cmd_check(_args) -> int:
    from slotagent.packs.loader import pack_readiness

    problems = [f"후보 {label} 범위: {p}" for label, p in scope_problems(agent_spec()).items() if p]
    problems += unregistered_pack()
    with connect() as conn:
        judge = conn.execute("SELECT value FROM sa_settings WHERE scope='domain' AND scope_ref='it_ops' "
                             "AND key='judge.settings' AND valid_from<=now() "
                             "ORDER BY valid_from DESC,setting_id DESC LIMIT 1").fetchone()
        if judge is None:
            problems.append("judge.settings 없음 (시드 0002)")
        else:
            print(f"판정 설정: rubric {judge[0].get('rubric_version')}, grounded_model {judge[0].get('grounded_model')}")
            if judge[0] != JUDGE_SETTINGS:
                problems.append("judge.settings가 12/21 Sol 합의 설정과 다름 (시드 0013 필요)")
        actual_model = conn.execute("SELECT value FROM sa_settings WHERE scope='domain' AND scope_ref='it_ops' "
                                    "AND key='judge.model' AND valid_from<=now() "
                                    "ORDER BY valid_from DESC,setting_id DESC LIMIT 1").fetchone()
        if actual_model is None or actual_model[0] != JUDGE_MODEL:
            problems.append("judge.model이 gpt-6.2-sol이 아님 (시드 0013 필요)")
        for model in sorted({MODEL["model"], *JUDGE_MODELS}):
            if conn.execute("SELECT 1 FROM sa_settings WHERE scope='global' AND scope_ref='' "
                            "AND valid_from<=now() AND key=%s", (f"price.{model}",)).fetchone() is None:
                problems.append(f"price.{model} 없음 (Sol 가격 시드 0012 필요)")
        if conn.execute("SELECT 1 FROM pg_constraint WHERE conname='sa_candidate_create_keys_per_user'").fetchone() is None:
            problems.append("마이그레이션 0010 미적용 (sa_candidate_create_keys_per_user 없음)")
        pv = pack_version_id(conn)
        counts = split_counts(conn, pv)
        print(f"문항: dev {counts.get('dev')}, held {counts.get('held')} (유형 수, 문항 수)")
        if {s: counts.get(s) for s in SPLITS} != SPLITS:
            problems.append(f"dev/held 문항 수가 기대 {SPLITS} 와 다름: {counts}")
        status = conn.execute("SELECT status FROM sa_pack_versions WHERE pack_version_id=%s", (pv,)).fetchone()[0]
        ready = pack_readiness(conn, pv)
        print(f"팩 {PACK.name}: pack_version_id {pv}, 상태 {status}, 시작 전 검사 {'통과' if ready['ready'] else '미완'}")
        if status != "locked":
            problems += ready["blockers"] or ["팩이 잠기지 않음 → lock 명령"]
    for p in problems:
        print("  - 빠짐:", p)
    print("준비됨" if not problems else f"준비 안 됨 ({len(problems)}건)")
    return 1 if problems else 0


def cmd_lock(_args) -> int:
    from slotagent.packs.loader import lock_pack

    with connect() as conn:
        pv = pack_version_id(conn)
        lock_pack(conn, pv)
        conn.commit()
    print(f"팩 잠금: pack_version_id {pv}")
    return 0


def registered(name: str, model: dict, instructions: str, spec: dict) -> dict | None:
    """같은 사용자·이름·모델·지시문·명세로 이미 등록한 가장 최근 버전 (POST /api/agents 응답 모양). 없으면 None."""
    from psycopg.types.json import Jsonb

    with connect() as conn:
        rows = conn.execute(
            """SELECT v.agent_version_id, s.slot_id, s.service, s.access, s.comparable, s.not_comparable_reason,
                      c.candidate_id
                 FROM sa_agent_versions v JOIN sa_slots s USING (agent_version_id)
                 LEFT JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline
                WHERE v.agent_version_id = (
                      SELECT max(v2.agent_version_id) FROM sa_agents a JOIN sa_agent_versions v2 USING (agent_id)
                       WHERE a.owner_id=%s AND a.name=%s AND v2.model_provider=%s AND v2.model=%s
                         AND v2.temperature=%s AND v2.instructions=%s AND v2.spec=%s)""",
            (int(os.environ["SLOTAGENT_USER_ID"]), name, model["model_provider"], model["model"],
             model["temperature"], instructions, Jsonb(spec))).fetchall()
    if not rows:
        return None
    return {"agent_version_id": rows[0][0],
            "slots": [{"slot_id": r[1], "service": r[2], "access": r[3], "comparable": r[4],
                       "not_comparable_reason": r[5], "baseline_candidate_id": r[6]} for r in rows]}


def register(client, model: dict, tag: str, name: str) -> dict:
    """에이전트 등록 + S·B 후보. 돌려주는 값: {agent_version_id, slot_id, candidates: {A, S, B}}."""
    spec = agent_spec(model)
    instructions = (PACK / "practice/instructions.txt").read_text(encoding="utf-8")
    reg = registered(name, model, instructions, spec)   # 상태 파일을 잃어도 같은 에이전트를 다시 씀
    if reg is None:
        reg = call(client, "POST", "/api/agents", {
            "name": name, "domain_code": "it_ops",
            "version": {"connection_type": "spec_upload", "control_level": "C2", **model,
                        "instructions": instructions, "spec": spec}})
    slot = next(s for s in reg["slots"] if (s["service"], s["access"]) == SLOT)
    if not slot["comparable"]:
        raise SystemExit(f"github 조회 자리가 비교 불가입니다: {slot.get('not_comparable_reason')}")
    ids = {"A": slot["baseline_candidate_id"]}
    for label, comp in components(spec).items():
        if label == "A":
            continue
        out = call(client, "POST", f"/api/slots/{slot['slot_id']}/candidates",
                   {"label": label, "name": f"{label} ({comp['kind']}, 도구 {len(comp['tools'])}개)",
                    "component_spec": comp, "idempotency_key": f"{tag}-{reg['agent_version_id']}-{label}"})
        ids[label] = out["candidate_id"]
    return {"agent_version_id": reg["agent_version_id"], "slot_id": slot["slot_id"], "candidates": ids}


def round_name(name: str, round_no: int) -> str:
    """관문을 새로 할 때(--round 2 이상) 다른 이름 → 새 에이전트 버전·새 키. 1회차는 이름 그대로(복구용)."""
    return name if round_no == 1 else f"{name} (재관문 {round_no})"


def cmd_register(args) -> int:
    if "agent_version_id" in state():
        print("이미 등록됨:", {k: state()[k] for k in ("agent_version_id", "slot_id", "candidates")})
        return 0
    save(**register(api(), MODEL, TAG, round_name("예비 실험 1205", args.round)), round=args.round)
    print("등록:", state())
    return 0


def stage_tasks(conn, pv: int, codes: list[str], first_only: bool, split: str = "dev") -> list[dict]:
    """유형의 문항 전부(split 명시), first_only 면 유형마다 첫 문항 (tasks_for_templates 는 유형·task_id 순)."""
    from slotagent.common.proposal import tasks_for_templates

    tasks = tasks_for_templates(conn, pv, codes, split)
    if not first_only:
        return tasks
    code_of = dict(conn.execute("SELECT k.task_id, t.code FROM sa_tasks k JOIN sa_templates t USING (template_id) "
                                "WHERE k.task_id = ANY(%s)", ([t["task_id"] for t in tasks],)).fetchall())
    first, seen = [], set()
    for task in tasks:
        if code_of[task["task_id"]] not in seen:
            seen.add(code_of[task["task_id"]])
            first.append(task)
    return first


def held_problems(conn, pv: int, allowed: list[int] = ()) -> list[str]:
    """held 보호 (실험 탭 1.4): held 문항이 열람 기록에 있거나 이미 풀이로 만들어졌으면 문제.
    allowed 실험(함께 만든 held 묶음)의 풀이는 셈에서 뺌 — 묶음을 나눠 시작하거나 다시 run 할 때."""
    seen, run = conn.execute(
        """SELECT (SELECT count(DISTINCT e.task_id) FROM sa_task_exposures e JOIN sa_tasks k USING (task_id)
                     JOIN sa_templates t USING (template_id) WHERE t.pack_version_id=%s AND t.split='held'),
                  (SELECT count(DISTINCT r.task_id) FROM sa_trials r JOIN sa_tasks k USING (task_id)
                     JOIN sa_templates t USING (template_id) WHERE t.pack_version_id=%s AND t.split='held'
                       AND r.experiment_id <> ALL(%s))""",
        (pv, pv, list(allowed))).fetchone()
    return [f"held 문항 열람 기록 {seen}개"] * bool(seen) + [f"held 문항 풀이 {run}개"] * bool(run)


def check_held_before_run(conn, experiments: list[int]) -> None:
    """held 실험 시작 직전 재검사 (생성 뒤 생긴 열람·다른 held 풀이). 문제가 있으면 하나도 시작하지 않음.
    shortcut: 스크립트 밖에서 /run 을 부르면 이 검사를 건너뜀. 완전한 보호는 engine/lock.py 에서 (별도 결정)."""
    pv = pack_version_id(conn)
    if problems := held_problems(conn, pv, experiments):
        raise SystemExit("held 실험을 시작하지 않습니다: " + ", ".join(problems))


def existing_experiment(conn, key: str, want: dict) -> dict | None:
    """같은 사용자가 같은 키로 이미 만든 실험. 상태 파일을 잃은 뒤 다시 create 할 때 409 대신 그 실험을 돌려줌
    (plan-proposal 의 as_of 가 매번 바뀌어 같은 키의 요청 해시가 달라지기 때문).
    want(에이전트·자리·팩·반복·후보·문항)가 다르면 API 처럼 같은 키·다른 요청 → SystemExit."""
    row = conn.execute(
        """SELECT e.experiment_id, e.status, e.agent_version_id, e.slot_id, e.pack_version_id, e.reps,
                  (SELECT array_agg(candidate_id ORDER BY candidate_id) FROM sa_experiment_candidates c
                    WHERE c.experiment_id=e.experiment_id),
                  (SELECT array_agg((t->>'task_id')::bigint) FROM jsonb_array_elements(e.plan->'tasks') t)
             FROM sa_create_keys k JOIN sa_experiments e USING (experiment_id)
            WHERE k.user_id=%s AND k.create_key=%s""", (int(os.environ["SLOTAGENT_USER_ID"]), key)).fetchone()
    if row is None:
        return None
    got = dict(zip(("agent_version_id", "slot_id", "pack_version_id", "reps", "candidate_ids", "task_ids"), row[2:], strict=True))
    if got != want:
        diff = sorted(k for k in want if got[k] != want[k])
        raise SystemExit(f"같은 키({key})로 만든 실험 {row[0]} 과 요청이 다릅니다: {diff}")
    return {"experiment_id": row[0], "status": row[1]}


def create(client, reg: dict, labels: list[str], *, tasks_per_type: str, reps: int, budget_krw: int,
           expected_tasks: int | None, key: str, split: str = "dev", held_allowed: list[int] = ()) -> dict:
    """plan-proposal 로 사전 등록을 받고 plan.tasks 만 그 split 문항으로 바꿔 저장 (→ plan.proposal.edited).
    held 는 열람·풀이 기록이 하나라도 있으면 만들지 않음(held_allowed 실험의 풀이는 뺌). expected_tasks=None 이면 개수 검사 안 함."""
    ids = [reg["candidates"][label] for label in labels]
    with connect() as conn:
        pv = pack_version_id(conn)
        codes = [t["code"] for t in read(PACK / "pack.json")["templates"] if t["split"] == split]
        tasks = stage_tasks(conn, pv, codes, tasks_per_type == "first", split)
        want = {"agent_version_id": reg["agent_version_id"], "slot_id": reg["slot_id"], "pack_version_id": pv,
                "reps": reps, "candidate_ids": sorted(ids), "task_ids": [t["task_id"] for t in tasks]}
        if (found := existing_experiment(conn, key, want)) is not None:
            print(f"실험 {found['experiment_id']} ({found['status']}): 같은 키로 이미 만든 실험을 다시 씀")
            return found
        if split == "held" and (problems := held_problems(conn, pv, held_allowed)):
            raise SystemExit("held 를 쓸 수 없습니다: " + ", ".join(problems))
    if expected_tasks is not None and len(tasks) != expected_tasks:
        raise SystemExit(f"문항 수가 {len(tasks)}개 (기대 {expected_tasks}). 팩 버전을 확인하세요.")
    request = {"agent_version_id": reg["agent_version_id"], "slot_id": reg["slot_id"], "pack_version_id": pv,
               "candidate_ids": ids, "split": split, "reps": reps, "budget_krw": budget_krw}
    proposal = call(client, "POST", "/api/experiments/plan-proposal", request)
    prereg, plan = proposal["prereg"], {**proposal["plan"], "tasks": tasks}
    reasons = prereg["outcome_rules"]["env_error_reasons"]
    if EXTRA_ENV_REASON not in reasons:
        reasons.append(EXTRA_ENV_REASON)
    prereg["max_env_retries"] = ENV_RETRIES
    if split == "held" and DROP_REGRESSION_LIMIT:
        prereg.pop("regression_limit", None)
    if split == "held":   # 사전 등록 4절 최소 판별 차이. 판정에는 안 들어가고 리포트에만 (prereg 계약 pilot_reporting)
        prereg.setdefault("pilot_reporting", {})["detectable_difference"] = dict(HELD_DETECTABLE)
    out = call(client, "POST", "/api/experiments", {
        "agent_version_id": reg["agent_version_id"], "slot_id": reg["slot_id"], "pack_version_id": pv,
        "reps": reps, "budget_krw": budget_krw, "prereg": prereg, "plan": plan, "candidates": ids,
        "proposal": {"request": request, "as_of": proposal["as_of"]}, "idempotency_key": key})
    print(f"실험 {out['experiment_id']} ({out['status']}): 문항 {len(tasks)}개 × 후보 {len(ids)} × {reps}회"
          f" = {len(tasks) * len(ids) * reps}시행, 예산 {budget_krw}원, 2차 지표 {prereg['secondary_metrics']}")
    return out


def cmd_create(args) -> int:
    st = state()
    if f"{args.stage}_experiment_id" in st:
        print(f"{args.stage} 실험 이미 있음:", st[f"{args.stage}_experiment_id"])
        return 0
    if "candidates" not in st:
        raise SystemExit("먼저 register")
    if args.stage == "main" and not args.budget:
        raise SystemExit("본 실행은 --budget 이 필요합니다 (cost 명령의 제안값)")
    conf = STAGES[args.stage]
    out = create(api(), st, ["A", "S", "B"], tasks_per_type="first" if args.stage == "gate" else "all",
                 reps=conf["reps"], budget_krw=args.budget or GATE_BUDGET_KRW, expected_tasks=conf["tasks"],
                 key=f"{TAG}-{args.stage}-{st['agent_version_id']}")
    save(**{f"{args.stage}_experiment_id": out["experiment_id"]})
    return 0


def experiment(stage: str) -> int:
    key = f"{stage}_experiment_id"
    if key not in state():
        raise SystemExit(f"먼저 create --stage {stage}")
    return state()[key]


def cmd_run(args) -> int:
    print(call(api(), "POST", f"/api/experiments/{experiment(args.stage)}/run"))
    return 0


def cmd_status(args) -> int:
    print(json.dumps(call(api(), "GET", f"/api/experiments/{experiment(args.stage)}/status"),
                     ensure_ascii=False, indent=2))
    return 0


def graded_run(conn, exp: int) -> int:
    """본 채점(initial·regrade) 중 끝난 가장 최근 것. 끝나지 않은 풀이가 있거나 채점이 없으면 SystemExit.
    calibration 채점은 풀이가 다 끝나기 전에도 끝날 수 있어 보지 않음."""
    pending = conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status IN ('pending','running')",
                           (exp,)).fetchone()[0]
    if pending:
        raise SystemExit(f"끝나지 않은 풀이 {pending}개가 있습니다. 풀이·채점이 끝난 뒤 다시.")
    status, cancelled = conn.execute(
        "SELECT status,(SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status='cancelled') "
        "FROM sa_experiments WHERE experiment_id=%s", (exp, exp)).fetchone()
    if status in ("stopped", "failed") or cancelled:
        raise SystemExit(f"실험이 {status} 이고 취소된 풀이가 {cancelled}개입니다. 관문 근거로 쓸 수 없습니다.")
    # 전체 범위(upto_batch_no 없음) 채점만. 중간 범위 채점은 관문 근거가 아님.
    run = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s AND finished_at IS NOT NULL "
                       "AND upto_batch_no IS NULL AND purpose IN ('initial','regrade') "
                       "ORDER BY grading_run_id DESC LIMIT 1", (exp,)).fetchone()
    if run is None:
        raise SystemExit("본 채점(initial·regrade, 전체 범위)이 아직 안 끝났습니다 (워커 --grade).")
    return run[0]   # 범위 안 풀이가 모두 채점돼야 끝남(finished_at)은 DB trg_grading_runs 가 보장


def judge_bad(conn, run: int) -> tuple[int, int]:
    """판정기 형식 오류 표 수, 전체 표 수. pack_judge 는 표 전체를 JSON 으로 quote 칸에 저장하고
    파싱 실패는 그 안의 quote 키를 'invalid_judge_response' 로 둠. 판정기를 쓰는 채점인데 표가 0개면 SystemExit."""
    bad, votes, judge = conn.execute(
        "SELECT count(*) FILTER (WHERE quote::jsonb->>'quote'='invalid_judge_response'), count(*), "
        "(SELECT judge_model FROM sa_grading_runs WHERE grading_run_id=%s) FROM sa_llm_votes WHERE grading_run_id=%s",
        (run, run)).fetchone()
    if judge is not None and not votes:
        raise SystemExit(f"채점 실행 {run} 은 판정기({judge})를 쓰는데 판정 표가 0개입니다.")
    return bad, votes


def gate_numbers(conn, exp: int) -> dict:
    """관문 멈춤 기준 (실험 탭 6.3). 풀이·본 채점이 안 끝났으면 SystemExit."""
    run = graded_run(conn, exp)
    total, env = conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE run_outcome='env_error') FROM sa_effective_trials "
        "WHERE experiment_id=%s", (exp,)).fetchone()
    undecidable = conn.execute(
        "SELECT count(*) FILTER (WHERE judge_status='undecidable' OR grade_status='grader_error') "
        "FROM sa_trial_grades WHERE grading_run_id=%s", (run,)).fetchone()[0]
    bad, votes = judge_bad(conn, run)
    return {"trials": total, "env_error": env, "undecidable": undecidable, "judge_votes": votes, "judge_bad": bad,
            "excluded_rate": (undecidable + env) / total if total else 1.0,
            "judge_bad_rate": bad / votes if votes else 0.0}


def search_record(conn, exp: int) -> list[tuple]:
    """S 검색 기록 (가이드 5절): 후보별 풀이 수, 검색 호출 수, 검색 없는 풀이, 빈 결과, 누적 노출 도구 수.
    최종 유효 풀이(sa_effective_trials: 환경 오류 재실행은 마지막 것만)의 지금 시도(attempt) span 만 셈."""
    return conn.execute(
        """SELECT ec.label, count(DISTINCT t.trial_id),
                  count(s.span_id),
                  count(DISTINCT t.trial_id) FILTER (WHERE NOT EXISTS (
                      SELECT 1 FROM sa_spans x WHERE x.trial_id=t.trial_id AND x.attempt=t.attempt AND x.name='search_tools')),
                  count(s.span_id) FILTER (WHERE jsonb_array_length(coalesce(s.attributes->'tool_search.found','[]'))=0),
                  coalesce(sum(jsonb_array_length(coalesce(s.attributes->'tool_search.loaded','[]'))), 0)
             FROM sa_effective_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             LEFT JOIN sa_spans s ON s.trial_id=t.trial_id AND s.attempt=t.attempt AND s.name='search_tools'
            WHERE ec.experiment_id=%s GROUP BY ec.label ORDER BY ec.label""", (exp,)).fetchall()


def unsupported(conn, exp: int) -> list[tuple]:
    """후보별 unsupported_task_query 를 한 번이라도 받은 풀이 수 / 전체 (실험 탭 8.7 의심 사례 표시용)."""
    return conn.execute(
        """SELECT ec.label, count(DISTINCT t.trial_id) FILTER (WHERE EXISTS (
                      SELECT 1 FROM sa_spans x WHERE x.trial_id=t.trial_id AND x.attempt=t.attempt AND x.kind='tool'
                         AND x.tool_result LIKE '%%unsupported_task_query%%')),
                  count(DISTINCT t.trial_id)
             FROM sa_effective_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE ec.experiment_id=%s GROUP BY ec.label ORDER BY ec.label""", (exp,)).fetchall()


def cmd_gate_check(_args) -> int:
    exp = experiment("gate")
    with connect() as conn:
        g = gate_numbers(conn, exp)
        search, unsup = search_record(conn, exp), unsupported(conn, exp)
    print(f"풀이 {g['trials']}개: 환경 오류 {g['env_error']}, 판정 불가·채점 오류 {g['undecidable']}"
          f" → {g['excluded_rate']:.1%} (기준 5%)")
    print(f"판정 표 {g['judge_votes']}개 중 형식 오류 {g['judge_bad']} → {g['judge_bad_rate']:.1%} (기준 3%)")
    print("검색 기록 (후보, 풀이, 검색 호출, 검색 안 한 풀이, 빈 결과 호출, 누적 노출 도구):")
    for row in search:
        print("  ", row)
    print("unsupported_task_query 받은 풀이 (후보, 풀이 수, 전체):")
    for row in unsup:
        print("  ", row)
    s_row = next((r for r in search if r[0] == "S"), None)
    if s_row is None or s_row[2] == 0:
        print("주의: S 의 search_tools span 이 없습니다 — 검색 기록이 저장되는지 확인하세요.")
    stop = g["excluded_rate"] > 0.05 or g["judge_bad_rate"] > 0.03
    print("멈춤: 원인 확인 전 본 실행 금지" if stop else "통과: 본 실행 가능")
    return 1 if stop else 0


def cost_per_trial(conn, exp: int) -> list[tuple]:
    """후보별 (라벨, 논리적 풀이 수, 비용 합, 입력·출력 토큰 합, 비용 없는 실행 수). 합은 환경 오류 재실행까지 포함 —
    최종 유효 풀이 수로 나누면 재시도 비용이 든 풀이당 값. cost_krw 가 NULL 인 실행은 비용 합에서 빠지므로
    비용 없는 실행 수가 0 이 아니면 그 값은 덜 센 것."""
    return conn.execute(
        """SELECT ec.label, (SELECT count(*) FROM sa_effective_trials e
                              WHERE e.experiment_candidate_id=ec.experiment_candidate_id),
                  sum(t.cost_krw), sum(t.in_tokens), sum(t.out_tokens), count(*) FILTER (WHERE t.cost_krw IS NULL)
             FROM sa_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE ec.experiment_id=%s AND t.status IN ('finished','error')
            GROUP BY ec.label, ec.experiment_candidate_id ORDER BY ec.label""", (exp,)).fetchall()


def cmd_cost(_args) -> int:
    exp = experiment("gate")
    with connect() as conn:
        rows = [r for r in cost_per_trial(conn, exp) if r[1]]
        graded_run(conn, exp)  # 미완료 관문의 일부 채점 비용으로 전체 예산을 작게 잡지 않는다.
        judge_rows = conn.execute(
            "SELECT ec.label,coalesce(sum(l.cost_krw),0) FROM sa_experiment_candidates ec "
            "LEFT JOIN sa_trials t USING (experiment_candidate_id) "
            "LEFT JOIN sa_cost_ledger l ON l.ref_id=t.trial_id AND l.source='judge' AND l.experiment_id=ec.experiment_id "
            "WHERE ec.experiment_id=%s GROUP BY ec.label", (exp,),
        ).fetchall()
        missing_judge_cost = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM sa_llm_votes v JOIN sa_trials t USING (trial_id) "
            "WHERE t.experiment_id=%s AND NOT EXISTS (SELECT 1 FROM sa_cost_ledger l "
            "WHERE l.source='judge' AND l.ref_id=t.trial_id AND l.experiment_id=t.experiment_id))", (exp,),
        ).fetchone()[0]
    if not rows:
        raise SystemExit("관문 시행 비용이 아직 없습니다.")
    if missing := {label: m for label, *_, m in rows if m}:
        raise SystemExit(f"비용이 기록되지 않은 실행이 있어 예산을 제안하지 않습니다 (후보별 개수 {missing}). 원인 확인 뒤 다시.")
    if missing_judge_cost:
        raise SystemExit("판정 투표의 비용 기록이 없어 예산을 제안하지 않습니다.")
    judge_costs = dict(judge_rows)
    per_trial = 0.0
    for label, n, cost, tin, tout, _ in rows:
        cost, tin, tout = float(cost) / n, float(tin or 0) / n, float(tout or 0) / n
        judge_cost = float(judge_costs[label]) / n
        print(f"{label}: 풀이 {n}개, 풀이당 {cost:.1f}원 + 채점 {judge_cost:.1f}원 "
              f"= 합계 {cost + judge_cost:.1f}원 (재실행 포함, 입력 {tin:.0f} / 출력 {tout:.0f} 토큰)")
        per_trial += cost + judge_cost
    main = STAGES["main"]
    budget = int(per_trial * main["tasks"] * main["reps"] * 1.3)   # 후보 합 × 문항 × 반복 × 여유 30%
    print(f"본 실행 예산 제안: {budget}원 (풀이 + 채점 실측 비용, 여유 30% 포함; 실제 비용은 달라질 수 있음)")
    return 0


def cmd_servers(args) -> int:
    # 실험 2 는 이름 태그만 적혀 어떤 빌드였는지 못 가렸음. 재빌드마다 digest 가 달라져 기록값으로만 고정
    if "@sha256:" not in args.image:
        raise SystemExit(f"--image 는 이름@sha256:<digest> 로 고정합니다: {args.image}")
    srv = server()
    # dev8 부터의 연습 서버(pack 8)는 매니페스트 자원으로 version·fixture_hash 만 냄. 없는 칸을 기대하면 시작 전 검사(P-03)에서 모두 막힘
    keys = (("server_id", "version", "fixture_hash", "legacy_fixture_hash", "exercise_fixture_hash")
            if "legacy_fixture_hash" in srv else ("version", "fixture_hash"))
    expect = {k: srv[k] for k in keys}
    config = {"kind": "docker", "scope": TAG, "timeout_sec": 30, "startup_timeout_sec": 60,
              "servers": {server_name(srv): {"image": args.image, "arguments": ["--task-code", "{task_code}"],
                                             "expect_manifest": expect}}}
    out = STATE.with_name("pilot_servers_1205.json")
    out.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print("썼음:", out)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "check", "lock", "gate-check", "cost"):
        sub.add_parser(name)
    sub.add_parser("register").add_argument("--round", type=int, default=1,
                                            help="관문을 새로 할 때 2, 3… (새 상태 파일과 함께). 1 은 복구")
    for name in ("run", "status"):
        sub.add_parser(name).add_argument("--stage", choices=list(STAGES), required=True)
    create_ = sub.add_parser("create")
    create_.add_argument("--stage", choices=list(STAGES), required=True)
    create_.add_argument("--budget", type=int, help="본 실행 예산(원)")
    sub.add_parser("servers").add_argument("--image", required=True, help="② 가 재검증한 이미지, 이름@sha256:<digest> 만")
    args = parser.parse_args(argv)
    return globals()["cmd_" + args.cmd.replace("-", "_")](args)


if __name__ == "__main__":
    raise SystemExit(main())
