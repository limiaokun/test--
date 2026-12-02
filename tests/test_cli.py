import json
from pathlib import Path

from issue_fix_bot import cli
from issue_fix_bot.config import BotConfig
from issue_fix_bot.models import AgentResult, RunContext
from issue_fix_bot.models import TestResult as AgentTestResult


class FakeIssue:
    pass


class FakeClient:
    def __init__(self) -> None:
        self.issue = FakeIssue()
        self.statuses: list[str] = []

    def get_repo(self, full_name: str) -> object:
        return object()

    def get_issue(self, repo: object, issue_number: int) -> FakeIssue:
        return self.issue

    def post_status(self, issue: FakeIssue, message: str) -> None:
        self.statuses.append(message)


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
