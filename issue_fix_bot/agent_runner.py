import contextlib
import json
import subprocess
from pathlib import Path

from minisweagent.agents.default import DefaultAgent
from minisweagent.models.litellm_model import LitellmModel

from issue_fix_bot.cost import CostInfo
from issue_fix_bot.models import AgentResult, RunContext, TestResult
from issue_fix_bot.patch import generate_patch, redact_secrets
from issue_fix_bot.process import get_secret_values, run_process, sanitize_text
from issue_fix_bot.prompts import (
    EXPLAIN_SYSTEM_TEMPLATE,
    INSTANCE_TEMPLATE,
    REVIEW_SYSTEM_TEMPLATE,
    SYSTEM_TEMPLATE,
    build_task,
)
from issue_fix_bot.sandbox import create_environment


def _save_sanitized_log(raw_path: Path, output_path: Path) -> None:
    if not raw_path.exists():
        return
    data = json.loads(raw_path.read_text(encoding="utf-8"))
    safe_data = redact_secrets(data, get_secret_values())
    output_path.write_text(json.dumps(safe_data, indent=2), encoding="utf-8")
    raw_path.unlink()


def _run_tests(context: RunContext, repo_dir: Path) -> TestResult:
    if not context.config.test_command:
        return TestResult(status="not_run")
    try:
        completed = run_process(
            context.config.test_command,
            cwd=repo_dir,
            timeout=context.config.timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.output or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return TestResult(
            status="failed",
            command=context.config.test_command,
            returncode=-1,
            output=sanitize_text(str(output))[-20_000:],
        )
    output = sanitize_text(completed.stdout or "")[-20_000:]
    return TestResult(
        status="passed" if completed.returncode == 0 else "failed",
        command=context.config.test_command,
        returncode=completed.returncode,
        output=output,
    )


def _recover_submission_from_log(log_path: Path) -> str:
    """Best-effort recovery when the model submits an empty body but reasoned out content."""
    if not log_path.exists():
        return ""
    try:
        data = json.loads(log_path.read_text(encoding="utf-8"))
    except Exception:
        return ""
    messages = data.get("messages") or []
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        reasoning = str(message.get("reasoning_content") or "").strip()
        if len(reasoning) >= 40:
            return reasoning
    return ""


def _git_status_porcelain(repo_dir: Path) -> str:
    completed = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_dir,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "git status failed")
    return completed.stdout.strip()


def run_agent(context: RunContext, repo_dir: Path, output_dir: Path) -> AgentResult:
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_log_path = output_dir / "agent-log.raw.json"
    log_path = output_dir / "agent-log.json"
    patch_path = output_dir / "changes.patch"
    readonly_mode = context.mode in {"explain", "review"}
    if context.mode == "review":
        system_template = REVIEW_SYSTEM_TEMPLATE
    elif context.mode == "explain":
        system_template = EXPLAIN_SYSTEM_TEMPLATE
    else:
        system_template = SYSTEM_TEMPLATE

    model = LitellmModel(
        model_name=context.model_name,
        model_kwargs={"drop_params": True},
        cost_tracking="ignore_errors",
    )
    environment, sandbox_mode = create_environment(context.config, repo_dir)
    agent = DefaultAgent(
        model,
        environment,
        system_template=system_template,
        instance_template=INSTANCE_TEMPLATE,
        step_limit=context.config.max_steps,
        cost_limit=context.config.cost_limit,
        wall_time_limit_seconds=context.config.timeout_seconds,
        output_path=raw_log_path,
    )

    outcome: dict = {}
    error: str | None = None
    try:
        outcome = agent.run(build_task(context))
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        with contextlib.suppress(Exception):
            environment.cleanup()
        _save_sanitized_log(raw_log_path, log_path)

    cost_info = CostInfo(
        cost_usd=float(getattr(agent, "cost", 0.0) or 0.0),
        cost_limit=context.config.cost_limit,
        daily_cost_limit=context.config.daily_cost_limit,
        api_calls=int(getattr(agent, "n_calls", 0) or 0),
        model_name=context.model_name,
        mode=context.mode,
    )

    changed_files: list[str] = []
    if error is None and outcome.get("exit_status") != "Submitted":
        exit_status = str(outcome.get("exit_status", "unknown"))
        if exit_status == "LimitsExceeded":
            error = (
                f"agent exceeded limits "
                f"(cost={cost_info.cost_usd:.4f}/{context.config.cost_limit}, "
                f"steps={cost_info.api_calls}/{context.config.max_steps})"
            )
        else:
            error = f"agent ended with status: {exit_status}"

    if error is None and readonly_mode:
        try:
            dirty = _git_status_porcelain(repo_dir)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        else:
            if dirty:
                error = f"{context.mode} mode modified the working tree"
            elif not str(outcome.get("submission", "")).strip():
                recovered = _recover_submission_from_log(log_path)
                if recovered:
                    outcome["submission"] = recovered
                else:
                    error = f"{context.mode} mode produced an empty analysis"

    if error is None and not readonly_mode:
        try:
            changed_files = generate_patch(repo_dir, patch_path, context.config)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

    if readonly_mode:
        test_result = TestResult(status="not_run")
    else:
        test_result = (
            _run_tests(context, repo_dir) if error is None else TestResult(status="not_run")
        )
        if error is None and test_result.status == "failed":
            error = "configured test command failed"

    result = AgentResult(
        status="failed" if error else "success",
        exit_status=str(outcome.get("exit_status", "")),
        submission=sanitize_text(str(outcome.get("submission", ""))),
        changed_files=changed_files,
        patch_file=patch_path.name if patch_path.exists() else None,
        test=test_result,
        cost=cost_info,
        sandbox=sandbox_mode,
        error=sanitize_text(error) if error else None,
    )
    (output_dir / "agent-result.json").write_text(
        result.model_dump_json(indent=2), encoding="utf-8"
    )
    (output_dir / "cost-report.json").write_text(
        cost_info.model_dump_json(indent=2), encoding="utf-8"
    )
    (output_dir / "sandbox-report.json").write_text(
        json.dumps(
            {
                "mode": sandbox_mode,
                "requested": context.config.sandbox,
                "image": context.config.sandbox_image if sandbox_mode == "docker" else None,
                "network": context.config.sandbox_network if sandbox_mode == "docker" else None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return result
