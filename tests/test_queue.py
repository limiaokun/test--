from pathlib import Path

from issue_fix_bot.queue import (
    JobQueue,
    QueueSettings,
    enqueue_webhook_decision,
    process_one_job,
)
from issue_fix_bot.webhook import WebhookDecision


def _queue(tmp_path: Path, *, max_inflight: int = 2, max_attempts: int = 3) -> JobQueue:
    return JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / "queue",
            max_inflight=max_inflight,
            max_attempts=max_attempts,
            retry_backoff_seconds=0.1,
        )
    )


def test_enqueue_dedupes_by_delivery_id(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    first = queue.enqueue(
        repository="owner/repo",
        client_payload={"action": "created"},
        delivery_id="del-1",
    )
    second = queue.enqueue(
        repository="owner/repo",
        client_payload={"action": "created"},
        delivery_id="del-1",
    )
    assert first.id == second.id
    assert len(queue.list_jobs()) == 1


def test_claim_respects_max_inflight(tmp_path: Path) -> None:
    queue = _queue(tmp_path, max_inflight=1)
    queue.enqueue(repository="owner/a", client_payload={"n": 1}, delivery_id="1")
    queue.enqueue(repository="owner/b", client_payload={"n": 2}, delivery_id="2")
    first = queue.claim_next()
    second = queue.claim_next()
    assert first is not None
    assert first.status == "running"
    assert second is None


def test_retry_then_dead(tmp_path: Path) -> None:
    queue = JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / "queue",
            max_inflight=1,
            max_attempts=2,
            retry_backoff_seconds=0.0,
        )
    )
    job = queue.enqueue(repository="owner/repo", client_payload={}, delivery_id="x")
    claimed = queue.claim_next()
    assert claimed is not None
    queue.mark_failure(claimed, error="boom")
    reloaded = queue.load(job.id)
    assert reloaded is not None
    assert reloaded.status == "failed"
    assert reloaded.attempts == 1

    again = queue.claim_next()
    assert again is not None
    queue.mark_failure(again, error="boom again")
    dead = queue.load(job.id)
    assert dead is not None
    assert dead.status == "dead"
    assert dead.attempts == 2


def test_process_one_job_success(tmp_path: Path, monkeypatch) -> None:
    fleet = tmp_path / ".github"
    fleet.mkdir()
    (fleet / "issue-fix-bot.fleet.yml").write_text("queue_enabled: true\n", encoding="utf-8")
    queue = _queue(tmp_path)
    queue.enqueue(
        repository="owner/repo",
        client_payload={"action": "created"},
        delivery_id="d",
    )

    class FakeClient:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, full_name: str) -> object:
            return object()

        def create_repository_dispatch(self, repo, *, event_type: str, client_payload: dict):
            assert event_type == "issue-fix-bot"
            assert client_payload["action"] == "created"

    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        lambda repository, env=None, installation_id=None: "token",
    )
    done = process_one_job(
        queue,
        repo_root=tmp_path,
        client_factory=FakeClient,
    )
    assert done is not None
    assert done.status == "succeeded"


def test_enqueue_webhook_decision_requires_fleet_allow(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir()
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: true\nrepositories:\n  owner/other:\n    enabled: true\n",
        encoding="utf-8",
    )
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d",
        repository="owner/repo",
        reason="dispatch fix",
        client_payload={"action": "created"},
    )
    try:
        enqueue_webhook_decision(decision, repo_root=tmp_path)
        raised = False
    except PermissionError:
        raised = True
    assert raised
