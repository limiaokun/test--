#!/usr/bin/env python3
"""Run one real local-CLI agent task against a throwaway repository.

Usage (Windows / macOS / Linux):
    uv run python scripts/test_local_cli_backend.py codex --model auto
    uv run python scripts/test_local_cli_backend.py claude-code
    uv run python scripts/test_local_cli_backend.py cursor-agent
    uv run python scripts/test_local_cli_backend.py deepseek-harness \
        --env-key DEEPSEEK_API_KEY

This is an acceptance harness, not a platform entry point. It uses the same
``run_agent`` path as normal tasks, so a successful exit means the CLI produced
a patch and passed the same artifact checks.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from issue_fix_bot.agent_runner import run_agent  # noqa: E402
from issue_fix_bot.config import BotConfig  # noqa: E402
from issue_fix_bot.models import RunContext  # noqa: E402

EXECUTABLES = {
    "claude-code": "claude",
    "codex": "codex",
    "cursor-agent": "cursor-agent",
    "deepseek-harness": "dsh",
}

DEFAULT_PROMPT = (
    "Create hello.txt in the repository with exactly one line: "
    "hello from local cli. Do not create a git commit."
)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _prepare_repo() -> tuple[Path, str]:
    repo = Path(tempfile.mkdtemp(prefix="ifb-cli-acceptance-"))
    _git(repo, "init")
    _git(repo, "config", "user.name", "issue-fix-bot acceptance")
    _git(repo, "config", "user.email", "acceptance@example.com")
    (repo / "README.md").write_text("demo\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    return repo, _git(repo, "rev-parse", "HEAD")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "backend",
        choices=["api", "claude-code", "codex", "cursor-agent", "deepseek-harness"],
    )
    parser.add_argument("--command", help="explicit executable path/name")
    parser.add_argument(
        "--model",
        help="CLI model; use 'auto' for Codex catalog selection",
    )
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument(
        "--env-key",
        action="append",
        default=[],
        help="environment variable the CLI may need (repeatable)",
    )
    parser.add_argument("--timeout-seconds", type=int, default=300)
    args = parser.parse_args(argv)

    if args.backend == "api":
        print("api mode is not a local CLI; use the normal agent/queue path", file=sys.stderr)
        return 2

    executable = args.command or shutil.which(EXECUTABLES[args.backend])
    if not executable:
        print(f"FAIL: {args.backend} executable not found on PATH", file=sys.stderr)
        return 2
    print(f"backend: {args.backend}")
    print(f"command: {executable}")
    if args.model:
        print(f"model: {args.model}")

    repo, base_sha = _prepare_repo()
    context = RunContext(
        repository="acceptance/demo",
        issue_number=1,
        issue_title="Local CLI acceptance",
        issue_body=args.prompt,
        issue_comments=[],
        base_branch="main",
        base_sha=base_sha,
        triggered_by="acceptance",
        trigger_comment_id=1,
        model_name=args.model or args.backend,
        mode="fix",
        config=BotConfig(
            agent_backend=args.backend,
            backend_command=str(executable),
            backend_model=args.model,
            backend_env_allowlist=args.env_key,
            test_command=None,
            sandbox="local",
            timeout_seconds=max(60, args.timeout_seconds),
            max_steps=20,
        ),
    )
    print(f"workspace: {repo}")
    result = run_agent(context, repo, repo / ".issue-fix-bot" / "out")
    print(f"status: {result.status}")
    print(f"backend: {result.backend}")
    print(f"changed_files: {result.changed_files}")
    print(f"error: {result.error}")
    if result.submission:
        print("submission:")
        print(result.submission[-2000:])
    patch = repo / ".issue-fix-bot" / "out" / "changes.patch"
    if patch.exists():
        print("patch:")
        print(patch.read_text(encoding="utf-8")[:4000])
    if result.status != "success":
        return 1
    target = repo / "hello.txt"
    if not target.exists():
        print("FAIL: hello.txt was not created", file=sys.stderr)
        return 1
    print(f"hello.txt: {target.read_text(encoding='utf-8')!r}")
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
