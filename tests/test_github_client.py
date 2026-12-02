from types import SimpleNamespace

import pytest
from github.GithubException import GithubException

from issue_fix_bot.github_client import GitHubClient


@pytest.mark.parametrize(
    ("permission", "expected"),
    [
        ("admin", "admin"),
        (SimpleNamespace(permission="write"), "write"),
    ],
)
def test_get_permission_accepts_string_and_object(permission, expected: str) -> None:
    class FakeRepository:
        def get_collaborator_permission(self, username: str):
            assert username == "maintainer"
            return permission

    client = GitHubClient("token")
    assert client.get_permission(FakeRepository(), "maintainer") == expected


def test_get_open_pr_for_branch_filters_by_head_and_base() -> None:
    target = SimpleNamespace(head=SimpleNamespace(ref="bot/issue-42"))

    class FakeRepository:
        def __init__(self) -> None:
            self.kwargs: dict = {}

        def get_pulls(self, **kwargs):
            self.kwargs = kwargs
            return [
                SimpleNamespace(head=SimpleNamespace(ref="bot/issue-41")),
                target,
            ]

    repo = FakeRepository()
    client = GitHubClient("token")

    pull = client.get_open_pr_for_branch(repo, "bot/issue-42", "main")

    assert pull is target
    assert repo.kwargs == {"state": "open", "base": "main"}


def test_get_permission_treats_unknown_user_as_no_permission() -> None:
    class FakeRepository:
        def get_collaborator_permission(self, username: str):
            raise GithubException(404, {"message": "Not Found"}, None)

    client = GitHubClient("token")

    assert client.get_permission(FakeRepository(), "outsider") == "none"
