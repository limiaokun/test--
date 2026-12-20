import argparse
import html
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from issue_fix_bot import __version__
from issue_fix_bot.cost import CostEntry, format_cost_lines, summarize_daily_cost
from issue_fix_bot.github_client import GitHubClient
from issue_fix_bot.models import AgentResult, RunContext, TestResult
from issue_fix_bot.prepare import prepare_run
from issue_fix_bot.prepare_ci import prepare_ci_run
from issue_fix_bot.process import normalize_no_proxy_env
from issue_fix_bot.publisher import publish_changes


def _ping(_args: argparse.Namespace) -> int:
    print("pong")
    return 0


def _status(_args: argparse.Namespace) -> int:
    print("ok")
    return 0


def _doctor(args: argparse.Namespace) -> int:
    """REL-021/022: print first-boot / env readiness report."""
    from issue_fix_bot.platform.bootstrap import create_platform
    from issue_fix_bot.platform.setup_check import collect_setup_status, format_doctor_report

    repo_root = Path(args.repo_root).resolve()
    settings, store = create_platform(repo_root=repo_root)
    if settings is None or store is None:
        print("platform disabled (ISSUE_FIX_BOT_PLATFORM_ENABLED=0)")
        return 1
    status = collect_setup_status(
        settings=settings,
        store=store,
        repo_root=repo_root,
        check_redis=not args.skip_redis,
    )
    print(format_doctor_report(status), end="")
    return 0 if status.ready else 2


def _runtime_list(args: argparse.Namespace) -> int:
    import json

    from issue_fix_bot.backends import detect_runtimes, render_runtime_table

    runtimes = detect_runtimes(use_cache=not args.no_cache)
    if args.json_output:
        print(
            json.dumps(
                [item.to_dict() for item in runtimes],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_runtime_table(runtimes), end="")
    return 0


def _db_status(args: argparse.Namespace) -> int:
    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.migrate import format_migration_status, migration_status

    repo_root = Path(args.repo_root).resolve()
    settings = load_platform_settings(repo_root=repo_root)
    if not settings.enabled:
        print("platform disabled")
        return 1
    # Read-only: do not open PlatformDB (opening would auto-apply migrations).
    status = migration_status(settings.db_path)
    print(format_migration_status(status), end="")
    return 0 if status.up_to_date else 2


def _db_migrate(args: argparse.Namespace) -> int:
    import json

    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.migrate import upgrade_database

    repo_root = Path(args.repo_root).resolve()
    settings = load_platform_settings(repo_root=repo_root)
    if not settings.enabled:
        print("platform disabled")
        return 1
    result = upgrade_database(
        settings.db_path,
        do_backup=bool(args.backup),
        backup_dir=Path(args.backup_dir) if args.backup_dir else None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2


def _db_restore(args: argparse.Namespace) -> int:
    import json

    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.migrate import restore_database

    repo_root = Path(args.repo_root).resolve()
    settings = load_platform_settings(repo_root=repo_root)
    if not settings.enabled:
        print("platform disabled")
        return 1
    result = restore_database(
        Path(args.backup),
        settings.db_path if args.db_path is None else Path(args.db_path),
        safety_backup_dir=Path(args.safety_dir) if args.safety_dir else None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2


def _token() -> str:
    from issue_fix_bot.github_app import resolve_github_token

    return resolve_github_token()


def _prepare(args: argparse.Namespace) -> int:
    from issue_fix_bot.platform.provider_config import maybe_apply_platform_provider_env

    event_path = Path(args.event_path) if args.event_path else None
    if event_path is None:
        raise RuntimeError("--event-path or GITHUB_EVENT_PATH is required")
    github_output = Path(args.github_output) if args.github_output else None
    maybe_apply_platform_provider_env(repo_root=Path(args.repo_root))
    return prepare_run(
        event_path=event_path,
        repo_root=Path(args.repo_root),
        output_path=Path(args.output),
        github_output=github_output,
        token=_token(),
        trigger=args.trigger,
        model_override=args.model,
    )


def _prepare_ci(args: argparse.Namespace) -> int:
    event_path = Path(args.event_path) if args.event_path else None
    if event_path is None:
        raise RuntimeError("--event-path or GITHUB_EVENT_PATH is required")
    github_output = Path(args.github_output) if args.github_output else None
    return prepare_ci_run(
        event_path=event_path,
        repo_root=Path(args.repo_root),
        output_path=Path(args.output),
        github_output=github_output,
        token=_token(),
        model_override=args.model,
    )


def _enforce_cli_execution_policy(context: RunContext, *, repo_root: Path) -> None:
    """B1: CLI with Platform Plan binding must pass the same Execution Policy Gate.

    Without platform_plan_id / platform_agent_instance_id the run is independent and
    is NOT claimed to have passed platform Policy approval.
    """
    bound = bool(
        context.platform_plan_id or context.platform_agent_instance_id or context.platform_tenant_id
    )
    if not bound:
        print(
            "issue-fix-bot: CLI independent mode "
            "(no platform_plan_id / platform_agent_instance_id); "
            "not asserted as platform-policy-approved",
            file=sys.stderr,
        )
        return

    from issue_fix_bot.platform.bindings import open_platform_store
    from issue_fix_bot.platform.execution_policy import (
        ExecutionPolicyDenied,
        assert_execution_allowed,
    )

    store = open_platform_store(repo_root)
    if store is None:
        raise RuntimeError(
            "platform_plan binding present but platform store unavailable; "
            "refusing to bypass Execution Policy Gate"
        )

    tenant_id = context.platform_tenant_id
    if tenant_id is None and context.platform_agent_instance_id:
        # Resolve tenant from instance id across primary lookup is not global;
        # require explicit tenant when binding is used.
        raise RuntimeError("platform_tenant_id is required when binding CLI to Platform Plan")
    if tenant_id is None:
        raise RuntimeError("platform_tenant_id is required when platform_plan_id is set")

    try:
        assert_execution_allowed(
            store,
            tenant_id=int(tenant_id),
            instance_id=context.platform_agent_instance_id,
            plan_id=context.platform_plan_id,
            source="cli",
            requested_mode=context.mode,
            requested_repository=context.repository,
            audit=True,
        )
    except ExecutionPolicyDenied as exc:
        raise RuntimeError(
            f"execution_policy_denied:{exc.verdict.error_code}:{exc.verdict.reason}"
        ) from exc


def _agent(args: argparse.Namespace) -> int:
    from issue_fix_bot.agent_runner import run_agent
    from issue_fix_bot.platform.artifacts import maybe_index_cli_artifacts
    from issue_fix_bot.platform.provider_config import maybe_apply_platform_provider_env

    maybe_apply_platform_provider_env(repo_root=Path(args.repo_root))
    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    _enforce_cli_execution_policy(context, repo_root=Path(args.repo_root))
    output_dir = Path(args.output_dir)
    result = run_agent(
        context,
        repo_dir=Path(args.repo_root),
        output_dir=output_dir,
    )
    maybe_index_cli_artifacts(
        artifact_dir=output_dir,
        repo_root=Path(args.repo_root),
        context=context,
    )
    print(result.model_dump_json(indent=2))
    return 0 if result.status == "success" else 1


def _failure_message(result: AgentResult, *, mode: str) -> str:
    if mode == "explain":
        lines = [
            "只读分析失败，未发布结论。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
        ]
    elif mode == "review":
        lines = [
            "只读审查失败，未发布审查意见。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
        ]
    else:
        lines = [
            "自动修复失败，未创建 PR。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
            f"- 测试状态：`{result.test.status}`",
        ]
    if result.error:
        lines.append(f"- 错误：{result.error}")
    if result.test.output:
        lines.extend(
            [
                "",
                "<details><summary>测试输出</summary>",
                "",
                f"<pre>{html.escape(result.test.output[-3000:])}</pre>",
                "",
                "</details>",
            ]
        )
    return "\n".join(lines)


def _load_agent_result(artifact_dir: Path) -> AgentResult:
    result_path = artifact_dir / "agent-result.json"
    if result_path.exists():
        return AgentResult.model_validate_json(result_path.read_text(encoding="utf-8"))
    return AgentResult(
        status="failed",
        test=TestResult(status="not_run"),
        error="agent job did not produce a result artifact",
    )


def _record_cost(client: GitHubClient, context: RunContext, result: AgentResult) -> None:
    if result.cost is None:
        return
    entry = CostEntry(
        ts=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        cost_usd=result.cost.cost_usd,
        mode=context.mode,
        issue_number=context.issue_number,
        model_name=result.cost.model_name or context.model_name,
        api_calls=result.cost.api_calls,
        run_url=context.run_url,
        exit_status=result.exit_status,
    )
    try:
        client.record_cost_entry(client.get_repo(context.repository), entry)
    except Exception as exc:
        print(f"warning: failed to record cost entry: {exc}", file=sys.stderr)


def _daily_summary(client: GitHubClient, context: RunContext):
    limit = context.config.daily_cost_limit
    if limit is None:
        return None
    try:
        texts = client.list_cost_ledger_comments(client.get_repo(context.repository))
    except Exception as exc:
        print(f"warning: failed to load cost ledger: {exc}", file=sys.stderr)
        return None
    return summarize_daily_cost(texts, daily_limit=limit)


def _append_cost_footer(message: str, result: AgentResult, daily) -> str:
    lines = format_cost_lines(result.cost, daily=daily)
    if not lines:
        return message
    return message.rstrip() + "\n\n## Cost\n\n" + "\n".join(lines)


def _publish(args: argparse.Namespace) -> int:
    from issue_fix_bot.platform.artifacts import maybe_index_cli_artifacts

    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    if context.mode not in {"fix", "ci_fix"}:
        raise RuntimeError(f"publish requires fix or ci_fix mode, got {context.mode}")

    artifact_dir = Path(args.artifact_dir)
    result = _load_agent_result(artifact_dir)
    client = GitHubClient(_token())
    repo = client.get_repo(context.repository)
    issue = client.get_issue(repo, context.issue_number)
    _record_cost(client, context, result)
    daily = _daily_summary(client, context)

    exit_code = 0
    if result.status != "success" or result.test.status == "failed":
        client.post_status(
            issue,
            _append_cost_footer(_failure_message(result, mode="fix"), result, daily),
        )
    else:
        try:
            published = publish_changes(
                context,
                result,
                repo_dir=Path(args.repo_root),
                artifact_dir=artifact_dir,
                client=client,
            )
        except Exception as exc:
            client.post_status(
                issue,
                _append_cost_footer(f"修复已生成，但发布 PR 失败：`{exc}`", result, daily),
            )
            exit_code = 1
            published = None
        if exit_code == 0 and published is not None:
            if published.status == "skipped":
                message = f"检测到已有 PR，跳过重复发布：{published.pull_request_url}"
            else:
                prefix = "CI 自动修复已完成" if context.mode == "ci_fix" else "修复已完成"
                message = (
                    f"{prefix}并创建 Draft PR：{published.pull_request_url}\n\n请人工审查后再合并。"
                )
            client.post_status(issue, _append_cost_footer(message, result, daily))

    maybe_index_cli_artifacts(
        artifact_dir=artifact_dir,
        repo_root=Path(args.repo_root),
        context=context,
    )
    return exit_code


def _reply(args: argparse.Namespace) -> int:
    from issue_fix_bot.platform.artifacts import maybe_index_cli_artifacts

    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    if context.mode not in {"explain", "review"}:
        raise RuntimeError(f"reply requires explain or review mode, got {context.mode}")

    artifact_dir = Path(args.artifact_dir)
    result = _load_agent_result(artifact_dir)
    client = GitHubClient(_token())
    issue = client.get_issue(client.get_repo(context.repository), context.issue_number)
    _record_cost(client, context, result)
    daily = _daily_summary(client, context)

    if result.status != "success":
        client.post_status(
            issue,
            _append_cost_footer(_failure_message(result, mode=context.mode), result, daily),
        )
    else:
        analysis = result.submission.strip() or "（未生成分析内容）"
        if context.mode == "review":
            message = (
                "只读审查完成：\n\n"
                f"{analysis}\n\n"
                "---\n"
                "此回复由 `issue-fix-bot` 的 `@bot review` 生成，未修改仓库代码，也未批准/合并 PR。"
            )
        else:
            message = (
                "只读分析完成：\n\n"
                f"{analysis}\n\n"
                "---\n"
                "此回复由 `issue-fix-bot` 的 `@bot explain` 生成，未修改仓库代码。"
            )
        client.post_status(issue, _append_cost_footer(message, result, daily))

    maybe_index_cli_artifacts(
        artifact_dir=artifact_dir,
        repo_root=Path(args.repo_root),
        context=context,
    )
    return 0


def _webhook_verify(args: argparse.Namespace) -> int:
    from issue_fix_bot.webhook import load_webhook_secret, verify_signature

    secret = args.secret or load_webhook_secret()
    if not secret:
        raise RuntimeError("webhook secret required via --secret or ISSUE_FIX_BOT_WEBHOOK_SECRET")
    body = Path(args.body).read_bytes() if args.body else sys.stdin.buffer.read()
    signature = args.signature
    if args.signature_file:
        signature = Path(args.signature_file).read_text(encoding="utf-8").strip()
    ok = verify_signature(secret=secret, body=body, signature_header=signature)
    print("valid" if ok else "invalid")
    return 0 if ok else 1


def _dispatch_or_enqueue(decision, *, repo_root: Path, fleet_path: Path | None, dry_run: bool):
    from issue_fix_bot.dispatch import execute_dispatch
    from issue_fix_bot.queue import enqueue_webhook_decision, load_queue_settings

    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    if settings.enabled and decision.should_dispatch and not dry_run:
        try:
            job = enqueue_webhook_decision(
                decision,
                repo_root=repo_root,
                fleet_path=fleet_path,
            )
        except PermissionError as exc:
            return {
                "should_dispatch": True,
                "queued": False,
                "dispatched": False,
                "reason": str(exc),
                "repository": decision.repository,
                "delivery_id": decision.delivery_id,
            }
        if job is None:
            return {
                "should_dispatch": False,
                "queued": False,
                "dispatched": False,
                "reason": decision.reason,
                "repository": decision.repository,
                "delivery_id": decision.delivery_id,
            }
        return {
            "should_dispatch": True,
            "queued": True,
            "dispatched": False,
            "job_id": job.id,
            "reason": f"queued ({job.status})",
            "repository": job.repository,
            "delivery_id": decision.delivery_id,
        }

    result = execute_dispatch(
        decision,
        repo_root=repo_root,
        fleet_path=fleet_path,
        dry_run=dry_run,
    )
    return {
        "should_dispatch": decision.should_dispatch,
        "queued": False,
        "dispatched": result.dispatched,
        "reason": result.reason,
        "repository": result.repository,
        "delivery_id": decision.delivery_id,
        "dry_run": result.dry_run,
    }


def _webhook_handle(args: argparse.Namespace) -> int:
    import json

    from issue_fix_bot.webhook import handle_webhook_delivery, load_webhook_secret

    secret = args.secret or load_webhook_secret()
    if not secret:
        raise RuntimeError("webhook secret required via --secret or ISSUE_FIX_BOT_WEBHOOK_SECRET")
    body = Path(args.body).read_bytes()
    headers = {
        "X-Hub-Signature-256": args.signature,
        "X-GitHub-Event": args.event,
        "X-GitHub-Delivery": args.delivery or "local",
    }
    decision = handle_webhook_delivery(
        secret=secret,
        body=body,
        headers=headers,
        repo_root=Path(args.repo_root),
        probe_source="webhook-handle",
    )
    payload = _dispatch_or_enqueue(
        decision,
        repo_root=Path(args.repo_root),
        fleet_path=Path(args.fleet) if args.fleet else None,
        dry_run=args.dry_run,
    )
    print(json.dumps(payload, indent=2))
    return 0


def _webhook_serve(args: argparse.Namespace) -> int:
    from issue_fix_bot.webhook import load_webhook_secret, serve_webhook

    secret = args.secret or load_webhook_secret()
    if not secret:
        raise RuntimeError("webhook secret required via --secret or ISSUE_FIX_BOT_WEBHOOK_SECRET")
    repo_root = Path(args.repo_root)
    fleet_path = Path(args.fleet) if args.fleet else None

    def on_decision(decision) -> None:
        payload = _dispatch_or_enqueue(
            decision,
            repo_root=repo_root,
            fleet_path=fleet_path,
            dry_run=args.dry_run,
        )
        print(
            f"delivery={payload.get('delivery_id')} repo={payload.get('repository')} "
            f"queued={payload.get('queued')} dispatched={payload.get('dispatched')} "
            f"reason={payload.get('reason')}"
        )

    server = serve_webhook(
        host=args.host,
        port=args.port,
        secret=secret,
        on_decision=on_decision,
        repo_root=repo_root,
        probe_source="webhook-serve",
    )
    print(f"listening on http://{args.host}:{args.port}/webhook")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("shutting down")
        keeper = getattr(server, "webhook_heartbeat_keeper", None)
        if keeper is not None:
            keeper.stop()
        server.shutdown()
    return 0


def _queue_status(args: argparse.Namespace) -> int:
    from issue_fix_bot.queue import create_job_queue, load_queue_settings

    settings = load_queue_settings(
        repo_root=Path(args.repo_root),
        fleet_path=Path(args.fleet) if args.fleet else None,
    )
    stats = create_job_queue(settings).stats()
    print(f"backend: {settings.backend}")
    print(f"location: {stats.location or stats.directory}")
    print(f"enabled: {settings.enabled}")
    print(f"max_inflight: {settings.max_inflight}")
    print(f"max_attempts: {settings.max_attempts}")
    print(
        f"pending={stats.pending} running={stats.running} succeeded={stats.succeeded} "
        f"failed={stats.failed} dead={stats.dead}"
    )
    return 0


def _queue_worker(args: argparse.Namespace) -> int:
    from issue_fix_bot.platform.logging_setup import configure_logging
    from issue_fix_bot.queue import run_worker

    configure_logging(repo_root=Path(args.repo_root))
    processed = run_worker(
        repo_root=Path(args.repo_root),
        fleet_path=Path(args.fleet) if args.fleet else None,
        once=args.once,
        poll_interval=args.poll_interval,
    )
    if args.once:
        print(f"processed={processed}")
    return 0


def _console_serve(args: argparse.Namespace) -> int:
    import os

    from issue_fix_bot.auth import AuthDirectory
    from issue_fix_bot.console import serve_console
    from issue_fix_bot.platform.logging_setup import configure_logging

    configure_logging(repo_root=Path(args.repo_root))
    auth = None
    if args.token_env:
        token = (os.environ.get(args.token_env) or "").strip()
        if not token:
            raise RuntimeError(f"environment variable {args.token_env} is required but empty")
        auth = AuthDirectory.from_token(token, operator=args.operator)
    server = serve_console(
        host=args.host,
        port=args.port,
        repo_root=Path(args.repo_root),
        fleet_path=Path(args.fleet) if args.fleet else None,
        include_costs=not args.skip_costs,
        auth=auth,
    )
    auth_state = "enabled" if auth and auth.enabled else "disabled"
    from issue_fix_bot.console import resolve_frontend_dist

    dist = resolve_frontend_dist(Path(args.repo_root))
    ui = f"spa={dist}" if dist else "spa=missing (fallback HTML; run: cd frontend && npm run build)"
    print(f"console listening on http://{args.host}:{args.port}/ (auth={auth_state}, {ui})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("shutting down")
        server.shutdown()
    return 0


def _controlplane_serve(args: argparse.Namespace) -> int:
    from issue_fix_bot.controlplane import load_controlplane_config, serve_controlplane

    config_path = Path(args.config)
    config = load_controlplane_config(config_path)
    if args.host:
        config = config.model_copy(update={"host": args.host})
    if args.port is not None:
        config = config.model_copy(update={"port": args.port})
    server, stop_event, _worker = serve_controlplane(
        config=config,
        base_dir=config_path.parent.resolve(),
    )
    print(f"control plane listening on http://{config.host}:{config.port}/")
    for tenant_id in sorted(config.tenants):
        print(f"  tenant={tenant_id} webhook=/t/{tenant_id}/webhook console=/t/{tenant_id}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("shutting down")
        stop_event.set()
        server.shutdown()
    return 0


def _fleet_status(args: argparse.Namespace) -> int:
    from issue_fix_bot.cost import format_usd
    from issue_fix_bot.dispatch import collect_fleet_status

    report = collect_fleet_status(
        repo_root=Path(args.repo_root),
        fleet_path=Path(args.fleet) if args.fleet else None,
        include_costs=not args.skip_costs,
    )
    fleet_label = str(report.fleet_path) if report.fleet_path else "(none)"
    print(f"fleet: {fleet_label}")
    print(f"enabled: {report.enabled_count}  disabled: {report.disabled_count}")
    print(
        f"fleet_daily_cost: {format_usd(report.fleet_daily_cost_usd)}"
        + (
            f" / limit {format_usd(report.fleet_daily_cost_limit)}"
            if report.fleet_daily_cost_limit is not None
            else ""
        )
    )
    if (
        report.fleet_daily_cost_limit is not None
        and report.fleet_daily_cost_usd >= report.fleet_daily_cost_limit
    ):
        print("fleet_daily_cost: OVER LIMIT")
    for row in report.repositories:
        state = "enabled" if row.enabled else "disabled"
        visibility = "private" if row.private else "public"
        cost = (
            format_usd(row.daily_cost_usd)
            if row.daily_cost_usd is not None
            else ("error" if row.cost_error else "-")
        )
        limit = format_usd(row.daily_cost_limit) if row.daily_cost_limit is not None else "-"
        print(
            f"{row.repository}\tinstallation={row.installation_id}\t{visibility}\t"
            f"fleet={state}\tdaily={cost}\tlimit={limit}"
        )
        if row.disabled_reason:
            print(f"  reason: {row.disabled_reason}")
        if row.cost_error:
            print(f"  cost_error: {row.cost_error}")
    return 0


def _repos_list(args: argparse.Namespace) -> int:
    from issue_fix_bot.fleet import load_effective_bot_config
    from issue_fix_bot.github_app import list_installed_repositories, load_app_credentials_from_env

    credentials = load_app_credentials_from_env()
    if credentials is None:
        raise RuntimeError(
            "repos list requires ISSUE_FIX_BOT_APP_ID and ISSUE_FIX_BOT_APP_PRIVATE_KEY"
        )

    repos = list_installed_repositories(credentials)
    if not repos:
        print("no repositories found for this GitHub App")
        return 0

    fleet_path = Path(args.fleet) if args.fleet else None
    repo_root = Path(args.repo_root)
    for item in repos:
        effective = load_effective_bot_config(
            repo_root,
            repository=item.full_name,
            fleet_path=fleet_path,
        )
        visibility = "private" if item.private else "public"
        state = "enabled" if effective.enabled else "disabled"
        branch = item.default_branch or "-"
        print(
            f"{item.full_name}\tinstallation={item.installation_id}\t"
            f"{visibility}\tdefault_branch={branch}\tfleet={state}"
        )
    return 0


def _repos_show(args: argparse.Namespace) -> int:
    from issue_fix_bot.fleet import load_effective_bot_config

    repository = args.repository.strip()
    if "/" not in repository:
        raise RuntimeError("repository must be owner/name")
    fleet_path = Path(args.fleet) if args.fleet else None
    effective = load_effective_bot_config(
        Path(args.repo_root),
        repository=repository,
        fleet_path=fleet_path,
    )
    print(f"repository: {repository}")
    print(f"enabled: {effective.enabled}")
    if effective.disabled_reason:
        print(f"disabled_reason: {effective.disabled_reason}")
    if effective.fleet_path is not None:
        print(f"fleet: {effective.fleet_path}")
    else:
        print("fleet: (none)")
    print("config:")
    print(effective.config.model_dump_json(indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="issue-fix-bot")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    ping_parser = subparsers.add_parser("ping", help="check that the CLI is working")
    ping_parser.set_defaults(func=_ping)

    status_parser = subparsers.add_parser("status", help="print ok if the CLI is ready")
    status_parser.set_defaults(func=_status)

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="REL-021/022: check first-boot readiness and env configuration",
    )
    doctor_parser.add_argument("--repo-root", default=".")
    doctor_parser.add_argument(
        "--skip-redis",
        action="store_true",
        help="skip Redis ping even if ISSUE_FIX_BOT_REDIS_URL is set",
    )
    doctor_parser.set_defaults(func=_doctor)

    runtime_parser = subparsers.add_parser(
        "runtime",
        help="detect local coding-agent CLIs usable as execution backends",
    )
    runtime_sub = runtime_parser.add_subparsers(dest="runtime_command", required=True)
    runtime_list_parser = runtime_sub.add_parser(
        "list",
        aliases=["doctor"],
        help="list API and local CLI runtimes detected on this host",
    )
    runtime_list_parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="print machine-readable JSON",
    )
    runtime_list_parser.add_argument(
        "--no-cache",
        action="store_true",
        help="ignore the 60s detection cache",
    )
    runtime_list_parser.set_defaults(func=_runtime_list)

    db_parser = subparsers.add_parser(
        "db",
        help="REL-024: platform database migration status / upgrade",
    )
    db_sub = db_parser.add_subparsers(dest="db_command", required=True)
    db_status_parser = db_sub.add_parser("status", help="show schema migration ledger")
    db_status_parser.add_argument("--repo-root", default=".")
    db_status_parser.set_defaults(func=_db_status)
    db_migrate_parser = db_sub.add_parser(
        "migrate",
        help="apply pending platform schema migrations (idempotent)",
    )
    db_migrate_parser.add_argument("--repo-root", default=".")
    db_migrate_parser.add_argument(
        "--backup",
        action="store_true",
        help="copy SQLite DB before migrating",
    )
    db_migrate_parser.add_argument(
        "--backup-dir",
        default=None,
        help="optional backup directory (default: <db-dir>/backups)",
    )
    db_migrate_parser.set_defaults(func=_db_migrate)
    db_restore_parser = db_sub.add_parser(
        "restore",
        help="REL-044: restore platform SQLite from a .sqlite3 backup",
    )
    db_restore_parser.add_argument("--repo-root", default=".")
    db_restore_parser.add_argument(
        "--backup",
        required=True,
        help="path to platform-*.sqlite3 backup file",
    )
    db_restore_parser.add_argument(
        "--db-path",
        default=None,
        help="override target DB path (default: platform settings db)",
    )
    db_restore_parser.add_argument(
        "--safety-dir",
        default=None,
        help="directory for pre-restore safety copy of current DB",
    )
    db_restore_parser.set_defaults(func=_db_restore)

    prepare_parser = subparsers.add_parser("prepare", help="validate trigger and build run context")
    prepare_parser.add_argument("--event-path", default=os.getenv("GITHUB_EVENT_PATH"))
    prepare_parser.add_argument("--repo-root", default=".")
    prepare_parser.add_argument("--output", default=".issue-fix-bot/run-context.json")
    prepare_parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    prepare_parser.add_argument(
        "--trigger",
        default=None,
        help="optional single trigger override; default auto-detects fix/explain",
    )
    prepare_parser.add_argument("--model")
    prepare_parser.set_defaults(func=_prepare)

    prepare_ci_parser = subparsers.add_parser(
        "prepare-ci",
        help="validate a failed CI workflow_run and build run context",
    )
    prepare_ci_parser.add_argument("--event-path", default=os.getenv("GITHUB_EVENT_PATH"))
    prepare_ci_parser.add_argument("--repo-root", default=".")
    prepare_ci_parser.add_argument("--output", default=".issue-fix-bot/run-context.json")
    prepare_ci_parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    prepare_ci_parser.add_argument("--model")
    prepare_ci_parser.set_defaults(func=_prepare_ci)

    agent_parser = subparsers.add_parser("agent", help="run the coding or explain agent")
    agent_parser.add_argument("--context", required=True)
    agent_parser.add_argument("--repo-root", default=".")
    agent_parser.add_argument("--output-dir", required=True)
    agent_parser.set_defaults(func=_agent)

    publish_parser = subparsers.add_parser(
        "publish",
        help="publish a Draft PR for fix or ci_fix mode",
    )
    publish_parser.add_argument("--context", required=True)
    publish_parser.add_argument("--artifact-dir", required=True)
    publish_parser.add_argument("--repo-root", default=".")
    publish_parser.set_defaults(func=_publish)

    reply_parser = subparsers.add_parser("reply", help="post an explain-mode analysis comment")
    reply_parser.add_argument("--context", required=True)
    reply_parser.add_argument("--artifact-dir", required=True)
    reply_parser.add_argument("--repo-root", default=".")
    reply_parser.set_defaults(func=_reply)

    repos_parser = subparsers.add_parser(
        "repos",
        help="inspect GitHub App installations and effective fleet config",
    )
    repos_sub = repos_parser.add_subparsers(dest="repos_command", required=True)

    repos_list_parser = repos_sub.add_parser(
        "list",
        help="list repositories installed for the GitHub App",
    )
    repos_list_parser.add_argument("--repo-root", default=".")
    repos_list_parser.add_argument(
        "--fleet",
        default=None,
        help="optional path to issue-fix-bot.fleet.yml",
    )
    repos_list_parser.set_defaults(func=_repos_list)

    repos_show_parser = repos_sub.add_parser(
        "show",
        help="show merged effective bot config for one repository",
    )
    repos_show_parser.add_argument("repository", help="owner/name")
    repos_show_parser.add_argument("--repo-root", default=".")
    repos_show_parser.add_argument(
        "--fleet",
        default=None,
        help="optional path to issue-fix-bot.fleet.yml",
    )
    repos_show_parser.set_defaults(func=_repos_show)

    webhook_parser = subparsers.add_parser(
        "webhook",
        help="verify or relay GitHub App webhook deliveries",
    )
    webhook_sub = webhook_parser.add_subparsers(dest="webhook_command", required=True)

    webhook_verify_parser = webhook_sub.add_parser(
        "verify",
        help="verify an X-Hub-Signature-256 against a body",
    )
    webhook_verify_parser.add_argument("--body", help="path to raw request body")
    webhook_verify_parser.add_argument("--signature", required=True)
    webhook_verify_parser.add_argument("--signature-file")
    webhook_verify_parser.add_argument("--secret")
    webhook_verify_parser.set_defaults(func=_webhook_verify)

    webhook_handle_parser = webhook_sub.add_parser(
        "handle",
        help="verify a delivery and optionally repository_dispatch",
    )
    webhook_handle_parser.add_argument("--body", required=True)
    webhook_handle_parser.add_argument("--signature", required=True)
    webhook_handle_parser.add_argument("--event", default="issue_comment")
    webhook_handle_parser.add_argument("--delivery")
    webhook_handle_parser.add_argument("--secret")
    webhook_handle_parser.add_argument("--repo-root", default=".")
    webhook_handle_parser.add_argument("--fleet", default=None)
    webhook_handle_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="do not call repository_dispatch",
    )
    webhook_handle_parser.set_defaults(func=_webhook_handle)

    webhook_serve_parser = webhook_sub.add_parser(
        "serve",
        help="run a local webhook listener (use with ngrok / public URL)",
    )
    webhook_serve_parser.add_argument("--host", default="127.0.0.1")
    webhook_serve_parser.add_argument("--port", type=int, default=8787)
    webhook_serve_parser.add_argument("--secret")
    webhook_serve_parser.add_argument("--repo-root", default=".")
    webhook_serve_parser.add_argument("--fleet", default=None)
    webhook_serve_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="accept deliveries without repository_dispatch",
    )
    webhook_serve_parser.set_defaults(func=_webhook_serve)

    fleet_parser = subparsers.add_parser(
        "fleet",
        help="multi-repo control-plane commands",
    )
    fleet_sub = fleet_parser.add_subparsers(dest="fleet_command", required=True)
    fleet_status_parser = fleet_sub.add_parser(
        "status",
        help="show App installations with fleet enablement and daily cost",
    )
    fleet_status_parser.add_argument("--repo-root", default=".")
    fleet_status_parser.add_argument("--fleet", default=None)
    fleet_status_parser.add_argument(
        "--skip-costs",
        action="store_true",
        help="skip per-repo cost ledger lookups",
    )
    fleet_status_parser.set_defaults(func=_fleet_status)

    queue_parser = subparsers.add_parser(
        "queue",
        help="local dispatch queue for concurrency limits and retries",
    )
    queue_sub = queue_parser.add_subparsers(dest="queue_command", required=True)

    queue_status_parser = queue_sub.add_parser("status", help="show queue counters")
    queue_status_parser.add_argument("--repo-root", default=".")
    queue_status_parser.add_argument("--fleet", default=None)
    queue_status_parser.set_defaults(func=_queue_status)

    queue_worker_parser = queue_sub.add_parser(
        "worker",
        help="drain queued repository_dispatch jobs",
    )
    queue_worker_parser.add_argument("--repo-root", default=".")
    queue_worker_parser.add_argument("--fleet", default=None)
    queue_worker_parser.add_argument(
        "--once",
        action="store_true",
        help="process at most one ready job then exit",
    )
    queue_worker_parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="seconds to sleep when idle (ignored with --once)",
    )
    queue_worker_parser.set_defaults(func=_queue_worker)

    console_parser = subparsers.add_parser(
        "console",
        help="local operator web console for fleet and queue",
    )
    console_sub = console_parser.add_subparsers(dest="console_command", required=True)
    console_serve_parser = console_sub.add_parser(
        "serve",
        help="serve a local read-mostly status UI (default 127.0.0.1)",
    )
    console_serve_parser.add_argument("--host", default="127.0.0.1")
    console_serve_parser.add_argument("--port", type=int, default=8788)
    console_serve_parser.add_argument("--repo-root", default=".")
    console_serve_parser.add_argument("--fleet", default=None)
    console_serve_parser.add_argument(
        "--skip-costs",
        action="store_true",
        help="skip per-repo cost ledger lookups",
    )
    console_serve_parser.add_argument(
        "--token-env",
        default=None,
        help="env var name holding the console bearer/basic token",
    )
    console_serve_parser.add_argument(
        "--operator",
        default="operator",
        help="operator id used with --token-env (default: operator)",
    )
    console_serve_parser.set_defaults(func=_console_serve)

    controlplane_parser = subparsers.add_parser(
        "controlplane",
        help="multi-tenant hosted webhook + console control plane",
    )
    controlplane_sub = controlplane_parser.add_subparsers(
        dest="controlplane_command", required=True
    )
    controlplane_serve_parser = controlplane_sub.add_parser(
        "serve",
        help="serve /t/<tenant>/webhook and /t/<tenant>/ console with queue workers",
    )
    controlplane_serve_parser.add_argument(
        "--config",
        default=".github/issue-fix-bot.controlplane.yml",
        help="path to control plane YAML",
    )
    controlplane_serve_parser.add_argument("--host", default=None)
    controlplane_serve_parser.add_argument("--port", type=int, default=None)
    controlplane_serve_parser.set_defaults(func=_controlplane_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv(override=True)
    normalize_no_proxy_env()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
