import json
from pathlib import Path

from issue_fix_bot import cli
from issue_fix_bot.config import BotConfig
from issue_fix_bot.cost import CostInfo
from issue_fix_bot.models import AgentResult, RunContext
from issue_fix_bot.models import TestResult as AgentTestResult


class FakeIssue:
    pass


class FakeClient:
    def __init__(self) -> None:
        self.issue = FakeIssue()
        self.statuses: list[str] = []
        self.cost_entries: list[object] = []
        self.ledger_comments: list[str] = []

    def get_repo(self, full_name: str) -> object:
        return object()

    def get_issue(self, repo: object, issue_number: int) -> FakeIssue:
        return self.issue

    def post_status(self, issue: FakeIssue, message: str) -> None:
        self.statuses.append(message)

    def list_cost_ledger_comments(self, repo: object, *, limit: int = 200) -> list[str]:
        return list(self.ledger_comments[:limit])

    def record_cost_entry(self, repo: object, entry: object) -> None:
        self.cost_entries.append(entry)


def write_context(tmp_path: Path, *, mode: str = "fix") -> Path:
    context = RunContext(
        repository="owner/repo",
        issue_number=42,
        issue_title="Example bug",
        issue_body="Broken",
        issue_comments=[],
        base_branch="main",
        base_sha="abc123",
        triggered_by="maintainer",
        trigger_comment_id=100,
        model_name="test/model",
        mode=mode,  # type: ignore[arg-type]
        config=BotConfig(),
    )
    path = tmp_path / "context.json"
    path.write_text(context.model_dump_json(), encoding="utf-8")
    return path


def run_publish(tmp_path: Path, monkeypatch, client: FakeClient) -> int:
    context_path = write_context(tmp_path)
    monkeypatch.setattr(cli, "GitHubClient", lambda token: client)
    monkeypatch.setattr(cli, "_token", lambda: "token")
    return cli.main(
        [
            "publish",
            "--context",
            str(context_path),
            "--artifact-dir",
            str(tmp_path / "artifacts"),
            "--repo-root",
            str(tmp_path),
        ]
    )


def run_reply(tmp_path: Path, monkeypatch, client: FakeClient) -> int:
    context_path = write_context(tmp_path, mode="explain")
    monkeypatch.setattr(cli, "GitHubClient", lambda token: client)
    monkeypatch.setattr(cli, "_token", lambda: "token")
    return cli.main(
        [
            "reply",
            "--context",
            str(context_path),
            "--artifact-dir",
            str(tmp_path / "artifacts"),
        ]
    )


def test_ping_prints_pong(capsys) -> None:
    assert cli.main(["ping"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "pong\n"
    assert captured.err == ""


def test_status_prints_ok(capsys) -> None:
    assert cli.main(["status"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "ok\n"
    assert captured.err == ""


def test_publish_reports_missing_agent_artifact(tmp_path: Path, monkeypatch) -> None:
    client = FakeClient()

    result = run_publish(tmp_path, monkeypatch, client)

    assert result == 0
    assert len(client.statuses) == 1
    assert "自动修复失败" in client.statuses[0]
    assert "agent job did not produce a result artifact" in client.statuses[0]


def test_publish_reports_failed_tests_with_escaped_output(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="failed",
        exit_status="Submitted",
        changed_files=["src/app.py"],
        patch_file="changes.patch",
        test=AgentTestResult(
            status="failed",
            command="pytest",
            returncode=1,
            output='<script>alert("x")</script>',
        ),
        error="configured test command failed",
    )
    (artifact_dir / "agent-result.json").write_text(
        agent_result.model_dump_json(), encoding="utf-8"
    )
    client = FakeClient()

    result = run_publish(tmp_path, monkeypatch, client)

    assert result == 0
    assert len(client.statuses) == 1
    message = client.statuses[0]
    assert "自动修复失败" in message
    assert "configured test command failed" in message
    assert "&lt;script&gt;" in message
    assert '<script>alert("x")</script>' not in message


def test_publish_reports_publication_error(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="success",
        exit_status="Submitted",
        changed_files=["src/app.py"],
        patch_file="changes.patch",
        test=AgentTestResult(status="not_run"),
    )
    (artifact_dir / "agent-result.json").write_text(
        json.dumps(agent_result.model_dump()), encoding="utf-8"
    )

    def fail_publish(*args, **kwargs):
        raise RuntimeError("push failed")

    monkeypatch.setattr(cli, "publish_changes", fail_publish)
    client = FakeClient()

    result = run_publish(tmp_path, monkeypatch, client)

    assert result == 1
    assert len(client.statuses) == 1
    assert "发布 PR 失败" in client.statuses[0]
    assert "push failed" in client.statuses[0]


def test_reply_posts_analysis(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="success",
        exit_status="Submitted",
        submission="Root cause looks like a missing null check in `parser.py`.",
        test=AgentTestResult(status="not_run"),
    )
    (artifact_dir / "agent-result.json").write_text(
        agent_result.model_dump_json(), encoding="utf-8"
    )
    client = FakeClient()

    result = run_reply(tmp_path, monkeypatch, client)

    assert result == 0
    assert len(client.statuses) == 1
    assert "只读分析完成" in client.statuses[0]
    assert "missing null check" in client.statuses[0]
    assert "未修改仓库代码" in client.statuses[0]


def test_reply_reports_failure(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="failed",
        exit_status="LimitsExceeded",
        test=AgentTestResult(status="not_run"),
        error="explain mode modified the working tree",
    )
    (artifact_dir / "agent-result.json").write_text(
        agent_result.model_dump_json(), encoding="utf-8"
    )
    client = FakeClient()

    result = run_reply(tmp_path, monkeypatch, client)

    assert result == 0
    assert "只读分析失败" in client.statuses[0]
    assert "explain mode modified the working tree" in client.statuses[0]


def test_reply_posts_review(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="success",
        exit_status="Submitted",
        submission="Looks good overall, but watch the null check.",
        test=AgentTestResult(status="not_run"),
        cost=CostInfo(cost_usd=0.11, cost_limit=3.0, api_calls=2, mode="review"),
    )
    (artifact_dir / "agent-result.json").write_text(
        agent_result.model_dump_json(), encoding="utf-8"
    )
    context_path = write_context(tmp_path, mode="review")
    client = FakeClient()
    monkeypatch.setattr(cli, "GitHubClient", lambda token: client)
    monkeypatch.setattr(cli, "_token", lambda: "token")

    result = cli.main(
        [
            "reply",
            "--context",
            str(context_path),
            "--artifact-dir",
            str(artifact_dir),
        ]
    )

    assert result == 0
    assert "只读审查完成" in client.statuses[0]
    assert "null check" in client.statuses[0]
    assert "@bot review" in client.statuses[0]
    assert len(client.cost_entries) == 1


def test_repos_show_prints_effective_config(tmp_path: Path, capsys) -> None:
    github = tmp_path / ".github"
    github.mkdir()
    (github / "issue-fix-bot.yml").write_text("cost_limit: 1.25\n", encoding="utf-8")
    (github / "issue-fix-bot.fleet.yml").write_text(
        "defaults:\n  daily_cost_limit: 6.0\n"
        "repositories:\n  owner/repo:\n    settings:\n      model: fleet/model\n",
        encoding="utf-8",
    )

    result = cli.main(
        [
            "repos",
            "show",
            "owner/repo",
            "--repo-root",
            str(tmp_path),
        ]
    )

    captured = capsys.readouterr()
    assert result == 0
    assert "enabled: True" in captured.out
    assert "1.25" in captured.out
    assert "fleet/model" in captured.out


def test_repos_list_requires_app_credentials(monkeypatch, capsys) -> None:
    # main() calls load_dotenv(override=True), so clearing env alone is not enough
    # when a local .env contains App credentials.
    monkeypatch.setattr(cli, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.delenv("ISSUE_FIX_BOT_APP_ID", raising=False)
    monkeypatch.delenv("ISSUE_FIX_BOT_APP_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("GITHUB_APP_ID", raising=False)
    monkeypatch.delenv("GITHUB_APP_PRIVATE_KEY", raising=False)

    result = cli.main(["repos", "list"])

    captured = capsys.readouterr()
    assert result == 1
    assert "ISSUE_FIX_BOT_APP_ID" in captured.err


def test_reply_records_cost_and_appends_footer(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    agent_result = AgentResult(
        status="success",
        exit_status="Submitted",
        submission="Looks like a race in the cache layer.",
        test=AgentTestResult(status="not_run"),
        cost=CostInfo(cost_usd=0.42, cost_limit=3.0, api_calls=3, mode="explain"),
    )
    (artifact_dir / "agent-result.json").write_text(
        agent_result.model_dump_json(), encoding="utf-8"
    )
    client = FakeClient()

    result = run_reply(tmp_path, monkeypatch, client)

    assert result == 0
    assert len(client.cost_entries) == 1
    assert client.cost_entries[0].cost_usd == 0.42
    assert client.cost_entries[0].mode == "explain"
    assert "## Cost" in client.statuses[0]
    assert "$0.4200" in client.statuses[0]
    assert "今日累计" in client.statuses[0]
