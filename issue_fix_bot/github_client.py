import io
import urllib.error
import urllib.request
import zipfile

from github import Auth, Github
from github.GithubException import GithubException
from github.Issue import Issue
from github.Repository import Repository

BOT_COMMENT_MARKER = "<!-- issue-fix-bot -->"


class GitHubClient:
    def __init__(self, token: str):
        self.token = token
        self.github = Github(auth=Auth.Token(token))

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

    def get_open_pr_for_branch(
        self, repo: Repository, branch: str, base_branch: str
    ) -> object | None:
        for pull in repo.get_pulls(state="open", base=base_branch):
            if pull.head.ref == branch:
                return pull
        return None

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
            log_text = self._download_job_log(repo, job.id)
            if not log_text:
                note = "_No log content available._\n"
                chunks.append(note[:remaining])
                remaining -= len(chunks[-1])
                continue
            trimmed = log_text[-remaining:] if len(log_text) > remaining else log_text
            chunks.append(f"```\n{trimmed}\n```\n")
            remaining -= len(chunks[-1])
            if remaining <= 0:
                break
        return "".join(chunks).strip()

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
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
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
