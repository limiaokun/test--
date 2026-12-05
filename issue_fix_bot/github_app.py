from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from github import Auth, GithubIntegration


@dataclass(frozen=True)
class GitHubAppCredentials:
    app_id: int
    private_key: str
    installation_id: int | None = None
    repository: str | None = None


@dataclass(frozen=True)
class InstalledRepository:
    full_name: str
    installation_id: int
    private: bool
    default_branch: str | None = None


def normalize_private_key(private_key: str) -> str:
    key = private_key.strip()
    if "-----BEGIN" in key:
        # dotenv / shell often leave literal \n or \\n sequences
        while "\\n" in key:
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
    key_file = (
        source.get("ISSUE_FIX_BOT_APP_PRIVATE_KEY_FILE")
        or source.get("GITHUB_APP_PRIVATE_KEY_FILE")
        or ""
    ).strip()
    if key_file and not private_key:
        private_key = Path(key_file).expanduser().read_text(encoding="utf-8")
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


def mint_token_for_repository(
    credentials: GitHubAppCredentials,
    repository: str,
    *,
    installation_id: int | None = None,
) -> str:
    """Mint an installation token scoped to the installation that owns repository."""
    if "/" not in repository:
        raise ValueError(f"repository must be owner/name, got {repository!r}")
    auth = Auth.AppAuth(credentials.app_id, credentials.private_key)
    integration = GithubIntegration(auth=auth)
    if installation_id is None:
        owner, name = repository.split("/", 1)
        installation_id = integration.get_repo_installation(owner, name).id
    return integration.get_access_token(installation_id).token


def resolve_token_for_repository(
    repository: str,
    env: dict[str, str] | None = None,
    *,
    installation_id: int | None = None,
) -> str:
    """Prefer explicit GITHUB_TOKEN; otherwise mint an App token for this repository."""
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
    if installation_id is not None:
        from dataclasses import replace

        return mint_installation_token(replace(credentials, installation_id=installation_id))
    return mint_token_for_repository(credentials, repository)


def list_installed_repositories(
    credentials: GitHubAppCredentials,
) -> list[InstalledRepository]:
    """List repositories visible to the GitHub App across installations."""
    auth = Auth.AppAuth(credentials.app_id, credentials.private_key)
    integration = GithubIntegration(auth=auth)
    results: list[InstalledRepository] = []
    for installation in integration.get_installations():
        installation_id = int(installation.id)
        for repo in installation.get_repos():
            full_name = getattr(repo, "full_name", None) or f"{repo.owner.login}/{repo.name}"
            default_branch = getattr(repo, "default_branch", None)
            results.append(
                InstalledRepository(
                    full_name=str(full_name),
                    installation_id=installation_id,
                    private=bool(getattr(repo, "private", False)),
                    default_branch=str(default_branch) if default_branch else None,
                )
            )
    results.sort(key=lambda item: item.full_name.lower())
    return results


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
