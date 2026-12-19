"""① 기존 에이전트에 로컬 평가 MCP를 붙여 읽기 전용 dev 문항을 push합니다.

backend의 Python 환경으로 실행합니다.
  python ../scripts/eng_agent_connect.py --local-dev --candidate local --task DEPLOY_RELEASE_LINK-001
      --out <결과.jsonl> -- <실행 파일> <고정 인자> {mcp_url} {prompt}

로컬 팩 소스와 읽기 전용 dev 규칙 채점을 사용합니다. --pack <문항 파일.json>을 주면 고객이 지정한 MCP 서버와 문항을 씁니다
(파일 모양은 engine/eng_stdio_pack.py). CLI가 실패하거나 제출 없이 끝났을 때
출력 끝부분을 결과 파일에 기록하려면 --capture-cli-output을 추가합니다.

{prompt}는 한 argv 항목 전체를 차지하거나 생략해 stdin으로 받습니다.
어댑터는 SLOTAGENT_MCP_URL과 SLOTAGENT_MCP_TOKEN으로 서버 주소·Bearer 값을 받고
매번 새 대화로 실행해야 합니다. 토큰은 명령 인자나 결과 파일로 전달하지 않습니다.

모델 호출·비용까지 보려면 --model-upstream <업체 API 주소, 버전까지> --model <이름> --model-key-env <키 환경 변수 이름>을 더합니다.
에이전트의 모델 주소를 SLOTAGENT_MODEL_URL(Anthropic·Gemini 자체 방식은 버전을 뺀 SLOTAGENT_MODEL_ROOT), 키를 SLOTAGENT_MODEL_KEY 로 두면 중계가 기록합니다. 실제 키는 에이전트에 주지 않습니다.
에이전트가 정해 둔 환경 변수 이름이 따로 있으면 --agent-env OPENAI_API_BASE={model_url} 처럼 이름만 맞춥니다.
PC의 환경 변수는 실행에 필요한 것(_HOST_ENV)만 넘깁니다. 에이전트에 더 필요한 값은 --agent-env 로 직접 줍니다.
중계는 업체가 실행하는 도구(웹 검색 등)가 든 요청을 거절하므로 에이전트 설정에서 꺼야 합니다.
쓸 수 있는 값: {mcp_url} {mcp_token} {model_url} {model_root} {model_key}

역할이 여러 개인 에이전트는 --roles <역할.json> 을 더하면 역할마다 토큰을 하나씩 더 줍니다: SLOTAGENT_MCP_TOKEN_<역할>,
SLOTAGENT_MODEL_KEY_<역할> (이름은 대문자, 자리 표시는 {mcp_token_<역할>} {model_key_<역할>}). 역할별 MCP 연결에 그 토큰을 쓰면
관문이 그 역할 도구만 보여 주고 누가 불렀는지 기록합니다. 공용 토큰으로 온 호출은 "미확인"입니다.

--container-image <이미지> 를 주면 CLI 를 저장소·평가팩이 안 보이는 컨테이너에서 실행합니다(engine/eng_agent_container.py).
설정 파일은 --container-file 로 넣고 명령에서는 /agent/<파일 이름> 으로 적습니다. 인터넷이 막히므로 모델 중계가 필요합니다.
안 주면 호스트에서 바로 실행해 CLI 가 팩의 정답을 읽을 수 있습니다. 결과의 isolation 이 none 이고 비교·순위에 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]

from slotagent.common.llm import Price  # noqa: E402
from slotagent.engine.eng_agent_container import AgentContainer, ContainerError  # noqa: E402
from slotagent.engine.eng_agent_push import local_gateway, push_args, run_push  # noqa: E402
from slotagent.engine.eng_gateway import (  # noqa: E402
    _READ_INVENTORY,
    Gateway,
    ReadOnlyPack,
    TrialKey,
    check_handoff,
    check_memo,
    check_roles,
)
from slotagent.engine.eng_image_check import check_image  # noqa: E402
from slotagent.engine.eng_model_relay import ModelRelay  # noqa: E402
from slotagent.engine.eng_stdio_pack import StdioPack  # noqa: E402
from slotagent.engine.loop import Dependencies, ToolEnvironmentError, run_agent  # noqa: E402
from slotagent.engine.write_proxy import SUBMIT, ToolExecutionError  # noqa: E402
from slotagent.grading.eng_rules import submitted_seq  # noqa: E402

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review4"
class _GatewayModel:
    def __init__(self, model, names):
        self.model, self.names, self.is_fake = model, names, model.is_fake

    def chat(self, **request):
        request["tools"] = [tool for tool in request["tools"] if tool["function"]["name"] in self.names]
        return self.model.chat(**request)


async def run_baseline(gateway: Gateway, key: TrialKey, snapshot: dict, seed: int, model, prereg: dict) -> dict:
    """기준형 A의 루프를 로컬 읽기·제출 도구 구성으로 실행합니다."""
    if any(tool["access"] == "write" for tool in gateway.pack.tools):
        raise ValueError("기준형 비교는 조회 구성만 지원합니다.")
    if gateway.strict_tools:
        raise ValueError("기준형은 원래 도구 모양으로만 실행합니다.")
    timeout = snapshot["runtime"]["timeout_sec"]
    async with gateway.open(key, timeout_sec=timeout) as trial:
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {trial.credential}"},
                                     trust_env=False) as http:
            async with streamable_http_client(gateway.url, http_client=http) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    advertised = {tool.name for tool in (await client.list_tools()).tools}
                    if advertised != set(trial.allowed) | {SUBMIT}:
                        raise RuntimeError("기준형과 게이트웨이의 도구 목록이 다릅니다.")
                    loop = asyncio.get_running_loop()

                    def call(name, arguments, seconds=None):
                        remaining = trial.remaining_sec()
                        if seconds is not None:
                            remaining = min(remaining, seconds)
                        if remaining <= 0:
                            raise TimeoutError
                        future = asyncio.run_coroutine_threadsafe(client.call_tool(name, arguments), loop)
                        try:
                            return future.result(timeout=remaining)
                        except TimeoutError:
                            future.cancel()
                            raise

                    def read_via_gateway(name, arguments, seconds):
                        result = call(name, arguments, seconds)
                        if result.is_error:
                            raise ToolExecutionError(result.content[0].text)
                        return result.content[0].text

                    def solve():
                        snap = copy.deepcopy(snapshot)
                        snap["tools"] = list(trial.allowed.values())
                        snap["write_tools"] = []
                        deps = Dependencies(_GatewayModel(model, advertised), read_via_gateway)
                        trace = run_agent(snap, trial.task["prompt"], seed, deps, prereg=prereg).trace
                        # 루프 내장 도구나 정의 없는 호출도 게이트웨이와 같은 실행 진단에 남깁니다.
                        trial.rejected_calls.extend(
                            {"name": span["name"], "reason": "tool_not_allowed"}
                            for span in trace["spans"]
                            if span["kind"] == "tool" and span["name"] not in advertised
                            and trial.credential not in span["name"]
                        )
                        if trace["run_outcome"] != "completed":
                            return trace["outcome_reason"]
                        if trace["final_answer"] and submitted_seq(trace, trace["final_answer"]):
                            result = call(SUBMIT, {"answer": json.loads(trace["final_answer"])})
                            if result.is_error:
                                if json.loads(result.content[0].text).get("error") == "attempt_expired":
                                    return "timeout_wall_clock"
                                raise ToolEnvironmentError()
                        return None

                    trial.start()
                    try:
                        reason = await asyncio.to_thread(solve)
                    except TimeoutError:
                        reason = "timeout_wall_clock"
                    except ToolEnvironmentError as exc:
                        reason = exc.reason
                    finally:
                        trial.close()
        result = trial.result(termination_reason=reason, sealed=True)   # 우리 루프는 관문 도구만 부름
        # 외부 CLI의 프로세스 기동 시간과 달리 기준형은 연결 준비 뒤 실행을 잽니다.
        result["time_basis"] = "baseline_start_to_submission" if result["submitted"] else "baseline_start_to_end"
        return result


async def _main(args):
    # 한 결과 파일은 같은 비교입니다. 도구 모양이 다른 시행이 섞이면 차이가 에이전트 탓인지 알 수 없습니다.
    if args.out.exists() and any(json.loads(line).get("strict_tools", False) != args.strict_tools
                                 for line in args.out.read_text(encoding="utf-8").splitlines() if line.strip()):
        raise ValueError("--strict-tools 설정이 다른 시행이 든 결과 파일입니다. 비교할 에이전트는 모두 켜거나 모두 끄세요.")
    pack = StdioPack(args.pack) if args.pack else ReadOnlyPack(PACK.with_name(args.pack_version), writes=args.writes)
    codes = list(dict.fromkeys(args.task))
    if pending := [code for code in codes if code in getattr(pack, "always_pending", ())]:
        print(f"경고: 주소 서버라 정확한 값 조건을 판정하지 않아 맞게 풀어도 보류(data_not_frozen)되는 문항. 성공률을 내지 마세요: {', '.join(pending)}",
              file=sys.stderr)
    for code in codes:
        push_args(args.command, pack.task(code)["prompt"], "http://127.0.0.1/mcp",
                  container=args.container_image is not None)
    roles = json.loads(args.roles.read_text(encoding="utf-8")) if args.roles else None
    check_roles(roles, {tool["name"] for tool in pack.tools})   # 시행을 시작하기 전에 거절
    handoff = json.loads(args.handoff_tools.read_text(encoding="utf-8")) if args.handoff_tools else None
    check_handoff(handoff, {tool["name"] for tool in pack.tools})
    memo = json.loads(args.memo_tools.read_text(encoding="utf-8")) if args.memo_tools else None
    check_memo(memo, {tool["name"] for tool in pack.tools})
    relay = None
    if args.model_upstream:
        price = Price(*args.price_krw_per_1k) if args.price_krw_per_1k else None
        relay = ModelRelay(args.model_upstream, os.environ[args.model_key_env], args.model, price=price)
    if args.container_image is None:
        print("경고: 격리 없이 실행합니다. CLI 가 평가팩의 정답을 읽을 수 있어 연결 확인용으로만 쓰세요(--container-image).",
              file=sys.stderr)
    leak = await asyncio.to_thread(check_image, args.container_image, args.container_file) if args.container_image else None
    if leak and not leak["clean"]:
        print(f"경고: 이미지나 설정 파일에서 평가팩 흔적 {leak['found_files']}개, 못 읽은 압축 파일 {leak['unread_files']}개를 찾았습니다. "
              "이 시행은 순위에 넣지 마세요(결과의 isolation.leak_check).", file=sys.stderr)
    async with local_gateway(pack, relay, strict_tools=args.strict_tools) as gateway:
        with (AgentContainer(args.container_image, urlsplit(gateway.url).port, args.container_file) if args.container_image
              else nullcontext()) as container, args.out.open("a", encoding="utf-8") as out:
            if container is not None:
                if container.image_id != leak["image_id"]:
                    raise ValueError("검사한 이미지와 실행할 이미지가 다릅니다.")
                container.evidence["leak_check"] = leak
            for code in codes:
                for rep in range(1, args.reps + 1):
                    row = await run_push(gateway, TrialKey(args.candidate, code, rep), args.command, args.timeout,
                                         capture_cli_output=args.capture_cli_output, hide_env=args.model_key_env,
                                         agent_env=dict(item.split("=", 1) for item in args.agent_env), roles=roles,
                                         container=container, handoff=handoff, memo=memo)
                    out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                    out.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-dev", action="store_true", required=True, help="로컬 소스 기반 dev 점검을 실행")
    parser.add_argument("--capture-cli-output", action="store_true", help="실패·미제출 시 stdout·stderr 끝부분을 JSONL에 기록")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--task", action="append", required=True, help="문항 code. 여러 번 지정 가능")
    parser.add_argument("--pack", type=Path, help="고객 문항 파일. 없으면 우리 조회 문항")
    parser.add_argument("--pack-version", choices=list(_READ_INVENTORY), default=PACK.name,
                        help="우리 평가팩 버전. 기본 팩은 대부분 쓰기 문항이라 --writes 와 같이 씀. v0.3 은 held 와 자료가 겹쳐 내부 재확인용")
    parser.add_argument("--writes", action="store_true", help="우리 dev 쓰기 문항도 엶. 쓰기는 가로채고 보내지 않음")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-upstream", help="모델 호출을 중계할 업체 주소 (예: https://api.openai.com/v1)")
    parser.add_argument("--model", help="중계가 허용할 모델 이름")
    parser.add_argument("--model-key-env", help="실제 모델 키가 든 환경 변수 이름. 에이전트에는 전달하지 않음")
    parser.add_argument("--price-krw-per-1k", type=Decimal, nargs=2, metavar=("IN", "OUT"))
    parser.add_argument("--agent-env", action="append", default=[], metavar="이름=값", help="에이전트가 쓰는 환경 변수 이름에 연결 값을 넣음")
    parser.add_argument("--roles", type=Path, help="역할 목록 JSON(agent_spec.roles 와 같은 칸, name·tools·final 만 봄). 역할마다 다른 토큰을 줌")
    parser.add_argument("--handoff-tools", type=Path, help="사람이 확인한 넘기기 도구 JSON {agent_version, confirmed_by, "
                        "tools: [{name, description, parameters}]}. 실행 때 이름·설명·인자가 모두 같은 것만 우리 밖 도구 실패에서 뺌")
    parser.add_argument("--memo-tools", type=Path, help="사람이 확인한 메모 도구 JSON {agent_version, image_id, confirmed_by, basis, "
                        "tools:[{name, description, parameters}]}. 격리 + 중계 + 깨끗한 이미지에서만 실패에서 뺌. 정의는 결과의 outside_definitions 에서 봄")
    parser.add_argument("--strict-tools", action="store_true", help="도구를 OpenAI strict 형식으로 보내는 에이전트용. "
                        "strict 로 못 적는 칸은 JSON 글로 받음. 비교할 에이전트는 모두 켜거나 모두 끌 것")
    parser.add_argument("--container-image", help="CLI 를 이 이미지의 격리 컨테이너에서 실행 (미리 받아 둔 이미지)")
    parser.add_argument("--container-file", type=Path, action="append", default=[], metavar="파일",
                        help="컨테이너의 /agent/<파일 이름> 에 읽기 전용으로 넣을 설정 파일. 저장소 안의 파일은 거절")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command.pop(0)
    if args.model_upstream and (not args.model or not os.environ.get(args.model_key_env or "")):
        parser.error("--model-upstream 에는 --model 과 값이 있는 --model-key-env 가 필요합니다.")
    if any(not item.partition("=")[0] or "=" not in item for item in args.agent_env):
        parser.error("--agent-env 는 이름=값 모양이어야 합니다.")
    if args.memo_tools and not (args.model_upstream and args.container_image):
        parser.error("--memo-tools 는 --container-image, --model-upstream 과 같이 씁니다.")
    if args.handoff_tools and not args.model_upstream:
        parser.error("--handoff-tools 는 --model-upstream(모델 중계)과 같이 씁니다.")
    if args.container_file and not args.container_image:
        parser.error("--container-file 은 --container-image 와 같이 씁니다.")
    if args.container_image and not args.model_upstream:
        parser.error("--container-image 는 인터넷을 막으므로 --model-upstream(모델 중계)이 필요합니다.")
    if args.reps < 1:
        parser.error("--reps는 양수여야 합니다.")
    try:
        asyncio.run(_main(args))
    except ToolEnvironmentError as exc:
        parser.exit(1, f"자료 서버를 시작하지 못했습니다: {exc.detail or exc.reason}\n")
    except ContainerError as exc:
        parser.exit(1, f"격리 컨테이너를 준비하지 못했습니다: {exc}\n")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
