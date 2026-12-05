"""EXE-023: command / file / network permission profile injection for sandboxes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pathspec

from issue_fix_bot.config import BotConfig
from issue_fix_bot.patch import BUILTIN_FORBIDDEN_PATTERNS, normalize_repo_path

# When network=none, block common outbound tools even in local mode.
_NETWORK_TOOL_RE = re.compile(
    r"(?is)\b(curl|wget|nc|ncat|ssh|scp|sftp|ftp|telnet|nmap)\b"
)


def build_permission_profile(config: BotConfig) -> dict[str, Any]:
    """Structured permission profile injected into sandbox env + hardening."""
    return {
        "version": 1,
        "command_policy": "blocklist",
        "allowed_paths": list(config.allowed_paths),
        "forbidden_paths": list(config.forbidden_paths),
        "network": config.sandbox_network,
        "network_default_deny": config.sandbox_network == "none",
        "timeout_seconds": int(config.timeout_seconds),
        "max_steps": int(config.max_steps),
        "sandbox_mode": config.sandbox,
    }


def permission_env_vars(profile: dict[str, Any]) -> dict[str, str]:
    """Environment variables consumed by agent / tooling inside the sandbox."""
    return {
        "IFB_SANDBOX_POLICY_VERSION": str(profile.get("version") or 1),
        "IFB_ALLOWED_PATHS": json.dumps(
            profile.get("allowed_paths") or ["**"], ensure_ascii=False
        ),
        "IFB_FORBIDDEN_PATHS": json.dumps(
            profile.get("forbidden_paths") or [], ensure_ascii=False
        ),
        "IFB_SANDBOX_NETWORK": str(profile.get("network") or "none"),
        "IFB_NETWORK_DEFAULT_DENY": (
            "1" if profile.get("network_default_deny") else "0"
        ),
        "IFB_TIMEOUT_SECONDS": str(int(profile.get("timeout_seconds") or 1800)),
        "IFB_COMMAND_POLICY": str(profile.get("command_policy") or "blocklist"),
    }


def write_permission_profile(workspace: Path, profile: dict[str, Any]) -> Path:
    """Persist profile under the execution workspace (EXE-023 injection artifact)."""
    root = Path(workspace).resolve()
    dest_dir = root / ".issue-fix-bot"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "sandbox-policy.json"
    dest.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return dest


def path_is_allowed(config: BotConfig, rel_path: str) -> bool:
    """Return True if a repo-relative path may be modified under current policy."""
    try:
        path = normalize_repo_path(rel_path)
    except Exception:  # noqa: BLE001
        return False
    forbidden = pathspec.PathSpec.from_lines(
        "gitwildmatch", [*BUILTIN_FORBIDDEN_PATTERNS, *config.forbidden_paths]
    )
    allowed = pathspec.PathSpec.from_lines("gitwildmatch", config.allowed_paths)
    if forbidden.match_file(path):
        return False
    folded = path.casefold()
    if folded != path and forbidden.match_file(folded):
        return False
    return bool(allowed.match_file(path))


def network_command_blocked_reason(
    command: str, *, network: str = "none"
) -> str | None:
    """Extra command gate when outbound network is denied."""
    if (network or "none").strip().lower() != "none":
        return None
    text = (command or "").strip()
    if not text:
        return None
    match = _NETWORK_TOOL_RE.search(text)
    if match:
        return (
            "command blocked by sandbox network policy "
            f"(network=none): matched `{match.group(0).strip()}`"
        )
    return None


def command_permission_blocked_reason(
    command: str,
    *,
    config: BotConfig | None = None,
    network: str | None = None,
) -> str | None:
    """Combine base command blocklist with injected network policy (EXE-023)."""
    from issue_fix_bot.sandbox import command_blocked_reason

    reason = command_blocked_reason(command)
    if reason:
        return reason
    net = network
    if net is None and config is not None:
        net = config.sandbox_network
    return network_command_blocked_reason(command, network=net or "none")
