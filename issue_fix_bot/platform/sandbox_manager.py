"""P7/EXE-021 Sandbox Manager: independent workspace + optional Docker create."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from issue_fix_bot.config import BotConfig
from issue_fix_bot.platform.store import AgentExecutionRow, PlatformStore, SandboxInstanceRow
from issue_fix_bot.sandbox import (
    build_docker_run_args,
    docker_available,
    docker_image_available,
    sandbox_hardening_report,
)
from issue_fix_bot.sandbox_lease import (
    reclaim_expired_sandbox_leases,
    release_sandbox_lease,
    start_sandbox_lease,
)

_ACTIVE_STATUSES = frozenset({"ALLOCATED", "PROVISIONING", "READY", "RUNNING"})


def resolve_platform_sandbox_mode(*, prefer_docker: bool = True) -> str:
    if prefer_docker and os.name != "nt" and docker_available():
        return "docker"
    return "local"


def execution_sandbox_root(repo_root: Path, execution_id: str) -> Path:
    return (
        Path(repo_root).resolve()
        / ".issue-fix-bot"
        / "sandboxes"
        / execution_id
    )


def execution_workspace_path(repo_root: Path, execution_id: str) -> Path:
    return execution_sandbox_root(repo_root, execution_id) / "workspace"


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def _is_git_repo(path: Path) -> bool:
    try:
        completed = _git(path, "rev-parse", "--is-inside-work-tree", check=False)
    except OSError:
        return False
    return completed.returncode == 0 and completed.stdout.strip() == "true"


def _head_commit(path: Path) -> str | None:
    completed = _git(path, "rev-parse", "HEAD", check=False)
    if completed.returncode != 0:
        return None
    sha = completed.stdout.strip()
    return sha or None


def prepare_execution_workspace(repo_root: Path, execution_id: str) -> dict[str, Any]:
    """Create an independent Git workspace for one Agent Execution (EXE-021/022)."""
    root = Path(repo_root).resolve()
    sandbox_root = execution_sandbox_root(root, execution_id)
    workspace = execution_workspace_path(root, execution_id)
    if sandbox_root.exists():
        shutil.rmtree(sandbox_root, ignore_errors=True)
    sandbox_root.mkdir(parents=True, exist_ok=True)

    method = "init"
    base_commit: str | None = None
    branch = f"ifb-exec/{execution_id}"

    if _is_git_repo(root):
        base_commit = _head_commit(root)
        # Prefer worktree so each execution has an isolated index/worktree.
        add = _git(
            root,
            "worktree",
            "add",
            "--detach",
            str(workspace),
            "HEAD",
            check=False,
        )
        if add.returncode == 0:
            method = "worktree"
            _git(workspace, "checkout", "-B", branch, check=False)
        else:
            # Fallback: local clone (no remotes required).
            clone = _git(
                root,
                "clone",
                "--local",
                "--no-hardlinks",
                str(root),
                str(workspace),
                check=False,
            )
            if clone.returncode == 0:
                method = "local_clone"
                _git(workspace, "checkout", "-B", branch, check=False)
                base_commit = _head_commit(workspace) or base_commit
            else:
                method = "init"
                workspace.mkdir(parents=True, exist_ok=True)
                _git(workspace, "init")
                _git(workspace, "config", "user.name", "issue-fix-bot")
                _git(
                    workspace,
                    "config",
                    "user.email",
                    "issue-fix-bot@users.noreply.github.com",
                )
                (workspace / "README.sandbox").write_text(
                    f"Sandbox workspace for {execution_id}\n",
                    encoding="utf-8",
                )
                _git(workspace, "add", "-A")
                _git(workspace, "commit", "-m", f"sandbox base {execution_id}")
                base_commit = _head_commit(workspace)
    else:
        workspace.mkdir(parents=True, exist_ok=True)
        _git(workspace, "init")
        _git(workspace, "config", "user.name", "issue-fix-bot")
        _git(
            workspace,
            "config",
            "user.email",
            "issue-fix-bot@users.noreply.github.com",
        )
        (workspace / "README.sandbox").write_text(
            f"Sandbox workspace for {execution_id}\n",
            encoding="utf-8",
        )
        _git(workspace, "add", "-A")
        _git(workspace, "commit", "-m", f"sandbox base {execution_id}")
        base_commit = _head_commit(workspace)

    (workspace / ".issue-fix-bot" / "home").mkdir(parents=True, exist_ok=True)
    return {
        "workspace_path": str(workspace),
        "base_commit": base_commit,
        "branch": branch,
        "method": method,
    }


def destroy_execution_workspace(repo_root: Path, execution_id: str) -> None:
    root = Path(repo_root).resolve()
    workspace = execution_workspace_path(root, execution_id)
    sandbox_root = execution_sandbox_root(root, execution_id)
    if _is_git_repo(root) and workspace.exists():
        _git(root, "worktree", "remove", "--force", str(workspace), check=False)
        _git(root, "worktree", "prune", check=False)
    if sandbox_root.exists():
        shutil.rmtree(sandbox_root, ignore_errors=True)


def _default_bot_config() -> BotConfig:
    return BotConfig()


def build_execution_docker_profile(
    workspace: Path,
    *,
    sandbox_id: str,
    config: BotConfig | None = None,
) -> dict[str, Any]:
    cfg = config or _default_bot_config()
    mode = resolve_platform_sandbox_mode()
    report = sandbox_hardening_report(cfg, mode="docker" if mode == "docker" else "local")
    profile: dict[str, Any] = {
        "requested_mode": mode,
        "image": cfg.sandbox_image,
        "image_available": False,
        "container_name": f"ifb-{sandbox_id}",
        "container_id": None,
        "run_args": build_docker_run_args(workspace, cfg) if mode == "docker" else [],
        "report": report,
    }
    if mode != "docker":
        return profile
    profile["image_available"] = docker_image_available(cfg.sandbox_image)
    if not profile["image_available"]:
        return profile
    # Pre-create (do not start) so each execution owns a container identity.
    docker = shutil.which("docker") or "docker"
    name = profile["container_name"]
    subprocess.run(
        [docker, "rm", "-f", name],
        capture_output=True,
        text=True,
        check=False,
    )
    cmd = [
        docker,
        "create",
        "--name",
        name,
        *profile["run_args"],
        cfg.sandbox_image,
        "sleep",
        "infinity",
    ]
    # --rm is incompatible with docker create reuse; strip it.
    cmd = [part for part in cmd if part != "--rm"]
    created = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if created.returncode == 0:
        profile["container_id"] = (created.stdout or "").strip() or None
    else:
        profile["create_error"] = (created.stderr or created.stdout or "").strip()[:500]
    return profile


def _destroy_docker_container(hardening: dict[str, Any] | None) -> None:
    if not hardening:
        return
    name = str(hardening.get("container_name") or "").strip()
    container_id = str(hardening.get("container_id") or "").strip()
    target = container_id or name
    if not target:
        return
    docker = shutil.which("docker")
    if not docker:
        return
    subprocess.run(
        [docker, "rm", "-f", target],
        capture_output=True,
        text=True,
        check=False,
    )


def allocate_sandbox_for_execution(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution: AgentExecutionRow,
    repo_root: Path,
    created_by: int | None = None,
    lease_seconds: float = 1800,
) -> SandboxInstanceRow:
    existing = store.list_sandbox_instances(
        tenant_id, agent_execution_id=execution.id, limit=5
    )
    for row in existing:
        if row.status in _ACTIVE_STATUSES:
            return row

    mode = resolve_platform_sandbox_mode()
    prepared = prepare_execution_workspace(repo_root, execution.id)
    workspace = Path(prepared["workspace_path"])

    # EXE-023: inject command/file/network permissions from effective BotConfig.
    from issue_fix_bot.fleet import load_effective_bot_config
    from issue_fix_bot.sandbox_policy import (
        build_permission_profile,
        write_permission_profile,
    )

    bot_cfg = load_effective_bot_config(
        repo_root, repository=execution.repository
    ).config
    permission_profile = build_permission_profile(bot_cfg)
    policy_path = write_permission_profile(workspace, permission_profile)

    hardening: dict[str, Any] = {
        "mode": mode,
        "command_policy": permission_profile.get("command_policy") or "blocklist",
        "lease_backed": True,
        "docker_available": docker_available(),
        "base_commit": prepared.get("base_commit"),
        "branch": prepared.get("branch"),
        "workspace_method": prepared.get("method"),
        "independent_workspace": True,
        "permissions": permission_profile,
        "permission_policy_path": str(policy_path),
        "timeout_seconds": permission_profile.get("timeout_seconds"),
        "network": permission_profile.get("network"),
        "network_default_deny": bool(permission_profile.get("network_default_deny")),
    }
    if mode == "docker":
        hardening.update(
            {
                "network_default_deny": True,
                "cap_drop_all": True,
                "no_new_privileges": True,
            }
        )

    lease = start_sandbox_lease(
        repo_root,
        mode=mode,
        task_id=execution.platform_task_id,
        lease_seconds=lease_seconds,
        meta={
            "agent_execution_id": execution.id,
            "agent_instance_id": execution.agent_instance_id,
            "orchestration_run_id": execution.orchestration_run_id,
            "repository": execution.repository,
            "workspace_path": str(workspace),
            "base_commit": prepared.get("base_commit"),
        },
    )

    row = store.create_sandbox_instance(
        tenant_id=tenant_id,
        mode=mode,
        status="PROVISIONING",
        agent_execution_id=execution.id,
        platform_task_id=execution.platform_task_id,
        lease_id=str(lease.get("id") or ""),
        repository=execution.repository,
        workspace_path=str(workspace),
        image=None,
        hardening=hardening,
        created_by=created_by,
    )

    docker_profile = build_execution_docker_profile(workspace, sandbox_id=row.id)
    hardening = {
        **hardening,
        "docker": {
            "container_name": docker_profile.get("container_name"),
            "container_id": docker_profile.get("container_id"),
            "image_available": docker_profile.get("image_available"),
            "create_error": docker_profile.get("create_error"),
            "run_args": docker_profile.get("run_args") or [],
            "report": docker_profile.get("report") or {},
        },
        "container_name": docker_profile.get("container_name"),
        "container_id": docker_profile.get("container_id"),
    }
    image = None
    if mode == "docker":
        image = str(docker_profile.get("image") or "") or None

    updated = store.update_sandbox_instance(
        tenant_id=tenant_id,
        sandbox_id=row.id,
        status="READY",
        image=image,
        workspace_path=str(workspace),
        hardening=hardening,
    )
    return updated or row


def release_sandbox(
    store: PlatformStore,
    *,
    tenant_id: int,
    sandbox_id: str,
    repo_root: Path,
    status: str = "RELEASED",
) -> SandboxInstanceRow | None:
    row = store.get_sandbox_instance(tenant_id=tenant_id, sandbox_id=sandbox_id)
    if row is None:
        return None
    _destroy_docker_container(row.hardening if isinstance(row.hardening, dict) else None)
    if row.agent_execution_id:
        destroy_execution_workspace(repo_root, row.agent_execution_id)
    elif row.workspace_path:
        path = Path(row.workspace_path)
        parent = path.parent if path.name == "workspace" else path
        if parent.exists():
            shutil.rmtree(parent, ignore_errors=True)
    if row.lease_id:
        release_sandbox_lease(repo_root, row.lease_id)
    return store.update_sandbox_instance_status(
        tenant_id=tenant_id, sandbox_id=sandbox_id, status=status
    )


def reclaim_sandboxes(
    store: PlatformStore,
    *,
    tenant_id: int,
    repo_root: Path,
) -> list[SandboxInstanceRow]:
    """Release sandboxes whose leases expired (EXE-025 container/workspace recycle)."""
    removed_leases = reclaim_expired_sandbox_leases(repo_root)
    expired_ids = {str(row.get("id") or "") for row in removed_leases}
    updated: list[SandboxInstanceRow] = []
    active = []
    for status in ("READY", "ALLOCATED", "PROVISIONING", "RUNNING", "COLLECTING"):
        active.extend(
            store.list_sandbox_instances(tenant_id, status=status, limit=200)
        )
    seen: set[str] = set()
    for sandbox in active:
        if sandbox.id in seen:
            continue
        seen.add(sandbox.id)
        if sandbox.lease_id and sandbox.lease_id in expired_ids:
            released = release_sandbox(
                store,
                tenant_id=tenant_id,
                sandbox_id=sandbox.id,
                repo_root=repo_root,
                status="EXPIRED",
            )
            if released is not None:
                updated.append(released)
    return updated
