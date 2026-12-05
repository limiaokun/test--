from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from github import Auth, Github
from github.GithubException import GithubException
from github.Issue import Issue
from github.Repository import Repository

from issue_fix_bot.cost import (
    COST_LEDGER_MARKER,
    COST_LEDGER_TITLE,
    CostEntry,
    serialize_cost_entry,
)

BOT_COMMENT_MARKER = "<!-- issue-fix-bot -->"


@dataclass(frozen=True)
class WorkflowRunInfo:
    id: int
    name: str
    status: str
    conclusion: str | None
    html_url: str
    created_at: str
    event: str


@dataclass(frozen=True)
class ArtifactInfo:
    id: int
    name: str
    size_in_bytes: int
    expired: bool
    archive_download_url: str


class GitHubClient:
    def __init__(self, token: str, *, retry: int = 0, timeout: int = 15):
        """GitHub API helper.

        Default ``retry=0`` avoids PyGithub's long 403/rate-limit backoff, which
        previously stalled the console ``/api/status`` fleet cost lookups.
        """
        self.token = token
        self.github = Github(
            auth=Auth.Token(token),
            retry=retry,
            timeout=timeout,
            seconds_between_requests=0.0,
            seconds_between_writes=0.0,
        )

    def get_repo(self, full_name: str) -> Repository:
        return self.github.get_repo(full_name)

    def get_permission(self, repo: Repository, username: str) -> str:
        try:
            permission = repo.get_collaborator_permission(username)
        except GithubException as exc:
            if exc.status == 404:
                return "none"
            raise
        if isinstance(permission, str):
            return permission
        return str(permission.permission)

    def get_issue(self, repo: Repository, issue_number: int) -> Issue:
        return repo.get_issue(issue_number)

    def create_issue(
        self,
        repo: Repository,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> Issue:
        kwargs: dict = {"title": title, "body": body}
        if labels:
            kwargs["labels"] = labels
        return repo.create_issue(**kwargs)

    def get_base_sha(self, repo: Repository, branch: str) -> str:
        return repo.get_branch(branch).commit.sha

    def get_pull(self, repo: Repository, number: int):
        return repo.get_pull(number)

    def get_pull_review_bundle(self, pull, *, max_chars: int) -> tuple[str, list[str], str]:
        """Return (diff_text, changed_files, head_sha) for review mode."""
        files: list[str] = []
        chunks: list[str] = []
        remaining = max_chars
        for file in pull.get_files():
            path = file.filename or ""
            if path:
                files.append(path)
            patch = file.patch or ""
            header = f"### {path} ({file.status})\n"
            piece = header + (patch if patch else "_binary or empty patch_\n")
            if remaining <= 0:
                chunks.append("\n...[diff truncated]\n")
                break
            if len(piece) > remaining:
                chunks.append(piece[:remaining] + "\n...[truncated]\n")
                remaining = 0
                break
            chunks.append(piece)
            remaining -= len(piece)
        return "".join(chunks), files, pull.head.sha

    def get_issue_comments(self, issue: Issue, limit: int = 50) -> list[str]:
        comments: list[str] = []
        for comment in issue.get_comments():
            body = comment.body or ""
            if BOT_COMMENT_MARKER in body:
                continue
            comments.append(f"@{comment.user.login}: {body}")
            if len(comments) >= limit:
                break
        return comments

    def post_status(self, issue: Issue, message: str) -> None:
        issue.create_comment(f"{BOT_COMMENT_MARKER}\n{message}")

    def has_trigger_marker(self, issue: Issue, comment_id: int) -> bool:
        marker = f"{BOT_COMMENT_MARKER}:trigger:{comment_id}"
        return any(marker in (comment.body or "") for comment in issue.get_comments())

    def create_repository_dispatch(
        self,
        repo: Repository,
        *,
        event_type: str,
        client_payload: dict | None = None,
    ) -> None:
        # PyGithub's create_repository_dispatch expects a Mapping for client_payload.
        repo.create_repository_dispatch(event_type, client_payload or {})

    def find_cost_ledger_issue(self, repo: Repository) -> Issue | None:
        """Locate the cost ledger issue without Search API (search 403s hang easily)."""
        # Prefer open issues first, then a short closed scan.
        for state in ("open", "closed"):
            try:
                for index, issue in enumerate(repo.get_issues(state=state)):
                    if issue.title == COST_LEDGER_TITLE:
                        return issue
                    if index >= 49:
                        break
            except GithubException:
                continue
        return None

    def ensure_cost_ledger_issue(self, repo: Repository) -> Issue:
        existing = self.find_cost_ledger_issue(repo)
        if existing is not None:
            return existing
        # Fallback search only if listing missed it; never block long on failures.
        query = f'repo:{repo.full_name} is:issue "{COST_LEDGER_TITLE}" in:title'
        try:
            results = self.github.search_issues(query)
            for issue in results:
                if issue.title == COST_LEDGER_TITLE:
                    return issue
        except GithubException:
            pass
        body = (
            f"{COST_LEDGER_MARKER}\n"
            "Automated cost ledger for issue-fix-bot.\n"
            "Do not close. Entries are appended as comments."
        )
        return self.create_issue(repo, title=COST_LEDGER_TITLE, body=body)

    def list_cost_ledger_comments(
        self,
        repo: Repository,
        *,
        limit: int = 200,
        create_if_missing: bool = True,
    ) -> list[str]:
        if create_if_missing:
            issue = self.ensure_cost_ledger_issue(repo)
        else:
            issue = self.find_cost_ledger_issue(repo)
            if issue is None:
                return []
        comments: list[str] = []
        for comment in issue.get_comments():
            comments.append(comment.body or "")
            if len(comments) >= limit:
                break
        return comments

    def record_cost_entry(self, repo: Repository, entry: CostEntry) -> None:
        issue = self.ensure_cost_ledger_issue(repo)
        issue.create_comment(serialize_cost_entry(entry))

    def get_open_pr_for_branch(
        self, repo: Repository, branch: str, base_branch: str
    ) -> object | None:
        for pull in repo.get_pulls(state="open", base=base_branch):
            if pull.head.ref == branch:
                return pull
        return None

    def _api_json(self, url: str) -> dict | list:
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "issue-fix-bot",
            },
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    def list_workflow_runs(
        self,
        repo: Repository,
        *,
        workflow_name: str = "Issue Fix Bot",
        created_after: datetime | None = None,
        limit: int = 30,
    ) -> list[WorkflowRunInfo]:
        """List recent workflow runs, filtered by display name when possible."""
        owner, name = repo.full_name.split("/", 1)
        # Prefer filtering via workflow file if we can resolve it; fall back to repo runs.
        runs_payload: list[dict] = []
        try:
            workflows_raw = self._api_json(
                f"https://api.github.com/repos/{owner}/{name}/actions/workflows?per_page=100"
            )
            workflows = workflows_raw if isinstance(workflows_raw, dict) else {}
            workflow_id = None
            for item in workflows.get("workflows") or []:
                if isinstance(item, dict) and (item.get("name") or "") == workflow_name:
                    workflow_id = item.get("id")
                    break
            if workflow_id is not None:
                data_raw = self._api_json(
                    f"https://api.github.com/repos/{owner}/{name}/actions/workflows/"
                    f"{workflow_id}/runs?per_page={max(1, min(limit, 100))}"
                )
                data = data_raw if isinstance(data_raw, dict) else {}
                runs_payload = [
                    item for item in (data.get("workflow_runs") or []) if isinstance(item, dict)
                ]
        except Exception:
            runs_payload = []
        if not runs_payload:
            data_raw = self._api_json(
                f"https://api.github.com/repos/{owner}/{name}/actions/runs"
                f"?per_page={max(1, min(limit, 100))}"
            )
            data = data_raw if isinstance(data_raw, dict) else {}
            runs_payload = [
                item
                for item in (data.get("workflow_runs") or [])
                if isinstance(item, dict) and (item.get("name") or "") == workflow_name
            ]

        out: list[WorkflowRunInfo] = []
        for item in runs_payload:
            created_raw = item.get("created_at") or ""
            if created_after is not None and created_raw:
                try:
                    created_dt = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
                    if created_dt < created_after:
                        continue
                except ValueError:
                    pass
            out.append(
                WorkflowRunInfo(
                    id=int(item["id"]),
                    name=str(item.get("name") or ""),
                    status=str(item.get("status") or ""),
                    conclusion=item.get("conclusion"),
                    html_url=str(item.get("html_url") or ""),
                    created_at=created_raw,
                    event=str(item.get("event") or ""),
                )
            )
            if len(out) >= limit:
                break
        return out

    def list_run_artifacts(self, repo: Repository, run_id: int) -> list[ArtifactInfo]:
        owner, name = repo.full_name.split("/", 1)
        data_raw = self._api_json(
            f"https://api.github.com/repos/{owner}/{name}/actions/runs/{run_id}/artifacts"
        )
        data = data_raw if isinstance(data_raw, dict) else {}
        out: list[ArtifactInfo] = []
        for item in data.get("artifacts") or []:
            if not isinstance(item, dict):
                continue
            out.append(
                ArtifactInfo(
                    id=int(item["id"]),
                    name=str(item.get("name") or ""),
                    size_in_bytes=int(item.get("size_in_bytes") or 0),
                    expired=bool(item.get("expired")),
                    archive_download_url=str(item.get("archive_download_url") or ""),
                )
            )
        return out

    def download_artifact_zip(
        self, repo: Repository, artifact_id: int, dest_path: Path
    ) -> Path:
        owner, name = repo.full_name.split("/", 1)
        url = (
            f"https://api.github.com/repos/{owner}/{name}/actions/artifacts/"
            f"{artifact_id}/zip"
        )
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "issue-fix-bot",
            },
            method="GET",
        )
        opener = urllib.request.build_opener(_StripAuthOnRedirectHandler())
        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with opener.open(request, timeout=120) as response:
            dest_path.write_bytes(response.read())
        return dest_path

    def get_failed_job_logs(self, repo: Repository, run_id: int, *, limit: int = 30_000) -> str:
        run = repo.get_workflow_run(run_id)
        chunks: list[str] = []
        remaining = limit
        for job in run.jobs():
            if (job.conclusion or "").lower() != "failure":
                continue
            header = f"### Job: {job.name} (#{job.id})\n"
            if remaining <= 0:
                break
            chunks.append(header[:remaining])
            remaining -= len(chunks[-1])
            try:
                log_text = self._download_job_log(repo, job.id)
            except Exception as exc:
                log_text = ""
                summary = self._failed_steps_summary(job)
                note = f"_Log download failed (`{type(exc).__name__}: {exc}`)._\n{summary}\n"
                chunks.append(note[:remaining])
                remaining -= len(chunks[-1])
                continue
            if not log_text:
                summary = self._failed_steps_summary(job)
                note = f"_No log content available._\n{summary}\n"
                chunks.append(note[:remaining])
                remaining -= len(chunks[-1])
                continue
            trimmed = log_text[-remaining:] if len(log_text) > remaining else log_text
            chunks.append(f"```\n{trimmed}\n```\n")
            remaining -= len(chunks[-1])
            if remaining <= 0:
                break
        return "".join(chunks).strip()

    def _failed_steps_summary(self, job: object) -> str:
        lines = ["Failed steps:"]
        for step in getattr(job, "steps", []) or []:
            if (getattr(step, "conclusion", None) or "").lower() != "failure":
                continue
            name = getattr(step, "name", "unknown")
            number = getattr(step, "number", "?")
            lines.append(f"- #{number} {name}")
        if len(lines) == 1:
            lines.append("- (no step details)")
        return "\n".join(lines)

    def _download_job_log(self, repo: Repository, job_id: int) -> str:
        owner, name = repo.full_name.split("/", 1)
        url = f"https://api.github.com/repos/{owner}/{name}/actions/jobs/{job_id}/logs"
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "issue-fix-bot",
            },
            method="GET",
        )
        opener = urllib.request.build_opener(_StripAuthOnRedirectHandler())
        try:
            with opener.open(request, timeout=60) as response:
                payload = response.read()
                content_type = (response.headers.get("Content-Type") or "").lower()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return ""
            raise
        if "zip" in content_type or payload[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                parts: list[str] = []
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    with archive.open(info) as handle:
                        parts.append(handle.read().decode("utf-8", errors="replace"))
                return "\n".join(parts)
        return payload.decode("utf-8", errors="replace")


class _StripAuthOnRedirectHandler(urllib.request.HTTPRedirectHandler):
    """GitHub job logs redirect to signed blob URLs that reject Authorization headers."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        for header in ("Authorization", "authorization"):
            if new_req.has_header(header):
                new_req.remove_header(header)
        return new_req
