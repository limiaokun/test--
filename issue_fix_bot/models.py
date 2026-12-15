from typing import Literal

from pydantic import BaseModel

from issue_fix_bot.config import BotConfig
from issue_fix_bot.cost import CostInfo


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
    mode: Literal["fix", "explain", "review"] = "fix"


class WorkflowRunEvent(BaseModel):
    repository: str
    workflow_name: str
    workflow_run_id: int
    workflow_run_url: str
    conclusion: str
    event_name: str
    head_branch: str
    head_sha: str
    default_branch: str
    actor: str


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
    model_candidates: list[str] = []
    mode: Literal["fix", "explain", "ci_fix", "review"] = "fix"
    branch_name: str | None = None
    run_url: str | None = None
    ci_run_id: int | None = None
    ci_run_url: str | None = None
    review_diff: str | None = None
    review_files: list[str] = []
    config: BotConfig
    # Optional Platform Policy binding (B1). Absent ⇒ independent CLI mode.
    platform_plan_id: str | None = None
    platform_tenant_id: int | None = None
    platform_agent_instance_id: str | None = None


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
    cost: CostInfo | None = None
    sandbox: Literal["local", "docker"] = "local"
    backend: str = "api"
    model_name: str = ""
    attempted_models: list[str] = []
    error: str | None = None


class PublishResult(BaseModel):
    status: Literal["published", "skipped"]
    branch: str
    pull_request_url: str | None = None
    message: str = ""
