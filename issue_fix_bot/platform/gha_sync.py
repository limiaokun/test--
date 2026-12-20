"""Pull GitHub Actions artifacts into platform task artifact storage."""

from __future__ import annotations

import json
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from issue_fix_bot.github_app import resolve_token_for_repository
from issue_fix_bot.github_client import ArtifactInfo, GitHubClient, WorkflowRunInfo
from issue_fix_bot.platform.artifacts import index_run_artifacts, summarize_from_artifacts
from issue_fix_bot.platform.bindings import get_enabled_binding, open_platform_store
from issue_fix_bot.platform.store import PlatformStore, TaskRow
from issue_fix_bot.platform.tasks import task_to_dict

CONTEXT_ARTIFACT = "issue-fix-context"
RUN_ARTIFACT = "issue-fix-run"
WORKFLOW_NAME = "Issue Fix Bot"
META_FILENAME = "platform-meta.json"


@dataclass(frozen=True)
class SyncResult:
    ok: bool
    error: str | None = None
    task: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] | None = None
    summary: dict[str, Any] | None = None
    run_url: str | None = None
    run_id: int | None = None
    matched_by: str | None = None


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _extract_zip(zip_path: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(dest_dir)
    return dest_dir


def _read_platform_meta(extracted_dir: Path) -> dict[str, Any] | None:
    # Artifact zip may nest files one level deep.
    candidates = [extracted_dir / META_FILENAME, *extracted_dir.rglob(META_FILENAME)]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _find_run_dir(extracted_dir: Path) -> Path:
    """Prefer directory containing agent-result.json; else extracted root."""
    matches = list(extracted_dir.rglob("agent-result.json"))
    if matches:
        return matches[0].parent
    return extracted_dir


def _artifact_by_name(artifacts: list[ArtifactInfo], name: str) -> ArtifactInfo | None:
    for item in artifacts:
        if item.name == name and not item.expired:
            return item
    return None


def find_matching_run(
    client: GitHubClient,
    *,
    repository: str,
    task: TaskRow,
    workflow_name: str = WORKFLOW_NAME,
    limit: int = 30,
) -> tuple[WorkflowRunInfo | None, str | None]:
    """Return (run, matched_by) where matched_by is 'meta' | 'issue' | None."""
    repo = client.get_repo(repository)
    created_after = _parse_iso(task.created_at)
    runs = client.list_workflow_runs(
        repo,
        workflow_name=workflow_name,
        created_after=created_after,
        limit=limit,
    )
    # Prefer completed runs first (finished agent job more likely).
    ordered = sorted(
        runs,
        key=lambda r: (
            0 if (r.status or "").lower() == "completed" else 1,
            r.created_at or "",
        ),
    )

    meta_match: WorkflowRunInfo | None = None
    issue_match: WorkflowRunInfo | None = None
    time_match: WorkflowRunInfo | None = None

    with tempfile.TemporaryDirectory(prefix="ifb-gha-meta-") as tmp:
        tmp_path = Path(tmp)
        for run in ordered:
            artifacts = client.list_run_artifacts(repo, run.id)
            has_run_art = _artifact_by_name(artifacts, RUN_ARTIFACT) is not None
            context = _artifact_by_name(artifacts, CONTEXT_ARTIFACT)
            meta: dict[str, Any] | None = None
            if context is not None:
                zip_path = tmp_path / f"context-{run.id}.zip"
                extract_dir = tmp_path / f"context-{run.id}"
                try:
                    client.download_artifact_zip(repo, context.id, zip_path)
                    _extract_zip(zip_path, extract_dir)
                    meta = _read_platform_meta(extract_dir)
                except Exception:
                    meta = None
                if meta and str(meta.get("platform_task_id") or "") == task.id:
                    meta_match = run
                    break
                if (
                    issue_match is None
                    and has_run_art
                    and task.issue_number is not None
                    and meta
                    and meta.get("issue_number") == task.issue_number
                ):
                    issue_match = run
            if (
                time_match is None
                and has_run_art
                and task.issue_number is not None
                and (run.status or "").lower() == "completed"
            ):
                # Weak fallback when target repos have not shipped platform-meta yet.
                time_match = run

    if meta_match is not None:
        return meta_match, "meta"
    if issue_match is not None:
        return issue_match, "issue"
    if time_match is not None:
        return time_match, "issue_time"
    return None, None


def sync_task_artifacts_from_gha(
    store: PlatformStore,
    *,
    task_id: str,
    tenant_id: int,
    repo_root: Path,
    token_env: dict[str, str] | None = None,
    client_factory: Callable[[str], Any] | None = None,
    workflow_name: str = WORKFLOW_NAME,
) -> SyncResult:
    task = store.get_task(tenant_id=tenant_id, task_id=task_id)
    if task is None:
        return SyncResult(ok=False, error="not_found")

    binding = get_enabled_binding(store, task.repository)
    installation_id = binding.installation_id if binding else None
    try:
        token = resolve_token_for_repository(
            task.repository,
            token_env,
            installation_id=installation_id,
        )
    except Exception as exc:  # noqa: BLE001
        return SyncResult(ok=False, error=f"token_failed:{type(exc).__name__}: {exc}")

    factory = client_factory or GitHubClient
    client = factory(token)
    run, matched_by = find_matching_run(
        client,
        repository=task.repository,
        task=task,
        workflow_name=workflow_name,
    )
    if run is None:
        return SyncResult(ok=False, error="run_not_found")

    repo = client.get_repo(task.repository)
    artifacts = client.list_run_artifacts(repo, run.id)
    run_art = _artifact_by_name(artifacts, RUN_ARTIFACT)
    if run_art is None:
        return SyncResult(
            ok=False,
            error="artifact_not_found",
            run_id=run.id,
            run_url=run.html_url,
            matched_by=matched_by,
        )

    with tempfile.TemporaryDirectory(prefix="ifb-gha-run-") as tmp:
        tmp_path = Path(tmp)
        zip_path = tmp_path / "run.zip"
        extract_dir = tmp_path / "extracted"
        try:
            client.download_artifact_zip(repo, run_art.id, zip_path)
            _extract_zip(zip_path, extract_dir)
        except Exception as exc:  # noqa: BLE001
            return SyncResult(
                ok=False,
                error=f"download_failed:{type(exc).__name__}: {exc}",
                run_id=run.id,
                run_url=run.html_url,
                matched_by=matched_by,
            )
        run_dir = _find_run_dir(extract_dir)
        attempt = index_run_artifacts(
            store,
            task_id=task.id,
            artifact_dir=run_dir,
            tenant_id=task.tenant_id,
            repo_root=repo_root,
            status="gha_synced",
        )
        if attempt is None:
            return SyncResult(
                ok=False,
                error="index_failed",
                run_id=run.id,
                run_url=run.html_url,
                matched_by=matched_by,
            )

    updated = store.set_task_github_run(
        task_id=task.id,
        github_run_id=run.id,
        github_run_url=run.html_url or None,
    ) or store.get_task(tenant_id=tenant_id, task_id=task_id)
    assert updated is not None
    arts = store.list_task_artifacts(task.id)
    summary = summarize_from_artifacts(store, task_id=task.id, repo_root=repo_root)
    return SyncResult(
        ok=True,
        task=task_to_dict(updated),
        artifacts=[
            {
                "kind": a.kind,
                "attempt_id": a.attempt_id,
                "content_type": a.content_type,
                "bytes": a.bytes,
                "created_at": a.created_at,
            }
            for a in arts
        ],
        summary=summary,
        run_url=updated.github_run_url,
        run_id=updated.github_run_id,
        matched_by=matched_by,
    )


def sync_task_artifacts_from_gha_for_root(
    *,
    task_id: str,
    tenant_id: int,
    repo_root: Path,
    token_env: dict[str, str] | None = None,
    store: PlatformStore | None = None,
    client_factory: Callable[[str], Any] | None = None,
) -> SyncResult:
    resolved = store if store is not None else open_platform_store(repo_root, env=token_env)
    if resolved is None:
        return SyncResult(ok=False, error="platform_disabled")
    return sync_task_artifacts_from_gha(
        resolved,
        task_id=task_id,
        tenant_id=tenant_id,
        repo_root=repo_root,
        token_env=token_env,
        client_factory=client_factory,
    )
