"""① 끝난 비교의 연습(dev) 문항 실패로 고친 후보 초안 만들기. 본체는 orchestrator.improve.

POST /api/experiments/{id}/drafts   처음 부르면 만들기 시작, 다시 부르면 상태나 결과

저장·등록하지 않음. 화면에서 사람이 확인하고 초안의 register 값을 후보 등록 API 로 보내야 후보가 됨.
같은 채점 실행으로는 한 번만 만듦 (모델 비용). 최종 평가(held) 문항 기록은 읽지 않음.
모델이 쓴 이유 글은 연습 문항의 정답이 섞일 수 있어 돌려주지 않음.
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from fastapi import APIRouter, Request

from slotagent.api import eng_limits
from slotagent.api.eng_experiments import ExperimentId, _check_owner
from slotagent.common.checks import CheckError
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import ProviderModel
from slotagent.orchestrator import improve

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/experiments")
NAMES = {"promote": "못 찾은 도구를 처음부터 보이기", "describe": "도구 설명 고치기"}
KEEP = 200

# shortcut: 결과를 API 프로세스 메모리에만 둠. 다시 켜면 다시 만들고, API 를 여러 프로세스로 띄우면 DB 표로 옮길 것
_jobs: dict[int, dict] = {}
_lock = Lock()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="drafts")


def _view(conn, slot_id: int, drafts: list[dict]) -> list[dict]:
    """화면에 보일 칸만. changes = 바뀐 도구 설명의 전·후, shown = 처음부터 보이게 한 도구, check = 채점 항목 이름이 들어간 도구."""
    labels = {r[0] for r in conn.execute("SELECT label FROM sa_candidates WHERE slot_id=%s", (slot_id,)).fetchall()}
    out = []
    for d in drafts:
        row = {"label": d["label"], "method": d["method"], "status": d["status"], "changes": [], "shown": [],
               "check": sorted(name for name, keys in d.get("leaked_keys", {}).items() if keys), "register": None}
        if d["status"] == "draft":
            new = d["component_spec"]
            old = conn.execute("SELECT component_spec FROM sa_candidates WHERE candidate_id=%s", (d["source_id"],)).fetchone()[0]
            before = {t["name"]: t["description"] for t in old["tools"]}
            row["changes"] = [{"tool": t["name"], "before": before[t["name"]], "after": t["description"]}
                              for t in new["tools"] if t["description"] != before[t["name"]]]
            row["shown"] = sorted(set(new.get("search", {}).get("always_loaded", []))
                                  - set(old.get("search", {}).get("always_loaded", [])))
            stem = f"{d['label']}-{d['method']}"[:13]
            label = next(x for x in (stem, *(f"{stem}{n}" for n in range(2, len(labels) + 3))) if x not in labels)
            labels.add(label)
            row["register"] = {"label": label, "name": f"{d['label']} 개선: {NAMES[d['method']]}", "component_spec": new,
                               "idempotency_key": canonical_hash({"run": d["grading_run_id"], "spec": new})}
        out.append(row)
    return out


def _work(connect, run_id: int, experiment_id: int, slot_id: int, model, provider: str, model_name: str) -> None:
    try:
        with connect() as conn:
            drafts = improve.drafts_for_experiment(conn, model, experiment_id=experiment_id, provider=provider, model_name=model_name)
            job = {"status": "done", "drafts": _view(conn, slot_id, drafts)}
    except Exception as e:   # 뒤에서 도는 일이라 여기서 안 잡으면 화면이 끝없이 기다림
        log.error("draft generation failed: experiment=%s error=%s", experiment_id, type(e).__name__)
        job = {"status": "failed", "drafts": []}
    with _lock:
        _jobs[run_id] = job


@router.post("/{experiment_id}/drafts")
def drafts_route(request: Request, experiment_id: ExperimentId):
    with request.app.state.connect() as conn:
        eng_limits.check_result_access(conn, _check_owner(conn, experiment_id), experiment_id)   # 결과를 볼 수 있을 때만
        status, slot_id, version_id = conn.execute(
            "SELECT status, slot_id, agent_version_id FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()
        if status != "done":
            raise CheckError("invalid_spec", ["비교가 끝난 뒤에 고친 후보를 만들 수 있습니다."])
        kinds = [k for (k,) in conn.execute(
            """SELECT c.component_kind FROM sa_experiment_candidates ec JOIN sa_candidates c USING (candidate_id)
               WHERE ec.experiment_id=%s AND ec.role='candidate'""", (experiment_id,)).fetchall()]
        if not kinds or not set(kinds) <= set(improve.EDITABLE_KINDS):
            raise CheckError("invalid_spec", ["도구를 바꾼 후보만 고칠 수 있습니다."])
        if conn.execute(
            """SELECT 1 FROM sa_trials t JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
               WHERE t.experiment_id=%s AND tp.split='dev' LIMIT 1""", (experiment_id,)).fetchone() is None:
            raise CheckError("invalid_spec", ["연습 문항으로 비교한 결과에서만 고친 후보를 만들 수 있습니다. "
                                              "최종 평가 문항으로 고치면 결과를 믿을 수 없습니다."])
        try:
            run_id = improve._last_run(conn, experiment_id)
        except ValueError:
            raise CheckError("invalid_spec", ["채점이 끝난 뒤에 고친 후보를 만들 수 있습니다."]) from None
    model = os.environ.get("SLOTAGENT_CHAT_MODEL", "").strip()
    if not model:
        raise NotImplementedError("SLOTAGENT_CHAT_MODEL 이 없습니다.")
    with _lock:
        job = _jobs.get(run_id)
        if job is None:
            while len(_jobs) >= KEEP and (old := next((k for k, j in _jobs.items() if j["status"] != "running"), None)) is not None:
                del _jobs[old]
            job = _jobs[run_id] = {"status": "running", "drafts": []}
            start = True
        else:
            start = False
            if job["status"] == "failed":   # 실패는 한 번 알리고 지워, 다시 누르면 새로 만듦
                del _jobs[run_id]
    if start:
        _pool.submit(_work, request.app.state.connect, run_id, experiment_id, slot_id, ProviderModel(),
                     os.environ.get("SLOTAGENT_CHAT_PROVIDER", "openai"), model)
    return {**job, "slot_id": slot_id, "agent_version_id": version_id}
