"""Agent execution backends: API model or local coding CLIs."""

from issue_fix_bot.backends.base import CliInvocation, CliRunResult, RuntimeDescriptor
from issue_fix_bot.backends.cli_runner import build_cli_command, run_cli_backend
from issue_fix_bot.backends.registry import (
    ALL_BACKEND_IDS,
    API_BACKEND_ID,
    CLI_BACKEND_IDS,
    clear_runtime_cache,
    detect_runtimes,
    get_runtime,
    render_runtime_table,
    resolve_backend_id,
)

__all__ = [
    "ALL_BACKEND_IDS",
    "API_BACKEND_ID",
    "CLI_BACKEND_IDS",
    "CliInvocation",
    "CliRunResult",
    "RuntimeDescriptor",
    "build_cli_command",
    "clear_runtime_cache",
    "detect_runtimes",
    "get_runtime",
    "render_runtime_table",
    "resolve_backend_id",
    "run_cli_backend",
]
