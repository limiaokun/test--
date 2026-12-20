"""Copy local agent run outputs into platform artifact storage and index them."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.store import PlatformStore, TaskArtifactRow, TaskAttemptRow

ARTIFACT_SPECS: dict[str, tuple[str, str]] = {
    "agent_result": ("agent-result.json", "application/json; charset=utf-8"),
    "patch": ("changes.patch", "text/x-diff; charset=utf-8"),
    "agent_log": ("agent-log.json", "application/json; charset=utf-8"),
    "cost_report": ("cost-report.json", "application/json; charset=utf-8"),
    "model_report": ("model-report.json", "application/json; charset=utf-8"),
    "sandbox_report": ("sandbox-report.json", "application/json; charset=utf-8"),
}


def artifacts_root(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "platform-artifacts"


def resolve_platform_task_id(
    *,
    env: dict[str, str] | None = None,
    context: Any | None = None,
    payload: dict[str, Any] | None = None,
) -> str | None:
    source = os.environ if env is None else env
    from_env = (source.get("ISSUE_FIX_BOT_TASK_ID") or "").strip()
    if from_env:
        return from_env
    if payload and isinstance(payload.get("platform_task_id"), str):
        value = payload["platform_task_id"].strip()
        if value:
            return value
    if context is not None:
        # RunContext may carry extras via model_extra / dict
        raw = getattr(context, "platform_task_id", None)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        dump = context.model_dump() if hasattr(context, "model_dump") else None
        if isinstance(dump, dict):
            nested = dump.get("platform_task_id")
            if isinstance(nested, str) and nested.strip():
                return nested.strip()
            # also look in raw event-ish fields if present
            for key in ("client_payload", "payload"):
                block = dump.get(key)
                if isinstance(block, dict) and isinstance(block.get("platform_task_id"), str):
                    value = block["platform_task_id"].strip()
                    if value:
                        return value
    return None


def index_run_artifacts(
    store: PlatformStore,
    *,
    task_id: str,
    artifact_dir: Path,
    tenant_id: int | None = None,
    repo_root: Path | None = None,
    status: str = "indexed",
) -> TaskAttemptRow | None:
    task = store.get_task_by_id(task_id)
    if task is None:
        return None
    if tenant_id is not None and task.tenant_id != tenant_id:
        return None
    root = artifacts_root(repo_root) if repo_root is not None else None
    if root is None:
        # fall back beside the platform db
        root = Path(store.db.path).resolve().parent / "platform-artifacts"

    attempt_no = max(task.attempts, 1)
    attempt = store.create_task_attempt(
        task_id=task_id,
        attempt_no=attempt_no,
        status=status,
        finished=True,
    )
    dest_dir = root / str(task.tenant_id) / task_id / str(attempt.id)
    dest_dir.mkdir(parents=True, exist_ok=True)

    src_dir = Path(artifact_dir)
    for kind, (filename, content_type) in ARTIFACT_SPECS.items():
        src = src_dir / filename
        if not src.is_file():
            continue
        dest = dest_dir / filename
        shutil.copy2(src, dest)
        rel = dest.relative_to(root).as_posix()
        store.upsert_task_artifact(
            task_id=task_id,
            attempt_id=attempt.id,
            kind=kind,
            path=rel,
            content_type=content_type,
            bytes_count=dest.stat().st_size,
        )

    # Derive test_output from agent-result when present
    result_path = src_dir / "agent-result.json"
    if result_path.is_file():
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
            test = data.get("test") if isinstance(data, dict) else None
            output = test.get("output") if isinstance(test, dict) else None
            if isinstance(output, str) and output.strip():
                out_file = dest_dir / "test-output.txt"
                out_file.write_text(output, encoding="utf-8")
                store.upsert_task_artifact(
                    task_id=task_id,
                    attempt_id=attempt.id,
                    kind="test_output",
                    path=out_file.relative_to(root).as_posix(),
                    content_type="text/plain; charset=utf-8",
                    bytes_count=out_file.stat().st_size,
                )
        except (json.JSONDecodeError, OSError):
            pass

    # COST-001: persist usage ledger from indexed cost artifacts.
    try:
        from issue_fix_bot.platform.cost_manager import record_usage_from_task_artifacts

        record_usage_from_task_artifacts(
            store,
            tenant_id=task.tenant_id,
            task_id=task_id,
            attempt_id=attempt.id,
            repo_root=repo_root,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"warning: usage ledger failed: {type(exc).__name__}: {exc}")

    return attempt


def read_artifact_bytes(
    store: PlatformStore,
    artifact: TaskArtifactRow,
    *,
    repo_root: Path | None = None,
) -> bytes | None:
    root = (
        artifacts_root(repo_root)
        if repo_root is not None
        else (Path(store.db.path).resolve().parent / "platform-artifacts")
    )
    path = (root / artifact.path).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    if not path.is_file():
        return None
    return path.read_bytes()


def summarize_from_artifacts(
    store: PlatformStore,
    *,
    task_id: str,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "cost": None,
        "model": None,
        "test": None,
        "exit_status": None,
        "agent_status": None,
        "backend": None,
    }
    art = store.get_task_artifact(task_id=task_id, kind="agent_result")
    if art is None:
        return summary
    raw = read_artifact_bytes(store, art, repo_root=repo_root)
    if raw is None:
        return summary
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return summary
    if not isinstance(data, dict):
        return summary
    summary["agent_status"] = data.get("status")
    summary["exit_status"] = data.get("exit_status")
    summary["backend"] = data.get("backend")
    cost = data.get("cost")
    if isinstance(cost, dict):
        summary["cost"] = {
            "cost_usd": cost.get("cost_usd"),
            "model_name": cost.get("model_name"),
            "api_calls": cost.get("api_calls"),
        }
    model = data.get("model") or data.get("used_model")
    if isinstance(model, str):
        summary["model"] = {"name": model}
    elif isinstance(model, dict):
        summary["model"] = model
    test = data.get("test")
    if isinstance(test, dict):
        summary["test"] = {
            "status": test.get("status"),
            "has_output": bool(test.get("output")),
        }
    return summary


def maybe_index_cli_artifacts(
    *,
    artifact_dir: Path,
    repo_root: Path,
    context: Any | None = None,
    env: dict[str, str] | None = None,
) -> None:
    """Best-effort index after agent/publish/reply. Never raises to caller."""
    try:
        from issue_fix_bot.platform.bindings import open_platform_store

        task_id = resolve_platform_task_id(env=env, context=context)
        if not task_id:
            return
        store = open_platform_store(repo_root, env=env)
        if store is None:
            return
        index_run_artifacts(
            store,
            task_id=task_id,
            artifact_dir=artifact_dir,
            repo_root=repo_root,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"warning: platform artifact index failed: {type(exc).__name__}: {exc}")
