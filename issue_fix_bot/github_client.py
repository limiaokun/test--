from github import Auth, Github
from github.GithubException import GithubException
from github.Issue import Issue
from github.Repository import Repository

BOT_COMMENT_MARKER = "<!-- issue-fix-bot -->"


class GitHubClient:
    def __init__(self, token: str):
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
