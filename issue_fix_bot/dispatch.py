from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from issue_fix_bot.cost import DailyCostSummary, summarize_daily_cost
from issue_fix_bot.fleet import (
    EffectiveBotConfig,
    FleetConfig,
    default_fleet_path,
    load_effective_bot_config,
    load_fleet_config,
)
from issue_fix_bot.github_app import (
    InstalledRepository,
    list_installed_repositories,
    load_app_credentials_from_env,
    resolve_token_for_repository,
)
from issue_fix_bot.github_client import GitHubClient
from issue_fix_bot.platform.bindings import (
    list_all_enabled_bindings,
    lookup_binding,
    open_platform_store,
    platform_allowlist_active,
)
from issue_fix_bot.webhook import WEBHOOK_DISPATCH_EVENT, WebhookDecision


@dataclass(frozen=True)
class DispatchPlan:
    repository: str
    allowed: bool
    reason: str
    effective: EffectiveBotConfig | None = None
    installation_id: int | None = None


@dataclass(frozen=True)
class DispatchResult:
    repository: str
    dispatched: bool
    reason: str
    dry_run: bool = False


@dataclass(frozen=True)
class FleetRepoStatus:
    repository: str
    installation_id: int
    private: bool
    enabled: bool
    disabled_reason: str | None
    daily_cost_usd: float | None
    daily_cost_limit: float | None
    cost_error: str | None = None
    bound: bool = False
    source: str = "fleet"


@dataclass(frozen=True)
class FleetStatusReport:
    repositories: list[FleetRepoStatus]
    fleet_path: Path | None
    fleet_daily_cost_limit: float | None
    fleet_daily_cost_usd: float
    enabled_count: int
    disabled_count: int
    platform_allowlist_active: bool = False


def plan_dispatch(
    repository: str,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> DispatchPlan:
    if not repository or "/" not in repository:
        return DispatchPlan(
            repository=repository or "",
            allowed=False,
            reason="repository must be owner/name",
        )

    store = open_platform_store(repo_root, env=env)
    installation_id: int | None = None
    if platform_allowlist_active(repo_root, env=env, store=store):
        found = lookup_binding(store, repository)
        if found.disabled:
            return DispatchPlan(
                repository=repository,
                allowed=False,
                reason="platform: disabled",
            )
        if found.row is None:
            return DispatchPlan(
                repository=repository,
                allowed=False,
                reason="platform: not_bound",
            )
        installation_id = found.row.installation_id

    effective = load_effective_bot_config(
        repo_root,
        repository=repository,
        fleet_path=fleet_path,
    )
    if not effective.enabled:
        return DispatchPlan(
            repository=repository,
            allowed=False,
            reason=effective.disabled_reason or "disabled by fleet config",
            effective=effective,
            installation_id=installation_id,
        )
    reason = (
        "allowed by platform binding and fleet policy"
        if installation_id is not None
        else "allowed by fleet policy"
    )
    return DispatchPlan(
        repository=repository,
        allowed=True,
        reason=reason,
        effective=effective,
        installation_id=installation_id,
    )


def execute_dispatch(
    decision: WebhookDecision,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    dry_run: bool = False,
    client_factory: Any | None = None,
    token_env: dict[str, str] | None = None,
) -> DispatchResult:
    if not decision.should_dispatch:
        return DispatchResult(
            repository=decision.repository or "",
            dispatched=False,
            reason=decision.reason,
            dry_run=dry_run,
        )
    if not decision.repository or decision.client_payload is None:
        return DispatchResult(
            repository=decision.repository or "",
            dispatched=False,
            reason="dispatch requested but repository/payload missing",
            dry_run=dry_run,
        )

    plan = plan_dispatch(
        decision.repository,
        repo_root=repo_root,
        fleet_path=fleet_path,
        env=token_env,
    )
    if not plan.allowed:
        return DispatchResult(
            repository=decision.repository,
            dispatched=False,
            reason=plan.reason,
            dry_run=dry_run,
        )

    if dry_run:
        return DispatchResult(
            repository=decision.repository,
            dispatched=False,
            reason=f"dry-run: would dispatch {WEBHOOK_DISPATCH_EVENT}",
            dry_run=True,
        )

    from issue_fix_bot.platform.provider_config import apply_provider_to_payload_for_repo

    payload = apply_provider_to_payload_for_repo(
        repo_root=repo_root,
        repository=decision.repository,
        payload=dict(decision.client_payload),
        env=token_env,
    )
    token = resolve_token_for_repository(
        decision.repository,
        token_env,
        installation_id=plan.installation_id,
    )
    factory = client_factory or GitHubClient
    client = factory(token)
    client.create_repository_dispatch(
        client.get_repo(decision.repository),
        event_type=WEBHOOK_DISPATCH_EVENT,
        client_payload=payload,
    )
    return DispatchResult(
        repository=decision.repository,
        dispatched=True,
        reason=f"dispatched {WEBHOOK_DISPATCH_EVENT}",
        dry_run=False,
    )


def collect_fleet_status(
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    include_costs: bool = True,
    client_factory: Any | None = None,
    list_repos: Any | None = None,
    env: dict[str, str] | None = None,
) -> FleetStatusReport:
    path = fleet_path if fleet_path is not None else default_fleet_path(repo_root)
    fleet = load_fleet_config(path) if path.exists() else FleetConfig()
    resolved_fleet_path = path if path.exists() else None

    store = open_platform_store(repo_root, env=env)
    allowlist_on = platform_allowlist_active(repo_root, env=env, store=store)
    bindings = {row.full_name: row for row in list_all_enabled_bindings(store)}

    credentials = load_app_credentials_from_env(env)
    installed: list[InstalledRepository] = []
    if credentials is not None:
        lister = list_repos or list_installed_repositories
        installed = lister(credentials)
    elif list_repos is not None:
        # Tests may inject list_repos without real App credentials.
        installed = list_repos(None)

    factory = client_factory or GitHubClient
    rows_by_name: dict[str, FleetRepoStatus] = {}
    fleet_total = 0.0
    # Fail-fast circuit for console status: stop remote cost lookups after repeated errors
    # or when the whole collect call exceeds a short budget.
    cost_failures = 0
    cost_lookup_disabled = False
    cost_deadline = time.monotonic() + 8.0

    def _build_row(
        *,
        full_name: str,
        installation_id: int,
        private: bool,
        bound: bool,
        source: str,
    ) -> FleetRepoStatus:
        nonlocal cost_failures, cost_lookup_disabled
        plan = plan_dispatch(
            full_name,
            repo_root=repo_root,
            fleet_path=fleet_path,
            env=env,
        )
        effective = plan.effective or load_effective_bot_config(
            repo_root,
            repository=full_name,
            fleet_path=fleet_path,
        )
        enabled = plan.allowed
        disabled_reason = None if enabled else plan.reason
        daily_cost: float | None = None
        cost_error: str | None = None
        if include_costs and enabled and credentials is not None:
            if cost_lookup_disabled or time.monotonic() > cost_deadline:
                cost_error = "skipped: cost lookup circuit open"
            else:
                try:
                    token = resolve_token_for_repository(
                        full_name,
                        env,
                        installation_id=plan.installation_id or installation_id,
                    )
                    client = factory(token)
                    texts = client.list_cost_ledger_comments(
                        client.get_repo(full_name),
                        create_if_missing=False,
                    )
                    summary: DailyCostSummary = summarize_daily_cost(
                        texts,
                        daily_limit=effective.config.daily_cost_limit,
                    )
                    daily_cost = summary.total_usd
                    cost_failures = 0
                except Exception as exc:  # noqa: BLE001 - status must stay available
                    cost_failures += 1
                    cost_error = f"{type(exc).__name__}: {exc}"
                    if cost_failures >= 2:
                        cost_lookup_disabled = True
        return FleetRepoStatus(
            repository=full_name,
            installation_id=installation_id,
            private=private,
            enabled=enabled,
            disabled_reason=disabled_reason,
            daily_cost_usd=daily_cost,
            daily_cost_limit=effective.config.daily_cost_limit if enabled else None,
            cost_error=cost_error,
            bound=bound,
            source=source,
        )

    for item in installed:
        bound = item.full_name in bindings
        binding = bindings.get(item.full_name)
        installation_id = (
            binding.installation_id if binding is not None else item.installation_id
        )
        private = binding.private if binding is not None else item.private
        source = "platform" if bound else "fleet"
        # When platform allowlist is on, unbound installed repos are still listed but disabled.
        row = _build_row(
            full_name=item.full_name,
            installation_id=installation_id,
            private=private,
            bound=bound,
            source=source,
        )
        rows_by_name[item.full_name] = row
        if row.daily_cost_usd is not None:
            fleet_total += row.daily_cost_usd

    for full_name, binding in bindings.items():
        if full_name in rows_by_name:
            continue
        row = _build_row(
            full_name=full_name,
            installation_id=binding.installation_id,
            private=binding.private,
            bound=True,
            source="platform",
        )
        rows_by_name[full_name] = row
        if row.daily_cost_usd is not None:
            fleet_total += row.daily_cost_usd

    rows = sorted(rows_by_name.values(), key=lambda item: item.repository.lower())
    enabled_count = sum(1 for row in rows if row.enabled)
    return FleetStatusReport(
        repositories=rows,
        fleet_path=resolved_fleet_path,
        fleet_daily_cost_limit=fleet.fleet_daily_cost_limit,
        fleet_daily_cost_usd=fleet_total,
        enabled_count=enabled_count,
        disabled_count=len(rows) - enabled_count,
        platform_allowlist_active=allowlist_on,
    )
