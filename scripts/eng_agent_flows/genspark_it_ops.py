"""galaxy 의 Genspark 3-에이전트 (agents/genspark_it_ops, 12/14). 지시문은 그대로, 순서는 README 의 CLI 재현 순서.

조사관(도구) → 검증관(도구 없음) → fix 면 조사관 1회 재조회·검증관 1회 재검증 → 오케스트레이터(도구 없음) 최종 답.
모델은 기준형과 같은 것(Genspark 설정이 비어 있음). 팩 지시문은 주지 않음(올라온 지시문만). 역할 사이 글은 아래 세 줄뿐.
"""

import json
import subprocess

from run_pilot_1205 import ROOT

AGENT = "agents/genspark_it_ops"


def _read(name):
    path = ROOT / AGENT / name
    if path.exists():
        return path.read_text(encoding="utf-8")
    # shortcut: taemin 에 dev 가 아직 안 합쳐져 있으면 origin/dev 판을 읽음. 합친 뒤에는 파일을 씀
    return subprocess.run(["git", "show", f"origin/dev:{AGENT}/{name}"], cwd=ROOT, capture_output=True,
                          check=True, encoding="utf-8").stdout


ROLES = {
    # 최종 역할만 기준형 A 와 같은 제출 경로 (submit_answer·도구 호출 강제, 도구는 submit_answer 만 보임)
    "orchestrator": {"instructions": _read("instructions.orchestrator.md"), "tools": False,
                     "runtime": {"answer_tool": True, "require_tool_call": True}},
    "investigator": {"instructions": _read("instructions.investigator.md"), "tools": True},
    "verifier": {"instructions": _read("instructions.verifier.md"), "tools": False},
}


def _passed(verdict):
    try:
        return json.loads(verdict).get("verdict") == "pass"
    except (ValueError, AttributeError):
        return False   # 형식이 깨진 판정은 통과로 보지 않음 (검증관 지시문: 판단 불가면 fix)


def flow(prompt, ask):
    evidence = ask("investigator", prompt)
    verdict = ask("verifier", f"질문:\n{prompt}\n\n조사관 증거:\n{evidence}", by="investigator")
    if not _passed(verdict):
        evidence = ask("investigator", f"{prompt}\n\n검증관 지적 (1회 재조회):\n{verdict}", by="verifier")
        verdict = ask("verifier", f"질문:\n{prompt}\n\n조사관 증거:\n{evidence}", by="investigator")
    return ask("orchestrator", f"질문:\n{prompt}\n\n조사관 증거:\n{evidence}\n\n검증관 판정:\n{verdict}\n\n"
               "최종 JSON 객체를 submit_answer의 answer 인자로 제출하세요.", by="verifier")
