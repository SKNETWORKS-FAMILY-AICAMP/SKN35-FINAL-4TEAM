"""Run a local, read-only runner check with Codex and an evaluation MCP."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

PROMPT = (
    "Use only the evaluation MCP tools. Call list_deployments, find the latest successful deployment "
    "and call submit_answer with its version and exact finished_at. Do not use the shell or read local files."
)
GATEWAY_TASK = "CONFIG_OVERRIDE_PRECEDENCE-001"
GATEWAY_PROMPT = (
    "Use only the slotagent MCP tools to solve the stdin task. Submit the final JSON object exactly once "
    "via slotagent submit_answer, as its answer argument. Do not use shell commands or local files."
)


def serve_fixture(trial_id: UUID, log: Path) -> None:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("slotagent-runner-check")

    def record(event: str) -> None:
        with log.open("a", encoding="utf-8") as output:
            output.write(json.dumps({"trial_id": str(trial_id), "event": event}) + "\n")

    @server.tool()
    def list_deployments() -> dict:
        """Read the synthetic rollout history for the check."""
        record("list_deployments")
        return {
            "deployments": [
                {"version": "v1.8.4", "status": "failed", "finished_at": "2026-11-22T10:15:00Z"},
                {"version": "v1.8.3", "status": "success", "finished_at": "2026-11-22T09:40:00Z"},
            ],
        }

    @server.tool()
    def submit_answer(version: str, finished_at: str) -> dict:
        """Send the final answer to the evaluation server for this trial."""
        if not version.strip() or not finished_at.strip():
            return {"accepted": False, "trial_id": str(trial_id)}
        record("submit_answer")
        return {"accepted": True, "trial_id": str(trial_id)}

    server.run()


def check_events(log: Path, trial_id: UUID) -> str | None:
    """Require a lookup and a later accepted answer for this trial."""
    if not log.exists():
        return "mcp_lookup_missing"
    saw_lookup = False
    with log.open(encoding="utf-8") as source:
        for line in source:
            event = json.loads(line)
            if event["trial_id"] != str(trial_id):
                continue
            if event["event"] == "list_deployments":
                saw_lookup = True
            elif event["event"] == "submit_answer" and saw_lookup:
                return None
    return "answer_missing" if saw_lookup else "mcp_lookup_missing"


def run_check(executable: str, timeout: float, *, auto_review: bool) -> str | None:
    trial_id = uuid4()
    with TemporaryDirectory(prefix="slotagent-runner-check-") as directory:
        log = Path(directory) / "events.jsonl"
        # shortcut: Pass the trial ID to a local process and read its log until the evaluation API exposes status.
        args = [str(Path(__file__).resolve()), "_serve", str(trial_id), str(log)]
        mcp = f"mcp_servers.evaluation={{command={json.dumps(sys.executable)},args={json.dumps(args)}}}"
        command = [
            executable,
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--color",
            "never",
            "-c",
            mcp,
        ]
        if auto_review:
            command.extend(["-c", 'approvals_reviewer="auto_review"'])
        try:
            result = subprocess.run(
                [*command, PROMPT],
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
        except OSError:
            return "agent_start_failed"
        except subprocess.TimeoutExpired:
            return "agent_timeout"
        if result.returncode:
            return "agent_exit_failed"
        print("에이전트 실행 완료")
        return check_events(log, trial_id)


def check_gateway_result(row: dict) -> str | None:
    """Check evidence collected by the gateway for one locally graded trial."""
    trial_id = row["trial_id"]
    if not trial_id or row["task_code"] != GATEWAY_TASK or row["candidate"] != "codex":
        return "gateway_result_invalid"
    trace = row["trace"]
    if trace.get("trial_id") not in (None, trial_id) or row["grading_mode"] != "dev_rules_only":
        return "gateway_result_invalid"
    print(f"시행 ID: {trial_id}")
    submitted = row["submitted"]
    if type(submitted) is not bool:
        return "gateway_result_invalid"
    if not submitted:
        reason = row["termination_reason"]
        if reason is not None:
            diagnostic = {
                "agent_launch_failed": "agent_start_failed",
                "timeout_wall_clock": "agent_timeout",
                "agent_nonzero_exit": "agent_exit_failed",
            }.get(reason)
            if diagnostic is not None:
                return diagnostic
    if trace.get("run_outcome") == "env_error":
        return "gateway_environment_error"
    if not submitted and row["termination_reason"] is not None:
        return "gateway_result_invalid"
    print("에이전트 실행 완료")
    saw_lookup = any(
        span.get("kind") == "tool" and span.get("name") == "read_workflow_context" for span in trace["spans"]
    )
    if saw_lookup:
        print("평가 MCP 조회 확인")
    elif not trace["spans"]:
        print("평가 도구 호출 기록 없음")
    if not submitted:
        return "answer_missing"
    submission = row["submission"] or {}
    if submission.get("name") != "submit_answer" or submission.get("submission") != "accepted":
        return "answer_missing"
    if not isinstance(row["output"], dict) or json.loads(trace["final_answer"]) != row["output"]:
        return "gateway_result_invalid"
    print("같은 시행의 최종 답 제출 확인")
    if not saw_lookup:
        return "mcp_lookup_missing"
    # These are gateway diagnostic states, not new grading/statistics rules.
    reason = row.get("failure_reason")
    if reason in {"rule_undecidable", "data_not_frozen", "truth_judge_required"}:
        return reason
    # Older gateway records may only carry the flag. An explicit failure reason
    # takes precedence over it.
    if reason is None and row.get("rule_undecidable") is True:
        return "rule_undecidable"
    if row["rule_success"] is not True:
        return "rule_grading_failed"
    print("기존 규칙 채점 통과")
    return None


def inspect_gateway_result(output: Path) -> str | None:
    rows = output.read_text(encoding="utf-8").splitlines()
    if len(rows) != 1:
        return "gateway_result_invalid"
    return check_gateway_result(json.loads(rows[0]))


def run_gateway_check(executable: str, timeout: int, root: Path, output: Path, *, auto_review: bool) -> str | None:
    codex = shutil.which(executable)
    if codex is None:
        return "agent_start_failed"
    launcher = root.resolve() / "scripts" / "eng_agent_connect.py"
    if not launcher.is_file():
        return "gateway_launcher_missing"
    output = output.resolve()
    # The launcher appends results. Reserve a fresh path so old trials cannot pass this check.
    output.open("x", encoding="utf-8").close()
    with TemporaryDirectory(prefix="slotagent-gateway-check-") as directory:
        command = [
            sys.executable,
            str(launcher),
            "--local-dev",
            "--capture-cli-output",
            "--candidate",
            "codex",
            "--task",
            GATEWAY_TASK,
            "--timeout",
            str(timeout),
            "--out",
            str(output),
            "--",
            str(Path(codex).resolve()),
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "-s",
            "read-only",
            "-C",
            directory,
            "-c",
            "mcp_servers.slotagent.url={mcp_url}",
            "-c",
            "mcp_servers.slotagent.bearer_token_env_var=SLOTAGENT_MCP_TOKEN",
        ]
        if auto_review:
            command.extend(["-c", 'approvals_reviewer="auto_review"'])
        completed = subprocess.run([*command, GATEWAY_PROMPT], cwd=launcher.parents[1] / "backend", check=False)
    print(f"결과 JSONL: {output}")
    if completed.returncode:
        return "gateway_run_failed"
    return inspect_gateway_result(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    check = commands.add_parser("check")
    check.add_argument("--codex", default="codex", help="path to the Codex CLI")
    check.add_argument("--timeout", type=int, default=120, choices=range(1, 301), metavar="1-300")
    check.add_argument("--auto-review", action="store_true", help="use Codex's built-in approval reviewer")
    check.add_argument("--gateway-root", type=Path, help="checkout containing scripts/eng_agent_connect.py")
    check.add_argument("--output", type=Path, help="new JSONL path for the gateway result")
    inspect = commands.add_parser("inspect", help="verify an existing single-trial gateway JSONL")
    inspect.add_argument("result", type=Path)
    serve = commands.add_parser("_serve")
    serve.add_argument("trial_id", type=UUID)
    serve.add_argument("log", type=Path)
    args = parser.parse_args()
    if args.action == "_serve":
        serve_fixture(args.trial_id, args.log)
        return 0

    mode = "inspect" if args.action == "inspect" else ("gateway" if args.gateway_root else "fixture")
    if args.action == "check" and (args.gateway_root is None) != (args.output is None):
        parser.error("--gateway-root and --output must be used together")
    try:
        if mode == "inspect":
            failure = inspect_gateway_result(args.result)
        elif mode == "gateway":
            failure = run_gateway_check(
                args.codex, args.timeout, args.gateway_root, args.output, auto_review=args.auto_review
            )
        else:
            failure = run_check(args.codex, args.timeout, auto_review=args.auto_review)
    except FileExistsError:
        parser.exit(1, "check 실패: 새 JSONL 경로를 지정해 주세요.\n")
    except (ValueError, TypeError, KeyError, OSError):
        failure = "mcp_log_invalid"
    if mode == "fixture" and failure in (None, "answer_missing"):
        print("평가 MCP 조회 확인")
    if failure is None:
        if mode == "fixture":
            print("같은 시행의 최종 답 제출 확인")
        print("check 통과")
        return 0
    pending_messages = {
        "rule_undecidable": "최종 답은 접수됐지만 조건을 확정할 수 없어 판정을 보류했습니다.",
        "data_not_frozen": "최종 답은 접수됐지만 자료가 고정되지 않아 판정을 보류했습니다.",
        "truth_judge_required": "규칙 채점 후 판정기 평가가 남아 있습니다.",
    }
    if failure in pending_messages:
        status = "판정 대기" if failure == "truth_judge_required" else "보류"
        print(f"check {status} [{failure}] {pending_messages[failure]}")
        return 2
    messages = {
        "gateway_environment_error": "평가 환경 오류: 에이전트 실행 기록을 확인해 주세요.",
        "agent_start_failed": "에이전트 실행 실패: Codex CLI 경로를 확인해 주세요.",
        "agent_timeout": "에이전트 실행 시간 초과",
        "agent_exit_failed": "에이전트 실행 오류: codex login으로 로그인한 뒤 실행 설정을 확인해 주세요.",
        "mcp_lookup_missing": "평가 MCP 조회 미확인: MCP 연결과 도구 호출 승인을 확인해 주세요.",
        "answer_missing": "최종 답 제출 미확인: 같은 시행에서 조회한 뒤 답을 제출해야 합니다.",
        "mcp_log_invalid": "평가 MCP 기록을 읽지 못했습니다.",
        "gateway_launcher_missing": "평가 게이트웨이 실행기를 찾지 못했습니다.",
        "gateway_run_failed": "평가 게이트웨이 실행이 실패했습니다.",
        "gateway_result_invalid": "해당 시행의 게이트웨이 결과 형식을 확인할 수 없습니다.",
        "rule_grading_failed": "최종 답은 접수됐지만 기존 규칙 채점을 통과하지 못했습니다.",
    }
    print(f"check 실패 [{failure}] {messages[failure]}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
