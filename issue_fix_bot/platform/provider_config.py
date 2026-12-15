"""Tenant provider/model settings helpers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.secrets import decrypt_secret, encrypt_secret, mask_api_key
from issue_fix_bot.platform.store import PlatformStore, ProviderConfigRow

_PROVIDER_ENV_KEYS = {
    "deepseek": "DEEPSEEK_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [str(item).strip() for item in data if str(item).strip()]


def _parse_json_object(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(value, str) and value.strip():
            out[str(key)] = value.strip()
    return out


def provider_public_dict(
    row: ProviderConfigRow | None,
    *,
    config_secret: str,
) -> dict[str, Any]:
    if row is None:
        return {
            "provider": "deepseek",
            "api_base_url": None,
            "api_key_set": False,
            "api_key_masked": None,
            "model": None,
            "fallback_models": [],
            "mode_models": {},
            "cost_limit": None,
            "daily_cost_limit": None,
            "max_steps": None,
            "timeout_seconds": None,
            "agent_backend": None,
        }
    plaintext = None
    if row.api_key_encrypted:
        plaintext = decrypt_secret(row.api_key_encrypted, secret=config_secret)
    return {
        "provider": row.provider,
        "api_base_url": row.api_base_url,
        "api_key_set": bool(row.api_key_encrypted),
        "api_key_masked": mask_api_key(plaintext),
        "model": row.model,
        "fallback_models": _parse_json_list(row.fallback_models_json),
        "mode_models": _parse_json_object(row.mode_models_json),
        "cost_limit": row.cost_limit,
        "daily_cost_limit": row.daily_cost_limit,
        "max_steps": row.max_steps,
        "timeout_seconds": row.timeout_seconds,
        "agent_backend": row.agent_backend,
    }


def upsert_from_payload(
    store: PlatformStore,
    *,
    tenant_id: int,
    payload: dict[str, Any],
    config_secret: str,
) -> ProviderConfigRow:
    existing = store.get_provider_config(tenant_id)
    provider = str(payload.get("provider") or (existing.provider if existing else "deepseek")).strip()
    api_base = payload.get("api_base_url")
    if api_base is not None:
        api_base = str(api_base).strip() or None
    elif existing:
        api_base = existing.api_base_url

    api_key_raw = payload.get("api_key")
    keep_api_key = False
    clear_api_key = False
    encrypted: str | None = None
    if api_key_raw is None or (isinstance(api_key_raw, str) and not api_key_raw.strip()):
        keep_api_key = True
    elif isinstance(api_key_raw, str) and api_key_raw.strip() in {"", "-"}:
        keep_api_key = True
    else:
        encrypted = encrypt_secret(str(api_key_raw).strip(), secret=config_secret)

    model = payload.get("model")
    if model is not None:
        model = str(model).strip() or None
    elif existing:
        model = existing.model

    fallback = payload.get("fallback_models")
    if isinstance(fallback, list):
        fallback_json = json.dumps(
            [str(x).strip() for x in fallback if str(x).strip()],
            ensure_ascii=False,
        )
    elif existing:
        fallback_json = existing.fallback_models_json
    else:
        fallback_json = "[]"

    agent_backend_raw = payload.get("agent_backend")
    allowed_backends = {
        "api",
        "claude-code",
        "codex",
        "cursor-agent",
        "deepseek-harness",
    }
    if agent_backend_raw is not None:
        agent_backend = str(agent_backend_raw).strip().lower() or None
        if agent_backend is not None and agent_backend not in allowed_backends:
            raise ValueError("unknown agent_backend")
    elif existing:
        agent_backend = existing.agent_backend
    else:
        agent_backend = None

    mode_models = payload.get("mode_models")
    if isinstance(mode_models, dict):
        cleaned = {
            str(k): str(v).strip()
            for k, v in mode_models.items()
            if isinstance(v, str) and str(v).strip()
        }
        mode_json = json.dumps(cleaned, ensure_ascii=False)
    elif existing:
        mode_json = existing.mode_models_json
    else:
        mode_json = "{}"

    def _num(key: str, current: float | int | None) -> float | int | None:
        if key not in payload:
            return current
        value = payload.get(key)
        if value is None or value == "":
            return None
        if key in {"max_steps", "timeout_seconds"}:
            return int(value)
        return float(value)

    return store.upsert_provider_config(
        tenant_id=tenant_id,
        provider=provider or "deepseek",
        api_base_url=api_base,
        api_key_encrypted=encrypted,
        keep_api_key=keep_api_key,
        clear_api_key=clear_api_key,
        model=model,
        fallback_models_json=fallback_json,
        mode_models_json=mode_json,
        cost_limit=_num("cost_limit", existing.cost_limit if existing else None),  # type: ignore[arg-type]
        daily_cost_limit=_num(
            "daily_cost_limit", existing.daily_cost_limit if existing else None
        ),  # type: ignore[arg-type]
        max_steps=_num("max_steps", existing.max_steps if existing else None),  # type: ignore[arg-type]
        timeout_seconds=_num(
            "timeout_seconds", existing.timeout_seconds if existing else None
        ),  # type: ignore[arg-type]
        agent_backend=agent_backend,
    )


def merge_provider_into_payload(
    payload: dict[str, Any],
    row: ProviderConfigRow | None,
) -> dict[str, Any]:
    """Stamp platform model prefs into client_payload when missing."""
    if row is None:
        return payload
    out = dict(payload)
    if row.model and not (isinstance(out.get("model"), str) and out["model"].strip()):
        out["model"] = row.model
    fallbacks = _parse_json_list(row.fallback_models_json)
    if fallbacks and "fallback_models" not in out:
        out["fallback_models"] = fallbacks
    modes = _parse_json_object(row.mode_models_json)
    if modes and "mode_models" not in out:
        out["mode_models"] = modes
    if row.cost_limit is not None and "cost_limit" not in out:
        out["cost_limit"] = row.cost_limit
    if row.daily_cost_limit is not None and "daily_cost_limit" not in out:
        out["daily_cost_limit"] = row.daily_cost_limit
    if row.max_steps is not None and "max_steps" not in out:
        out["max_steps"] = row.max_steps
    if row.timeout_seconds is not None and "timeout_seconds" not in out:
        out["timeout_seconds"] = row.timeout_seconds
    if row.agent_backend and "agent_backend" not in out:
        out["agent_backend"] = row.agent_backend
    return out


def apply_provider_to_payload_for_repo(
    *,
    repo_root: Path,
    repository: str,
    payload: dict[str, Any],
    env: dict[str, str] | None = None,
    store: PlatformStore | None = None,
    config_secret: str | None = None,
) -> dict[str, Any]:
    from issue_fix_bot.platform.bindings import open_platform_store
    from issue_fix_bot.platform.bootstrap import create_platform
    from issue_fix_bot.platform.tasks import resolve_tenant_id_for_repository

    resolved = store
    secret = config_secret
    if resolved is None:
        settings, resolved = create_platform(repo_root=repo_root, env=env)
        if settings is not None:
            secret = settings.config_secret
        elif resolved is None:
            resolved = open_platform_store(repo_root, env=env)
    if resolved is None:
        return payload
    tenant_id = resolve_tenant_id_for_repository(resolved, repository)
    if tenant_id is None:
        return payload
    row = resolved.get_provider_config(tenant_id)
    return merge_provider_into_payload(payload, row)


def maybe_apply_platform_provider_env(
    *,
    repo_root: Path,
    env: dict[str, str] | None = None,
    tenant_id: int | None = None,
) -> None:
    """Best-effort: inject decrypted API key into process env for local agent runs."""
    try:
        from issue_fix_bot.platform.bootstrap import create_platform

        settings, store = create_platform(repo_root=repo_root, env=env)
        if settings is None or store is None:
            return
        tid = tenant_id
        if tid is None:
            # Prefer first tenant that has a provider config
            with store.db.connect() as conn:
                row = conn.execute(
                    "SELECT tenant_id FROM provider_configs ORDER BY id ASC LIMIT 1"
                ).fetchone()
            if row is None:
                return
            tid = int(row["tenant_id"])
        cfg = store.get_provider_config(tid)
        if cfg is None:
            return
        target = os.environ if env is None else env
        if cfg.agent_backend and not (target.get("ISSUE_FIX_BOT_AGENT_BACKEND") or "").strip():
            target["ISSUE_FIX_BOT_AGENT_BACKEND"] = cfg.agent_backend
        if not cfg.api_key_encrypted:
            return
        key = decrypt_secret(cfg.api_key_encrypted, secret=settings.config_secret)
        if not key:
            return
        env_key = _PROVIDER_ENV_KEYS.get(cfg.provider.lower(), "OPENAI_API_KEY")
        if not (target.get(env_key) or "").strip():
            target[env_key] = key
        if cfg.api_base_url and not (target.get("OPENAI_API_BASE") or "").strip():
            target["OPENAI_API_BASE"] = cfg.api_base_url
        if cfg.model and not (target.get("ISSUE_FIX_BOT_MODEL") or "").strip():
            target["ISSUE_FIX_BOT_MODEL"] = cfg.model
    except Exception as exc:  # noqa: BLE001
        print(f"warning: platform provider env inject failed: {type(exc).__name__}: {exc}")
