from __future__ import annotations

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
from issue_fix_bot.webhook import WEBHOOK_DISPATCH_EVENT, WebhookDecision


@dataclass(frozen=True)
class DispatchPlan:
    repository: str
    allowed: bool
    reason: str
    effective: EffectiveBotConfig | None = None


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


@dataclass(frozen=True)
class FleetStatusReport:
    repositories: list[FleetRepoStatus]
    fleet_path: Path | None
    fleet_daily_cost_limit: float | None
    fleet_daily_cost_usd: float
    enabled_count: int
    disabled_count: int


def plan_dispatch(
    repository: str,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
) -> DispatchPlan:
    if not repository or "/" not in repository:
        return DispatchPlan(
            repository=repository or "",
            allowed=False,
            reason="repository must be owner/name",
        )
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
        )
    return DispatchPlan(
        repository=repository,
        allowed=True,
        reason="allowed by fleet policy",
        effective=effective,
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

    token = resolve_token_for_repository(decision.repository, token_env)
    factory = client_factory or GitHubClient
    client = factory(token)
    client.create_repository_dispatch(
        client.get_repo(decision.repository),
        event_type=WEBHOOK_DISPATCH_EVENT,
        client_payload=decision.client_payload,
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
) -> FleetStatusReport:
    path = fleet_path if fleet_path is not None else default_fleet_path(repo_root)
    fleet = load_fleet_config(path) if path.exists() else FleetConfig()
    resolved_fleet_path = path if path.exists() else None

    credentials = load_app_credentials_from_env()
    if credentials is None:
        raise RuntimeError(
            "fleet status requires ISSUE_FIX_BOT_APP_ID and ISSUE_FIX_BOT_APP_PRIVATE_KEY"
        )
    lister = list_repos or list_installed_repositories
    installed: list[InstalledRepository] = lister(credentials)

    factory = client_factory or GitHubClient
    rows: list[FleetRepoStatus] = []
    fleet_total = 0.0

    for item in installed:
        effective = load_effective_bot_config(
            repo_root,
            repository=item.full_name,
            fleet_path=fleet_path,
        )
        daily_cost: float | None = None
        cost_error: str | None = None
        if include_costs and effective.enabled:
            try:
                token = resolve_token_for_repository(item.full_name)
                client = factory(token)
                texts = client.list_cost_ledger_comments(client.get_repo(item.full_name))
                summary: DailyCostSummary = summarize_daily_cost(
                    texts,
                    daily_limit=effective.config.daily_cost_limit,
                )
                daily_cost = summary.total_usd
                fleet_total += daily_cost
            except Exception as exc:  # noqa: BLE001 - status must stay available
                cost_error = f"{type(exc).__name__}: {exc}"

        rows.append(
            FleetRepoStatus(
                repository=item.full_name,
                installation_id=item.installation_id,
                private=item.private,
                enabled=effective.enabled,
                disabled_reason=effective.disabled_reason,
                daily_cost_usd=daily_cost,
                daily_cost_limit=effective.config.daily_cost_limit if effective.enabled else None,
                cost_error=cost_error,
            )
        )

    enabled_count = sum(1 for row in rows if row.enabled)
    return FleetStatusReport(
        repositories=rows,
        fleet_path=resolved_fleet_path,
        fleet_daily_cost_limit=fleet.fleet_daily_cost_limit,
        fleet_daily_cost_usd=fleet_total,
        enabled_count=enabled_count,
        disabled_count=len(rows) - enabled_count,
    )
