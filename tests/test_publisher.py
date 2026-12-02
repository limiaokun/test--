import subprocess
from pathlib import Path

import pytest

from issue_fix_bot.config import BotConfig
from issue_fix_bot.cost import CostInfo
from issue_fix_bot.models import AgentResult, RunContext
from issue_fix_bot.models import TestResult as AgentTestResult
from issue_fix_bot.patch import PathPolicyError, generate_patch
from issue_fix_bot.publisher import PublishError, _pull_request_body, publish_changes


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class FakePull:
    html_url = "https://example.invalid/pull/1"


class FakeRepo:
    def __init__(self) -> None:
        self.pull_args: dict = {}

    def get_pulls(self, **kwargs):
        return []

    def create_pull(self, **kwargs) -> FakePull:
        self.pull_args = kwargs
        return FakePull()


class FakeClient:
    def __init__(self, repo: FakeRepo, existing_pr: object | None = None) -> None:
        self.repo = repo
        self.existing_pr = existing_pr

    def get_repo(self, full_name: str) -> FakeRepo:
        return self.repo

    def get_open_pr_for_branch(self, repo, branch, base_branch):
        return self.existing_pr


def make_context(repo: Path, config: BotConfig) -> RunContext:
    return RunContext(
        repository="local/repo",
        issue_number=1,
        issue_title="Update VALUE",
        issue_body="Set VALUE to 2",
        issue_comments=[],
        base_branch="master",
        base_sha=git(repo, "rev-parse", "HEAD").strip(),
        triggered_by="tester",
        trigger_comment_id=1,
        model_name="deterministic",
        config=config,
    )


def test_publish_changes_pushes_branch_and_creates_draft_pr(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(remote), str(repo)], check=True, capture_output=True)
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    git(repo, "push", "-u", "origin", "HEAD")

    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    artifact_dir = tmp_path / "artifacts"
    config = BotConfig(allowed_paths=["src/**"])
    changed_files = generate_patch(repo, artifact_dir / "changes.patch", config)
    git(repo, "reset", "--hard", "HEAD")

    context = make_context(repo, config)
    result = AgentResult(
        status="success",
        exit_status="Submitted",
        submission="Updated VALUE to 2",
        changed_files=changed_files,
        patch_file="changes.patch",
        test=AgentTestResult(status="not_run"),
    )
    fake_repo = FakeRepo()

    published = publish_changes(
        context,
        result,
        repo_dir=repo,
        artifact_dir=artifact_dir,
        client=FakeClient(fake_repo),
    )

    assert published.status == "published"
    assert published.branch == "bot/issue-1"
    assert fake_repo.pull_args["draft"] is True
    assert fake_repo.pull_args["base"] == "master"
    remote_content = subprocess.run(
        ["git", "--git-dir", str(remote), "show", "bot/issue-1:src/app.py"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert remote_content.strip() == "VALUE = 2"


def test_publish_changes_skips_when_open_pr_exists(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    config = BotConfig()
    context = make_context(repo, config)
    result = AgentResult(
        status="success",
        changed_files=["src/app.py"],
        patch_file="changes.patch",
        test=AgentTestResult(status="not_run"),
    )
    existing_pr = FakePull()
    fake_repo = FakeRepo()

    published = publish_changes(
        context,
        result,
        repo_dir=repo,
        artifact_dir=tmp_path / "artifacts",
        client=FakeClient(fake_repo, existing_pr=existing_pr),
    )

    assert published.status == "skipped"
    assert published.pull_request_url == existing_pr.html_url
    assert fake_repo.pull_args == {}


@pytest.mark.parametrize(
    ("status", "test_status", "error"),
    [
        ("failed", "not_run", "agent failed"),
        ("success", "failed", None),
    ],
)
def test_publish_changes_rejects_failed_agent_result(
    tmp_path: Path, status: str, test_status: str, error: str | None
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    context = make_context(repo, BotConfig())
    result = AgentResult(
        status=status,
        changed_files=["src/app.py"],
        patch_file="changes.patch",
        test=AgentTestResult(status=test_status),
        error=error,
    )

    with pytest.raises(PublishError):
        publish_changes(
            context,
            result,
            repo_dir=repo,
            artifact_dir=tmp_path / "artifacts",
            client=FakeClient(FakeRepo()),
        )


def test_pull_request_body_includes_cost_section(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    context = make_context(repo, BotConfig())
    result = AgentResult(
        status="success",
        submission="Fixed the bug",
        changed_files=["src/app.py"],
        test=AgentTestResult(status="passed", command="pytest"),
        cost=CostInfo(cost_usd=0.55, cost_limit=3.0, api_calls=5, mode="fix"),
    )

    body = _pull_request_body(context, result)

    assert "## Cost" in body
    assert "$0.5500" in body
    assert "API 调用：`5`" in body


def test_publish_changes_revalidates_forbidden_patch_paths(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    workflow = repo / ".github" / "workflows" / "ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: CI\n", encoding="utf-8")
    git(repo, "add", ".github/workflows/ci.yml")
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    patch_path = artifact_dir / "changes.patch"
    patch_path.write_text(
        git(repo, "diff", "--cached", "--binary", "--full-index", "--no-color", "HEAD"),
        encoding="utf-8",
    )
    context = make_context(repo, BotConfig())
    result = AgentResult(
        status="success",
        changed_files=[".github/workflows/ci.yml"],
        patch_file="changes.patch",
        test=AgentTestResult(status="not_run"),
    )

    with pytest.raises(PathPolicyError, match="forbidden path"):
        publish_changes(
            context,
            result,
            repo_dir=repo,
            artifact_dir=artifact_dir,
            client=FakeClient(FakeRepo()),
        )
