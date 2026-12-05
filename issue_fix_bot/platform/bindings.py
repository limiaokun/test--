"""Read-only platform repository bindings for dispatch allowlisting."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from issue_fix_bot.platform.bootstrap import create_platform
from issue_fix_bot.platform.store import PlatformStore, RepoRow


@dataclass(frozen=True)
class BindingLookup:
    """Result of looking up a repository in the platform bindings table."""

    row: RepoRow | None
    """Enabled binding when found; None if missing or disabled."""

    disabled: bool = False
    """True when a row exists for full_name but enabled=0."""


def open_platform_store(
    repo_root: Path,
    *,
    env: dict[str, str] | None = None,
) -> PlatformStore | None:
    _settings, store = create_platform(repo_root=repo_root, env=env)
    return store


def has_any_enabled_bindings(store: PlatformStore | None) -> bool:
    if store is None:
        return False
    return store.has_any_enabled_repositories()


def platform_allowlist_active(
    repo_root: Path,
    *,
    env: dict[str, str] | None = None,
    store: PlatformStore | None = None,
) -> bool:
    resolved = store if store is not None else open_platform_store(repo_root, env=env)
    return has_any_enabled_bindings(resolved)


def get_enabled_binding(
    store: PlatformStore | None,
    full_name: str,
) -> RepoRow | None:
    if store is None or not full_name:
        return None
    return store.get_enabled_repository(full_name)


def lookup_binding(
    store: PlatformStore | None,
    full_name: str,
) -> BindingLookup:
    if store is None or not full_name:
        return BindingLookup(row=None, disabled=False)
    enabled = store.get_enabled_repository(full_name)
    if enabled is not None:
        return BindingLookup(row=enabled, disabled=False)
    any_row = store.get_repository_by_full_name(full_name)
    if any_row is not None and not any_row.enabled:
        return BindingLookup(row=None, disabled=True)
    return BindingLookup(row=None, disabled=False)


def list_all_enabled_bindings(store: PlatformStore | None) -> list[RepoRow]:
    if store is None:
        return []
    return store.list_all_enabled_repositories()
