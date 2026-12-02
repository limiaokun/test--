import json
from pathlib import Path
from types import SimpleNamespace

from issue_fix_bot import prepare_ci
from issue_fix_bot.config import BotConfig


class FakeIssue:
    def __init__(self, number: int, title: str, body: str) -> None:
        self.number = number
        self.title = title
        self.body = body


class FakeClient:
    def __init__(self, existing_pr: object | None = None) -> None:
        self.existing_pr = existing_pr
        self.created: list[dict] = []
        self.statuses: list[str] = []
        self.issue = FakeIssue(8, "title", "body")

    def get_repo(self, full_name: str) -> object:
        return object()

    def get_open_pr_for_branch(self, repo: object, branch: str, base_branch: str) -> object | None:
        return self.existing_pr

    def get_failed_job_logs(self, repo: object, run_id: int, *, limit: int = 30_000) -> str:
        return "FAILED test_example"

    def create_issue(
        self,
        repo: object,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> FakeIssue:
        self.created.append({"title": title, "body": body, "labels": labels})
        self.issue = FakeIssue(8, title, body)
        return self.issue

    def post_status(self, issue: FakeIssue, message: str) -> None:
        self.statuses.append(message)

    def list_cost_ledger_comments(self, repo: object, *, limit: int = 200) -> list[str]:
        return []


def write_event(tmp_path: Path, *, branch: str = "main", conclusion: str = "failure") -> Path:
    path = tmp_path / "event.json"
    path.write_text(
        json.dumps(
            {
                "action": "completed",
                "workflow_run": {
                    "id": 123,
                    "name": "CI",
                    "conclusion": conclusion,
                    "event": "push",
                    "head_branch": branch,
                    "head_sha": "abcdef1234567890",
                    "html_url": "https://example.invalid/actions/runs/123",
                    "actor": {"login": "maintainer"},
                },
                "repository": {"full_name": "owner/repo", "default_branch": "main"},
            }
        ),
        encoding="utf-8",
    )
    return path


def _effective(config: BotConfig | None = None):
    from issue_fix_bot.fleet import EffectiveBotConfig

    return lambda repo_root, repository=None, fleet_path=None: EffectiveBotConfig(
        config=config or BotConfig(),
        enabled=True,
        fleet_path=None,
        repository=repository,
    )


def test_prepare_ci_writes_context(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient()
    monkeypatch.setattr(prepare_ci, "GitHubClient", lambda token: client)
    monkeypatch.setattr(prepare_ci, "load_effective_bot_config", _effective())
    event_path = write_event(tmp_path)
    output_path = tmp_path / "context.json"
    github_output = tmp_path / "out.txt"

    result = prepare_ci.prepare_ci_run(
        event_path=event_path,
        repo_root=tmp_path,
        output_path=output_path,
        github_output=github_output,
        token="token",
        model_override="test/model",
    )

    assert result == 0
    assert output_path.exists()
    context = json.loads(output_path.read_text(encoding="utf-8"))
    assert context["mode"] == "ci_fix"
    assert context["branch_name"] == "bot/ci-abcdef1"
    assert context["issue_number"] == 8
    assert "should_run=true" in github_output.read_text(encoding="utf-8")
    assert "CI 失败自动修复" in client.statuses[0]


def test_prepare_ci_skips_bot_branch(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient()
    monkeypatch.setattr(prepare_ci, "GitHubClient", lambda token: client)
    monkeypatch.setattr(prepare_ci, "load_effective_bot_config", _effective())
    event_path = write_event(tmp_path, branch="bot/ci-abcdef1")
    output_path = tmp_path / "context.json"
    github_output = tmp_path / "out.txt"

    result = prepare_ci.prepare_ci_run(
        event_path=event_path,
        repo_root=tmp_path,
        output_path=output_path,
        github_output=github_output,
        token="token",
    )

    assert result == 0
    assert not output_path.exists()
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
    assert client.created == []


def test_prepare_ci_skips_when_open_pr_exists(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient(existing_pr=SimpleNamespace(html_url="https://example.invalid/pull/9"))
    monkeypatch.setattr(prepare_ci, "GitHubClient", lambda token: client)
    monkeypatch.setattr(prepare_ci, "load_effective_bot_config", _effective())
    event_path = write_event(tmp_path)
    output_path = tmp_path / "context.json"
    github_output = tmp_path / "out.txt"

    result = prepare_ci.prepare_ci_run(
        event_path=event_path,
        repo_root=tmp_path,
        output_path=output_path,
        github_output=github_output,
        token="token",
    )

    assert result == 0
    assert not output_path.exists()
    assert client.created == []
    assert "should_run=false" in github_output.read_text(encoding="utf-8")
