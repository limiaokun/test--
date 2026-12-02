import json
from pathlib import Path
from types import SimpleNamespace

from issue_fix_bot import prepare
from issue_fix_bot.config import BotConfig
from issue_fix_bot.cost import CostEntry, serialize_cost_entry


class FakeIssue:
    pass


class FakeClient:
    def __init__(
        self,
        permission: str,
        existing_pr: object | None = None,
        *,
        ledger_comments: list[str] | None = None,
    ) -> None:
        self.permission = permission
        self.existing_pr = existing_pr
        self.issue = FakeIssue()
        self.statuses: list[str] = []
        self.base_sha_calls = 0
        self.ledger_comments = list(ledger_comments or [])

    def get_repo(self, full_name: str) -> object:
        return object()

    def get_issue(self, repo: object, issue_number: int) -> FakeIssue:
        return self.issue

    def get_permission(self, repo: object, username: str) -> str:
        return self.permission

    def post_status(self, issue: FakeIssue, message: str) -> None:
        self.statuses.append(message)

    def get_open_pr_for_branch(self, repo: object, branch: str, base_branch: str) -> object | None:
        return self.existing_pr

    def get_base_sha(self, repo: object, branch: str) -> str:
        self.base_sha_calls += 1
        return "abc123"

    def get_issue_comments(self, issue: FakeIssue) -> list[str]:
        return []

    def has_trigger_marker(self, issue: FakeIssue, comment_id: int) -> bool:
        return False

    def list_cost_ledger_comments(self, repo: object, *, limit: int = 200) -> list[str]:
        return list(self.ledger_comments[:limit])

    def get_pull(self, repo: object, number: int) -> object:
        return SimpleNamespace(number=number)

    def get_pull_review_bundle(self, pull: object, *, max_chars: int) -> tuple[str, list[str], str]:
        return ("### src/app.py (modified)\n+VALUE = 2\n", ["src/app.py"], "def456")


def write_event(tmp_path: Path, comment_body: str = "@bot fix this") -> Path:
    event_path = tmp_path / "event.json"
    event_path.write_text(
        json.dumps(
            {
                "action": "created",
                "issue": {"number": 42, "title": "Example bug", "body": "Broken"},
                "comment": {
                    "id": 100,
                    "body": comment_body,
                    "user": {"login": "maintainer", "type": "User"},
                },
                "repository": {"full_name": "owner/repo", "default_branch": "main"},
            }
        ),
        encoding="utf-8",
    )
    return event_path


def run_prepare(
    tmp_path: Path,
    monkeypatch,
    client: FakeClient,
    *,
    comment_body: str = "@bot fix this",
) -> tuple[int, Path, Path]:
    event_path = write_event(tmp_path, comment_body=comment_body)
    output_path = tmp_path / "context.json"
    github_output = tmp_path / "github-output"
    monkeypatch.setattr(prepare, "GitHubClient", lambda token: client)
    result = prepare.prepare_run(
        event_path=event_path,
        repo_root=tmp_path,
        output_path=output_path,
        github_output=github_output,
        token="token",
        model_override="test/model",
    )
    return result, output_path, github_output


def test_prepare_rejects_non_maintainer(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient("read")

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.base_sha_calls == 0
    assert len(client.statuses) == 1
    assert "写权限" in client.statuses[0]


def test_prepare_skips_when_open_pr_exists(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient(
        "write",
        existing_pr=SimpleNamespace(html_url="https://example.invalid/pull/1"),
    )

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.base_sha_calls == 0
    assert "已有进行中的修复 PR" in client.statuses[0]
    assert "https://example.invalid/pull/1" in client.statuses[0]


def test_prepare_writes_context_for_maintainer(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient("write")

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert output_path.exists()
    output_text = github_output.read_text(encoding="utf-8")
    assert "should_run=true" in output_text
    assert "base_sha=abc123" in output_text
    assert "mode=fix" in output_text
    assert client.base_sha_calls == 1
    context = json.loads(output_path.read_text(encoding="utf-8"))
    assert context["issue_number"] == 42
    assert context["model_name"] == "test/model"
    assert context["mode"] == "fix"
    assert "实施修改并运行测试" in client.statuses[0]


def test_prepare_explain_skips_existing_pr_guard(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient(
        "write",
        existing_pr=SimpleNamespace(html_url="https://example.invalid/pull/1"),
    )

    result, output_path, github_output = run_prepare(
        tmp_path,
        monkeypatch,
        client,
        comment_body="@bot explain",
    )

    assert result == 0
    assert output_path.exists()
    output_text = github_output.read_text(encoding="utf-8")
    assert "should_run=true" in output_text
    assert "mode=explain" in output_text
    context = json.loads(output_path.read_text(encoding="utf-8"))
    assert context["mode"] == "explain"
    assert "只读分析" in client.statuses[0]


def test_prepare_review_writes_context(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient("write")
    event_path = write_event(tmp_path, comment_body="@bot review")
    payload = json.loads(event_path.read_text(encoding="utf-8"))
    payload["issue"]["pull_request"] = {"url": "https://example.invalid/pr/42"}
    event_path.write_text(json.dumps(payload), encoding="utf-8")
    output_path = tmp_path / "context.json"
    github_output = tmp_path / "github-output"
    monkeypatch.setattr(prepare, "GitHubClient", lambda token: client)

    result = prepare.prepare_run(
        event_path=event_path,
        repo_root=tmp_path,
        output_path=output_path,
        github_output=github_output,
        token="token",
        model_override="test/model",
    )

    assert result == 0
    assert output_path.exists()
    output_text = github_output.read_text(encoding="utf-8")
    assert "should_run=true" in output_text
    assert "mode=review" in output_text
    assert "base_sha=def456" in output_text
    context = json.loads(output_path.read_text(encoding="utf-8"))
    assert context["mode"] == "review"
    assert context["review_files"] == ["src/app.py"]
    assert "VALUE = 2" in context["review_diff"]
    assert "只读审查" in client.statuses[0]


def test_prepare_skips_duplicate_trigger_comment(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient("write")
    client.has_trigger_marker = lambda issue, comment_id: True  # type: ignore[method-assign]

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.statuses == []


def test_prepare_stops_when_fleet_disables_repository(tmp_path: Path, monkeypatch) -> None:
    from issue_fix_bot.fleet import EffectiveBotConfig

    client = FakeClient("write")
    monkeypatch.setattr(
        prepare,
        "load_effective_bot_config",
        lambda repo_root, repository=None, fleet_path=None: EffectiveBotConfig(
            config=BotConfig(),
            enabled=False,
            fleet_path=tmp_path / ".github" / "issue-fix-bot.fleet.yml",
            repository=repository,
            disabled_reason=f"{repository} is disabled in fleet config",
        ),
    )

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.base_sha_calls == 0
    assert "fleet" in client.statuses[0]


def test_prepare_stops_when_daily_cost_quota_exceeded(tmp_path: Path, monkeypatch) -> None:
    from datetime import UTC, datetime

    entry = serialize_cost_entry(
        CostEntry(
            ts=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            cost_usd=12.0,
            mode="fix",
            issue_number=1,
        )
    )
    client = FakeClient("write", ledger_comments=[entry])
    from issue_fix_bot.fleet import EffectiveBotConfig

    monkeypatch.setattr(
        prepare,
        "load_effective_bot_config",
        lambda repo_root, repository=None, fleet_path=None: EffectiveBotConfig(
            config=BotConfig(daily_cost_limit=10.0),
            enabled=True,
            fleet_path=None,
            repository=repository,
        ),
    )

    result, output_path, github_output = run_prepare(tmp_path, monkeypatch, client)

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.base_sha_calls == 0
    assert "每日成本配额" in client.statuses[0]
