import pytest

from issue_fix_bot.github_app import (
    GitHubAppCredentials,
    load_app_credentials_from_env,
    normalize_private_key,
    resolve_github_token,
)


def test_normalize_private_key_expands_escaped_newlines() -> None:
    raw = "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----"
    assert normalize_private_key(raw) == (
        "-----BEGIN PRIVATE KEY-----\nABC\n-----END PRIVATE KEY-----"
    )


def test_load_app_credentials_from_env() -> None:
    pem = "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----"
    creds = load_app_credentials_from_env(
        {
            "ISSUE_FIX_BOT_APP_ID": "12345",
            "ISSUE_FIX_BOT_APP_PRIVATE_KEY": pem,
            "ISSUE_FIX_BOT_APP_INSTALLATION_ID": "99",
            "GITHUB_REPOSITORY": "owner/repo",
        }
    )
    assert creds is not None
    assert creds.app_id == 12345
    assert creds.installation_id == 99
    assert "\nABC\n" in creds.private_key


def test_load_app_credentials_missing_returns_none() -> None:
    assert load_app_credentials_from_env({"GITHUB_TOKEN": "x"}) is None


def test_resolve_github_token_prefers_explicit_token() -> None:
    pem = "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----"
    token = resolve_github_token(
        {
            "GITHUB_TOKEN": "ghs_explicit",
            "ISSUE_FIX_BOT_APP_ID": "1",
            "ISSUE_FIX_BOT_APP_PRIVATE_KEY": pem,
        }
    )
    assert token == "ghs_explicit"


def test_resolve_github_token_requires_credentials() -> None:
    with pytest.raises(RuntimeError, match="GITHUB_TOKEN is required"):
        resolve_github_token({})


def test_mint_token_for_repository(monkeypatch) -> None:
    from issue_fix_bot import github_app

    class FakeAccess:
        token = "ghs_repo_token"

    class FakeInstallation:
        id = 55

    class FakeIntegration:
        def __init__(self, auth) -> None:
            self.auth = auth

        def get_repo_installation(self, owner: str, name: str):
            assert owner == "acme"
            assert name == "widgets"
            return FakeInstallation()

        def get_access_token(self, installation_id: int):
            assert installation_id == 55
            return FakeAccess()

    monkeypatch.setattr(github_app, "GithubIntegration", FakeIntegration)
    monkeypatch.setattr(
        github_app,
        "Auth",
        type("Auth", (), {"AppAuth": staticmethod(lambda app_id, key: (app_id, key))}),
    )
    token = github_app.mint_token_for_repository(
        GitHubAppCredentials(app_id=1, private_key="pem"),
        "acme/widgets",
    )
    assert token == "ghs_repo_token"


def test_list_installed_repositories(monkeypatch) -> None:
    from issue_fix_bot import github_app

    class FakeRepo:
        def __init__(self, full_name: str, private: bool = False) -> None:
            self.full_name = full_name
            self.private = private
            self.default_branch = "main"
            owner, name = full_name.split("/", 1)
            self.owner = type("Owner", (), {"login": owner})()
            self.name = name

    class FakeInstallation:
        def __init__(self, installation_id: int, repos: list[FakeRepo]) -> None:
            self.id = installation_id
            self._repos = repos

        def get_repos(self):
            return list(self._repos)

    class FakeIntegration:
        def __init__(self, auth) -> None:
            self.auth = auth

        def get_installations(self):
            return [
                FakeInstallation(10, [FakeRepo("zeta/one"), FakeRepo("alpha/two", private=True)]),
            ]

    monkeypatch.setattr(github_app, "GithubIntegration", FakeIntegration)
    monkeypatch.setattr(
        github_app,
        "Auth",
        type("Auth", (), {"AppAuth": staticmethod(lambda app_id, key: (app_id, key))}),
    )

    repos = github_app.list_installed_repositories(
        GitHubAppCredentials(app_id=1, private_key="pem")
    )
    assert [item.full_name for item in repos] == ["alpha/two", "zeta/one"]
    assert repos[0].private is True
    assert repos[0].installation_id == 10


def test_mint_installation_token_uses_integration(monkeypatch) -> None:
    from issue_fix_bot import github_app

    class FakeAccess:
        token = "ghs_from_app"

    class FakeInstallation:
        id = 77

    class FakeIntegration:
        def __init__(self, auth) -> None:
            self.auth = auth

        def get_repo_installation(self, owner: str, name: str):
            assert owner == "owner"
            assert name == "repo"
            return FakeInstallation()

        def get_access_token(self, installation_id: int):
            assert installation_id == 77
            return FakeAccess()

    monkeypatch.setattr(github_app, "GithubIntegration", FakeIntegration)
    monkeypatch.setattr(
        github_app,
        "Auth",
        type("Auth", (), {"AppAuth": staticmethod(lambda app_id, key: (app_id, key))}),
    )

    token = github_app.mint_installation_token(
        GitHubAppCredentials(
            app_id=1,
            private_key="-----BEGIN PRIVATE KEY-----\nABC\n-----END PRIVATE KEY-----",
            repository="owner/repo",
        )
    )
    assert token == "ghs_from_app"
