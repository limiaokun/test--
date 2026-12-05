"""P4: Planning / Policy / Decision Center."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.policy import evaluate_plan_risk
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth_headers(settings, store, login: str = "alice"):
    user = store.upsert_user_from_github(
        {"id": 1, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def test_policy_risk_levels() -> None:
    low = evaluate_plan_risk(
        title="Fix README typo",
        affected_paths=["README.md", "docs/guide.md"],
    )
    assert low.risk_level == "low"
    assert low.policy_decision == "ALLOW"

    high = evaluate_plan_risk(
        title="Harden auth",
        affected_paths=["src/auth/login.py"],
    )
    assert high.risk_level == "high"
    assert high.policy_decision == "REQUIRE_APPROVAL"

    critical = evaluate_plan_risk(
        title="Expose secrets",
        affected_paths=[".env.production"],
    )
    assert critical.risk_level == "critical"
    assert critical.policy_decision == "DENY"


def test_plans_api_auto_allow_and_high_approval(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    low = handle_platform_request(
        method="POST",
        path="/api/plans",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "project_id": project.id,
                "title": "Docs polish",
                "goal": "Update documentation wording",
                "tasks": [
                    {
                        "title": "Edit docs",
                        "acceptance": "README updated",
                        "affected_paths": ["README.md"],
                    }
                ],
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert low is not None and low.status == 200
    low_body = json.loads(low.body)
    assert low_body["plan"]["status"] == "READY"
    assert low_body["plan"]["policy_decision"] == "ALLOW"
    assert low_body["decision"] is None

    high = handle_platform_request(
        method="POST",
        path="/api/plans",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "project_id": project.id,
                "title": "Auth refactor",
                "tech_approach": "touch authentication middleware",
                "tasks": [
                    {
                        "title": "Change login",
                        "affected_paths": ["auth/oauth.py"],
                    }
                ],
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert high is not None and high.status == 200
    high_body = json.loads(high.body)
    assert high_body["plan"]["status"] == "AWAITING_APPROVAL"
    assert high_body["decision"]["status"] == "PENDING"
    decision_id = high_body["decision"]["id"]
    plan_id = high_body["plan"]["id"]

    resolved = handle_platform_request(
        method="POST",
        path=f"/api/decisions/{decision_id}/resolve",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"outcome": "APPROVED", "reason": "looks safe"}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert resolved is not None and resolved.status == 200
    resolved_body = json.loads(resolved.body)
    assert resolved_body["decision"]["status"] == "APPROVED"
    assert resolved_body["plan"]["status"] == "APPROVED"
    assert resolved_body["plan"]["id"] == plan_id

    detail = handle_platform_request(
        method="GET",
        path=f"/api/plans/{plan_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    assert json.loads(detail.body)["plan"]["status"] == "APPROVED"


def test_critical_plan_denied(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    denied = handle_platform_request(
        method="POST",
        path="/api/plans",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "project_id": project.id,
                "title": "Ship prod secrets",
                "tasks": [{"title": "edit env", "affected_paths": [".env"]}],
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert denied is not None and denied.status == 200
    body = json.loads(denied.body)
    assert body["plan"]["policy_decision"] == "DENY"
    assert body["plan"]["status"] == "REJECTED"
    assert body["decision"] is None
