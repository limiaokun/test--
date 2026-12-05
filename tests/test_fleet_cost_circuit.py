"""Fleet cost lookups must fail fast and not stall console status."""

from __future__ import annotations

from pathlib import Path

from issue_fix_bot.dispatch import collect_fleet_status
from issue_fix_bot.github_app import GitHubAppCredentials, InstalledRepository


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "fleet_daily_cost_limit: 20.0\n"
        "repositories:\n"
        "  owner/a:\n    enabled: true\n"
        "  owner/b:\n    enabled: true\n"
        "  owner/c:\n    enabled: true\n",
        encoding="utf-8",
    )


def test_collect_fleet_opens_cost_circuit_after_failures(
    tmp_path: Path, monkeypatch
) -> None:
    _write_fleet(tmp_path)
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.load_app_credentials_from_env",
        lambda env=None: GitHubAppCredentials(app_id=1, private_key="pem"),
    )
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        lambda repository, env=None, **kwargs: "token",
    )

    def fake_list(_creds):
        return [
            InstalledRepository("owner/a", 1, False, "main"),
            InstalledRepository("owner/b", 1, False, "main"),
            InstalledRepository("owner/c", 1, False, "main"),
        ]

    calls = {"n": 0}

    class BoomClient:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, full_name: str) -> object:
            return object()

        def list_cost_ledger_comments(
            self, repo: object, *, limit: int = 200, create_if_missing: bool = True
        ) -> list[str]:
            calls["n"] += 1
            raise RuntimeError("simulated github 403")

    report = collect_fleet_status(
        repo_root=tmp_path,
        include_costs=True,
        client_factory=BoomClient,
        list_repos=fake_list,
    )
    # Circuit opens after 2 failures → third repo skipped without another remote call.
    assert calls["n"] == 2
    assert report.enabled_count == 3
    errors = [row.cost_error for row in report.repositories]
    assert sum(1 for err in errors if err and "RuntimeError" in err) == 2
    assert sum(1 for err in errors if err and "circuit open" in err) == 1


def test_list_cost_ledger_comments_skips_create(monkeypatch) -> None:
    from issue_fix_bot.github_client import GitHubClient

    client = GitHubClient.__new__(GitHubClient)
    client.token = "x"
    client.github = None  # type: ignore[assignment]

    class Repo:
        full_name = "owner/a"

    monkeypatch.setattr(
        client,
        "find_cost_ledger_issue",
        lambda repo: None,
    )
    created = {"n": 0}

    def boom_ensure(repo):
        created["n"] += 1
        raise AssertionError("should not create")

    monkeypatch.setattr(client, "ensure_cost_ledger_issue", boom_ensure)
    assert client.list_cost_ledger_comments(Repo(), create_if_missing=False) == []
    assert created["n"] == 0
