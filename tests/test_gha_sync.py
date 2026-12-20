"""Phase 4: GHA artifact sync — match by meta / issue fallback / tenant isolation."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from issue_fix_bot.github_client import ArtifactInfo, WorkflowRunInfo
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.gha_sync import sync_task_artifacts_from_gha
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import QueueJob


def _settings(tmp_path: Path):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
        "GITHUB_TOKEN": "test-token",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _session(store: PlatformStore, settings, *, login: str, github_id: int):
    user = store.upsert_user_from_github(
        {"id": github_id, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return user, tenant, headers


def _bind(store: PlatformStore, *, tenant_id: int, full_name: str = "alice/demo"):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=99,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=99,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _make_task(store: PlatformStore, *, tenant_id: int, task_id: str, issue_number: int = 7):
    job = QueueJob.create(
        repository="alice/demo",
        client_payload={
            "issue": {"number": issue_number, "title": "t"},
            "platform_task_id": task_id,
            "mode": "fix",
        },
        delivery_id=None,
        max_attempts=3,
        reason="dispatch fix",
    )
    job.id = task_id
    job.status = "succeeded"
    from issue_fix_bot.platform.tasks import upsert_task_from_queue_job

    return upsert_task_from_queue_job(store, job, tenant_id=tenant_id)


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


class FakeRepo:
    full_name = "alice/demo"


class FakeClient:
    def __init__(
        self,
        token: str,
        *,
        runs: list[WorkflowRunInfo],
        artifacts_by_run: dict[int, list[ArtifactInfo]],
        zip_by_artifact: dict[int, bytes],
    ) -> None:
        self.token = token
        self.runs = runs
        self.artifacts_by_run = artifacts_by_run
        self.zip_by_artifact = zip_by_artifact

    def get_repo(self, full_name: str) -> FakeRepo:
        assert full_name == "alice/demo"
        return FakeRepo()

    def list_workflow_runs(
        self, repo, *, workflow_name="Issue Fix Bot", created_after=None, limit=30
    ):
        return list(self.runs)[:limit]

    def list_run_artifacts(self, repo, run_id: int):
        return list(self.artifacts_by_run.get(run_id, []))

    def download_artifact_zip(self, repo, artifact_id: int, dest_path: Path) -> Path:
        payload = self.zip_by_artifact.get(artifact_id)
        if payload is None:
            raise RuntimeError(f"missing artifact {artifact_id}")
        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(payload)
        return dest_path


def test_sync_matches_by_platform_meta(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    _user, tenant, _headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id)
    task = _make_task(store, tenant_id=tenant.id, task_id="task-meta-1", issue_number=7)
    assert task is not None

    context_zip = _zip_bytes(
        {
            "platform-meta.json": json.dumps(
                {"platform_task_id": "task-meta-1", "issue_number": 7}
            ).encode()
        }
    )
    run_zip = _zip_bytes(
        {
            "agent-result.json": json.dumps(
                {
                    "status": "success",
                    "exit_status": "submitted",
                    "test": {"status": "passed", "output": "ok"},
                    "cost": {"cost_usd": 0.02, "model_name": "m", "api_calls": 1},
                }
            ).encode(),
            "changes.patch": b"diff --git a/x b/x\n",
        }
    )

    def client_factory(token):
        return FakeClient(
            token,
            runs=[
                WorkflowRunInfo(
                    id=101,
                    name="Issue Fix Bot",
                    status="completed",
                    conclusion="success",
                    html_url="https://github.com/alice/demo/actions/runs/101",
                    created_at="2099-01-01T00:00:00Z",
                    event="repository_dispatch",
                )
            ],
            artifacts_by_run={
                101: [
                    ArtifactInfo(
                        id=1,
                        name="issue-fix-context",
                        size_in_bytes=len(context_zip),
                        expired=False,
                        archive_download_url="http://x/1",
                    ),
                    ArtifactInfo(
                        id=2,
                        name="issue-fix-run",
                        size_in_bytes=len(run_zip),
                        expired=False,
                        archive_download_url="http://x/2",
                    ),
                ]
            },
            zip_by_artifact={1: context_zip, 2: run_zip},
        )

    result = sync_task_artifacts_from_gha(
        store,
        task_id="task-meta-1",
        tenant_id=tenant.id,
        repo_root=tmp_path,
        token_env=env,
        client_factory=client_factory,
    )
    assert result.ok
    assert result.matched_by == "meta"
    assert result.run_id == 101
    kinds = {a["kind"] for a in (result.artifacts or [])}
    assert "agent_result" in kinds
    assert "patch" in kinds
    row = store.get_task(tenant_id=tenant.id, task_id="task-meta-1")
    assert row is not None
    assert row.github_run_id == 101


def test_sync_falls_back_to_issue_meta(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    _user, tenant, _headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id)
    _make_task(store, tenant_id=tenant.id, task_id="task-issue-1", issue_number=42)

    context_zip = _zip_bytes(
        {
            "platform-meta.json": json.dumps(
                {"platform_task_id": "other-task", "issue_number": 42}
            ).encode()
        }
    )
    run_zip = _zip_bytes(
        {
            "agent-result.json": json.dumps(
                {"status": "success", "test": {"status": "passed", "output": ""}}
            ).encode()
        }
    )

    def client_factory(token):
        return FakeClient(
            token,
            runs=[
                WorkflowRunInfo(
                    id=202,
                    name="Issue Fix Bot",
                    status="completed",
                    conclusion="success",
                    html_url="https://github.com/alice/demo/actions/runs/202",
                    created_at="2099-01-02T00:00:00Z",
                    event="repository_dispatch",
                )
            ],
            artifacts_by_run={
                202: [
                    ArtifactInfo(
                        id=11,
                        name="issue-fix-context",
                        size_in_bytes=10,
                        expired=False,
                        archive_download_url="u",
                    ),
                    ArtifactInfo(
                        id=12,
                        name="issue-fix-run",
                        size_in_bytes=10,
                        expired=False,
                        archive_download_url="u",
                    ),
                ]
            },
            zip_by_artifact={11: context_zip, 12: run_zip},
        )

    result = sync_task_artifacts_from_gha(
        store,
        task_id="task-issue-1",
        tenant_id=tenant.id,
        repo_root=tmp_path,
        token_env=env,
        client_factory=client_factory,
    )
    assert result.ok
    assert result.matched_by == "issue"


def test_sync_errors_without_artifact(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    _user, tenant, _headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id)
    _make_task(store, tenant_id=tenant.id, task_id="task-none", issue_number=3)

    def client_factory(token):
        return FakeClient(
            token,
            runs=[
                WorkflowRunInfo(
                    id=303,
                    name="Issue Fix Bot",
                    status="completed",
                    conclusion="success",
                    html_url="https://github.com/alice/demo/actions/runs/303",
                    created_at="2099-01-03T00:00:00Z",
                    event="repository_dispatch",
                )
            ],
            artifacts_by_run={
                303: [
                    ArtifactInfo(
                        id=21,
                        name="issue-fix-context",
                        size_in_bytes=2,
                        expired=False,
                        archive_download_url="u",
                    )
                ]
            },
            zip_by_artifact={
                21: _zip_bytes(
                    {
                        "platform-meta.json": json.dumps(
                            {"platform_task_id": "task-none", "issue_number": 3}
                        ).encode()
                    }
                )
            },
        )

    result = sync_task_artifacts_from_gha(
        store,
        task_id="task-none",
        tenant_id=tenant.id,
        repo_root=tmp_path,
        token_env=env,
        client_factory=client_factory,
    )
    assert not result.ok
    assert result.error == "artifact_not_found"


def test_api_tenant_isolation_and_get_artifact(tmp_path: Path, monkeypatch) -> None:
    settings, store, env = _settings(tmp_path)
    _a, alice_tenant, alice_headers = _session(store, settings, login="alice", github_id=1)
    _b, _bob_tenant, bob_headers = _session(store, settings, login="bob", github_id=2)
    _bind(store, tenant_id=alice_tenant.id)
    _make_task(store, tenant_id=alice_tenant.id, task_id="task-api-1", issue_number=9)

    context_zip = _zip_bytes(
        {
            "platform-meta.json": json.dumps(
                {"platform_task_id": "task-api-1", "issue_number": 9}
            ).encode()
        }
    )
    run_zip = _zip_bytes(
        {
            "changes.patch": b"diff --git a/a b/a\n",
            "agent-result.json": json.dumps(
                {"status": "success", "test": {"status": "passed", "output": "ok"}}
            ).encode(),
        }
    )

    def factory(token: str):
        return FakeClient(
            token,
            runs=[
                WorkflowRunInfo(
                    id=404,
                    name="Issue Fix Bot",
                    status="completed",
                    conclusion="success",
                    html_url="https://github.com/alice/demo/actions/runs/404",
                    created_at="2099-01-04T00:00:00Z",
                    event="repository_dispatch",
                )
            ],
            artifacts_by_run={
                404: [
                    ArtifactInfo(
                        id=31,
                        name="issue-fix-context",
                        size_in_bytes=1,
                        expired=False,
                        archive_download_url="u",
                    ),
                    ArtifactInfo(
                        id=32,
                        name="issue-fix-run",
                        size_in_bytes=1,
                        expired=False,
                        archive_download_url="u",
                    ),
                ]
            },
            zip_by_artifact={31: context_zip, 32: run_zip},
        )

    monkeypatch.setattr(
        "issue_fix_bot.platform.gha_sync.GitHubClient",
        factory,
    )

    forbidden = handle_platform_request(
        method="POST",
        path="/api/tasks/task-api-1/sync-artifacts",
        headers=bob_headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert forbidden is not None and forbidden.status == 404

    ok = handle_platform_request(
        method="POST",
        path="/api/tasks/task-api-1/sync-artifacts",
        headers=alice_headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert ok is not None and ok.status == 200
    body = json.loads(ok.body)
    assert body["ok"] is True
    assert body["matched_by"] == "meta"

    art = handle_platform_request(
        method="GET",
        path="/api/tasks/task-api-1/artifacts/patch",
        headers=alice_headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert art is not None and art.status == 200
    assert b"diff --git" in art.body
