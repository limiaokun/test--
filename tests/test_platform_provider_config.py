"""Phase 3: provider_configs encrypt, API mask, tenant isolation, enqueue merge."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.provider_config import merge_provider_into_payload
from issue_fix_bot.platform.secrets import decrypt_secret, encrypt_secret, mask_api_key
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import JobQueue, QueueSettings, enqueue_webhook_decision
from issue_fix_bot.webhook import WebhookDecision


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_CONFIG_SECRET": "test-config-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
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


def _bind(store: PlatformStore, *, tenant_id: int, full_name: str, installation_id: int = 42):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=installation_id,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=installation_id,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def test_encrypt_roundtrip_and_mask() -> None:
    secret = "cfg-secret"
    token = encrypt_secret("sk-live-abcdef123456", secret=secret)
    assert decrypt_secret(token, secret=secret) == "sk-live-abcdef123456"
    assert "abcdef" not in (mask_api_key("sk-live-abcdef123456") or "")


def test_put_get_masks_key_and_empty_keeps(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _session(store, settings, login="alice", github_id=1)

    put = handle_platform_request(
        method="PUT",
        path="/api/settings/model",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "provider": "deepseek",
                "model": "deepseek/deepseek-flash",
                "api_key": "sk-secret-value-9999",
                "fallback_models": ["deepseek/deepseek-chat"],
                "cost_limit": 2.5,
            }
        ).encode(),
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert put is not None and put.status == 200
    body = json.loads(put.body)
    assert body["settings"]["api_key_set"] is True
    assert "sk-secret-value-9999" not in put.body.decode("utf-8")
    assert body["settings"]["model"] == "deepseek/deepseek-flash"

    row = store.get_provider_config(tenant.id)
    assert row is not None and row.api_key_encrypted
    assert (
        decrypt_secret(row.api_key_encrypted, secret=settings.config_secret)
        == "sk-secret-value-9999"
    )

    keep = handle_platform_request(
        method="PUT",
        path="/api/settings/model",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"model": "deepseek/deepseek-chat", "api_key": ""}).encode(),
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert keep is not None and keep.status == 200
    row2 = store.get_provider_config(tenant.id)
    assert row2 is not None
    assert row2.model == "deepseek/deepseek-chat"
    assert decrypt_secret(row2.api_key_encrypted or "", secret=settings.config_secret) == (
        "sk-secret-value-9999"
    )

    got = handle_platform_request(
        method="GET",
        path="/api/settings/model",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert got is not None and got.status == 200
    assert "sk-secret-value-9999" not in got.body.decode("utf-8")
    assert json.loads(got.body)["api_key_set"] is True


def test_tenant_isolation_provider_config(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _a, alice_tenant, alice_headers = _session(store, settings, login="alice", github_id=1)
    _b, _bob_tenant, bob_headers = _session(store, settings, login="bob", github_id=2)

    handle_platform_request(
        method="PUT",
        path="/api/settings/model",
        headers={**alice_headers, "Content-Type": "application/json"},
        body=json.dumps({"model": "alice/model", "api_key": "alice-key-xxxx"}).encode(),
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )

    bob_get = handle_platform_request(
        method="GET",
        path="/api/settings/model",
        headers=bob_headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert bob_get is not None and bob_get.status == 200
    bob_body = json.loads(bob_get.body)
    assert bob_body["model"] is None
    assert bob_body["api_key_set"] is False

    alice_row = store.get_provider_config(alice_tenant.id)
    assert alice_row is not None and alice_row.model == "alice/model"


def test_enqueue_merges_platform_model(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, _headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id, full_name="alice/demo")
    store.upsert_provider_config(
        tenant_id=tenant.id,
        provider="deepseek",
        model="deepseek/platform-model",
        fallback_models_json='["deepseek/deepseek-chat"]',
        mode_models_json="{}",
    )

    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d-model",
        repository="alice/demo",
        reason="dispatch fix",
        client_payload={
            "issue": {"number": 9, "title": "x"},
            "comment": {"body": "@bot fix"},
        },
    )
    queue = JobQueue(QueueSettings(enabled=True, directory=tmp_path / ".issue-fix-bot" / "queue"))
    job = enqueue_webhook_decision(decision, repo_root=tmp_path, queue=queue)
    assert job is not None
    assert job.client_payload.get("model") == "deepseek/platform-model"
    assert job.client_payload.get("fallback_models") == ["deepseek/deepseek-chat"]


def test_merge_does_not_override_existing_model() -> None:
    from issue_fix_bot.platform.store import ProviderConfigRow

    row = ProviderConfigRow(
        id=1,
        tenant_id=1,
        provider="deepseek",
        api_base_url=None,
        api_key_encrypted=None,
        model="platform/model",
        fallback_models_json="[]",
        mode_models_json="{}",
        cost_limit=None,
        daily_cost_limit=None,
        max_steps=None,
        timeout_seconds=None,
        created_at="t",
        updated_at="t",
    )
    out = merge_provider_into_payload({"model": "explicit/model"}, row)
    assert out["model"] == "explicit/model"
