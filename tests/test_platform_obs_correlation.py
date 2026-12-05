"""P9 OBS-001/007: correlation IDs + audit query filters."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.correlation import new_correlation_id, resolve_correlation_id
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def test_resolve_correlation_from_header() -> None:
    cid = resolve_correlation_id({"X-Correlation-ID": "corr_abc12345deadbeef"})
    assert cid == "corr_abc12345deadbeef"
    generated = resolve_correlation_id({})
    assert generated.startswith("corr_")


def test_audit_stores_and_filters_correlation(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    corr = new_correlation_id()

    resp = handle_platform_request(
        method="GET",
        path="/api/auth/me",
        headers={**headers, "X-Correlation-ID": corr},
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    assert resp.headers and resp.headers.get("X-Correlation-ID") == corr

    record_audit(
        store,
        tenant_id=tenant.id,
        user_id=user.id,
        action="agent.instance.execute",
        resource_type="agent_instance",
        resource_id="inst_demo",
        detail={"mode": "fix"},
        correlation_id=corr,
    )
    record_audit(
        store,
        tenant_id=tenant.id,
        user_id=user.id,
        action="repository.bind",
        resource_type="repository",
        resource_id="alice/demo",
        detail={"enabled": True},
        correlation_id=new_correlation_id(),
    )

    listed = handle_platform_request(
        method="GET",
        path=f"/api/audit-logs?correlation_id={corr}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert listed is not None and listed.status == 200
    body = json.loads(listed.body)
    assert len(body["logs"]) == 1
    assert body["logs"][0]["correlation_id"] == corr
    assert body["logs"][0]["action"] == "agent.instance.execute"

    traced = handle_platform_request(
        method="GET",
        path=f"/api/traces/{corr}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert traced is not None and traced.status == 200
    trace_body = json.loads(traced.body)
    assert trace_body["count"] == 1
    assert trace_body["correlation_id"] == corr

    searched = handle_platform_request(
        method="GET",
        path="/api/audit-logs?q=inst_demo",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert searched is not None and searched.status == 200
    assert any(row["resource_id"] == "inst_demo" for row in json.loads(searched.body)["logs"])
