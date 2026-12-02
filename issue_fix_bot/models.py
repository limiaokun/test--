from typing import Literal

from pydantic import BaseModel

from issue_fix_bot.config import BotConfig


class IssueCommentEvent(BaseModel):
    repository: str
    issue_number: int
    issue_title: str
    issue_body: str
    comment_body: str
    comment_id: int
    commenter: str
    commenter_type: str
    base_branch: str
    mode: Literal["fix", "explain"] = "fix"


class RunContext(BaseModel):
    repository: str
    issue_number: int
    issue_title: str
    issue_body: str
    issue_comments: list[str]
    base_branch: str
    base_sha: str
    triggered_by: str
    trigger_comment_id: int
    model_name: str
    mode: Literal["fix", "explain"] = "fix"
    run_url: str | None = None
    config: BotConfig


class TestResult(BaseModel):
    status: Literal["passed", "failed", "not_run"]
    command: str | None = None
    returncode: int | None = None
    output: str = ""


class AgentResult(BaseModel):
    status: Literal["success", "failed"]
    exit_status: str = ""
    submission: str = ""
    changed_files: list[str] = []
    patch_file: str | None = None
    test: TestResult
    error: str | None = None


class PublishResult(BaseModel):
    status: Literal["published", "skipped"]
    branch: str
    pull_request_url: str | None = None
    message: str = ""
