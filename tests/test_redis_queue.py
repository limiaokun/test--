from pathlib import Path

import fakeredis

from issue_fix_bot.queue import QueueSettings, create_job_queue
from issue_fix_bot.redis_queue import RedisJobQueue


def _settings(tmp_path: Path, *, max_attempts: int = 3) -> QueueSettings:
    return QueueSettings(
        enabled=True,
        backend="redis",
        directory=tmp_path / "queue",
        redis_url="redis://localhost:6379/15",
        redis_prefix="test-issue-fix-bot",
        max_inflight=1,
        max_attempts=max_attempts,
        retry_backoff_seconds=0.0,
    )


def test_create_job_queue_selects_redis(tmp_path: Path) -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = create_job_queue(_settings(tmp_path), redis_client=client)
    assert isinstance(queue, RedisJobQueue)


def test_redis_enqueue_dedupe_and_claim(tmp_path: Path) -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = RedisJobQueue(_settings(tmp_path), client=client)
    first = queue.enqueue(
        repository="owner/a",
        client_payload={"n": 1},
        delivery_id="d1",
    )
    second = queue.enqueue(
        repository="owner/a",
        client_payload={"n": 1},
        delivery_id="d1",
    )
    assert first.id == second.id

    claimed = queue.claim_next()
    assert claimed is not None
    assert claimed.status == "running"
    assert queue.claim_next() is None

    queue.mark_succeeded(claimed, reason="ok")
    done = queue.load(claimed.id)
    assert done is not None
    assert done.status == "succeeded"
    stats = queue.stats()
    assert stats.backend == "redis"
    assert stats.succeeded == 1


def test_redis_retry_then_dead(tmp_path: Path) -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = RedisJobQueue(_settings(tmp_path, max_attempts=2), client=client)
    job = queue.enqueue(repository="owner/repo", client_payload={}, delivery_id="x")
    claimed = queue.claim_next()
    assert claimed is not None
    queue.mark_failure(claimed, error="boom")
    again = queue.claim_next()
    assert again is not None
    queue.mark_failure(again, error="boom2")
    dead = queue.load(job.id)
    assert dead is not None
    assert dead.status == "dead"
