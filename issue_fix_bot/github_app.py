from __future__ import annotations

import os
from dataclasses import dataclass

from github import Auth, GithubIntegration


@dataclass(frozen=True)
class GitHubAppCredentials:
    app_id: int
    private_key: str
    installation_id: int | None = None
    repository: str | None = None


def normalize_private_key(private_key: str) -> str:
    key = private_key.strip()
    if "\\n" in key and "-----BEGIN" in key:
        key = key.replace("\\n", "\n")
    return key


def load_app_credentials_from_env(
    env: dict[str, str] | None = None,
) -> GitHubAppCredentials | None:
    source = os.environ if env is None else env
    app_id_raw = (source.get("ISSUE_FIX_BOT_APP_ID") or source.get("GITHUB_APP_ID") or "").strip()
    private_key = (
        source.get("ISSUE_FIX_BOT_APP_PRIVATE_KEY") or source.get("GITHUB_APP_PRIVATE_KEY") or ""
    ).strip()
    if not app_id_raw or not private_key:
        return None
    installation_raw = (
        source.get("ISSUE_FIX_BOT_APP_INSTALLATION_ID")
        or source.get("GITHUB_APP_INSTALLATION_ID")
        or ""
    ).strip()
    repository = (source.get("GITHUB_REPOSITORY") or "").strip() or None
    return GitHubAppCredentials(
        app_id=int(app_id_raw),
        private_key=normalize_private_key(private_key),
        installation_id=int(installation_raw) if installation_raw else None,
        repository=repository,
    )


def mint_installation_token(credentials: GitHubAppCredentials) -> str:
    auth = Auth.AppAuth(credentials.app_id, credentials.private_key)
    integration = GithubIntegration(auth=auth)
    installation_id = credentials.installation_id
    if installation_id is None:
        if not credentials.repository or "/" not in credentials.repository:
            raise RuntimeError(
                "GitHub App installation_id is required when GITHUB_REPOSITORY is unset"
            )
        owner, name = credentials.repository.split("/", 1)
        installation_id = integration.get_repo_installation(owner, name).id
    access = integration.get_access_token(installation_id)
    return access.token


def resolve_github_token(env: dict[str, str] | None = None) -> str:
    """Prefer an explicit token; otherwise mint a GitHub App installation token."""
    source = os.environ if env is None else env
    explicit = (source.get("GITHUB_TOKEN") or source.get("GH_TOKEN") or "").strip()
    if explicit:
        return explicit
    credentials = load_app_credentials_from_env(source)
    if credentials is None:
        raise RuntimeError(
            "GITHUB_TOKEN is required, or set ISSUE_FIX_BOT_APP_ID and "
            "ISSUE_FIX_BOT_APP_PRIVATE_KEY"
        )
    return mint_installation_token(credentials)
