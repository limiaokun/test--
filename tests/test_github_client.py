from types import SimpleNamespace

import pytest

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
