from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from issue_fix_bot.platform.db import PlatformDB

_SLUG_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _slugify_login(login: str) -> str:
    base = re.sub(r"[^a-z0-9-]+", "-", login.lower()).strip("-") or "user"
    if not _SLUG_RE.fullmatch(base):
        base = f"user-{secrets.token_hex(3)}"
    return base[:64]


@dataclass(frozen=True)
class UserRow:
    id: int
    github_id: int
    login: str
    name: str | None
    avatar_url: str | None


@dataclass(frozen=True)
class TenantRow:
    id: int
    slug: str
    name: str


@dataclass(frozen=True)
class SessionRow:
    id: str
    user_id: int
    tenant_id: int
    expires_at: str


@dataclass(frozen=True)
class InstallationRow:
    id: int
    tenant_id: int
    installation_id: int
    account_login: str | None
    account_type: str | None


@dataclass(frozen=True)
class ProjectRow:
    id: int
    tenant_id: int
    slug: str
    name: str
    description: str | None
    archived: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class RequirementRow:
    id: str
    tenant_id: int
    project_id: int
    repository: str | None
    title: str
    description: str | None
    req_type: str
    priority: str
    status: str
    source_type: str
    source_external_id: str | None
    source_url: str | None
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ProjectContextRow:
    id: str
    tenant_id: int
    project_id: int
    repository: str | None
    status: str
    current_version_id: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ContextVersionRow:
    id: str
    context_id: str
    tenant_id: int
    project_id: int
    version_no: int
    status: str
    commit_sha: str | None
    scanner_version: str | None
    package: dict[str, Any]
    sources: list[dict[str, Any]]
    notes: str | None
    created_by: int | None
    confirmed_by: int | None
    confirmed_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DevelopmentPlanRow:
    id: str
    tenant_id: int
    project_id: int
    requirement_id: str | None
    context_version_id: str | None
    title: str
    goal: str | None
    scope: str | None
    tech_approach: str | None
    risk_level: str
    risk_reason: str | None
    risk_confidence: float | None
    policy_decision: str
    policy_evidence: list[dict[str, Any]]
    status: str
    version_no: int
    estimated_cost_usd: float | None
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PlanTaskRow:
    id: str
    plan_id: str
    tenant_id: int
    title: str
    description: str | None
    acceptance: str | None
    suggested_role: str | None
    depends_on: list[str]
    affected_paths: list[str]
    sort_order: int
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DecisionRow:
    id: str
    tenant_id: int
    project_id: int
    plan_id: str
    plan_version_no: int
    status: str
    risk_level: str
    action_summary: str | None
    policy_decision: str
    rationale: str | None
    decision_reason: str | None
    decided_by: int | None
    decided_at: str | None
    expires_at: str | None
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AgentTemplateRow:
    id: str
    tenant_id: int
    slug: str
    name: str
    description: str | None
    role: str
    enabled: bool
    builtin: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AgentTemplateVersionRow:
    id: str
    template_id: str
    tenant_id: int
    version_no: int
    status: str
    prompt: str | None
    model: str | None
    capabilities: list[str]
    tools: list[str]
    max_steps: int | None
    timeout_seconds: int | None
    cost_limit: float | None
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AgentInstanceRow:
    id: str
    tenant_id: int
    project_id: int | None
    plan_id: str | None
    plan_task_id: str | None
    template_id: str
    template_version_id: str
    name: str
    status: str
    prompt_override: str | None
    model_override: str | None
    max_concurrent_assignments: int = 1
    running_assignment_count: int = 0
    created_by: int | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class OrchestrationRunRow:
    id: str
    tenant_id: int
    project_id: int
    plan_id: str
    requirement_id: str | None
    trace_id: str
    status: str
    team_plan: dict[str, Any]
    replan_count: int
    max_agents: int
    max_replans: int
    max_concurrency: int
    last_error: str | None
    created_by: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class OrchestrationAssignmentRow:
    id: str
    run_id: str
    tenant_id: int
    plan_task_id: str | None
    agent_instance_id: str | None
    template_id: str | None
    role: str | None
    parallel_group: int
    depends_on: list[str]
    status: str
    sort_order: int
    priority: int = 0
    required_capabilities: list[str] | None = None
    retry_count: int = 0
    max_retries: int = 2
    failure_reason: str | None = None
    dispatch_attempt_id: str | None = None
    queue_job_id: str | None = None
    platform_task_id: str | None = None
    completion_execution_id: str | None = None
    concurrency_released: int = 0
    started_at: str | None = None
    queued_at: str | None = None
    completed_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class OrchestrationEventRow:
    id: int
    run_id: str
    tenant_id: int
    event_type: str
    message: str | None
    detail: dict[str, Any] | None
    created_at: str


@dataclass(frozen=True)
class AgentExecutionRow:
    id: str
    tenant_id: int
    agent_instance_id: str
    orchestration_run_id: str | None
    assignment_id: str | None
    platform_task_id: str | None
    queue_job_id: str | None
    repository: str | None
    mode: str | None
    status: str
    adapter: str
    error: str | None
    created_by: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class SandboxInstanceRow:
    id: str
    tenant_id: int
    agent_execution_id: str | None
    platform_task_id: str | None
    lease_id: str | None
    mode: str
    status: str
    repository: str | None
    workspace_path: str | None
    image: str | None
    hardening: dict[str, Any]
    error: str | None
    created_by: int | None
    started_at: str | None
    released_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class IntegrationRunRow:
    id: str
    tenant_id: int
    project_id: int | None
    orchestration_run_id: str | None
    plan_id: str | None
    repository: str | None
    status: str
    base_sha: str | None
    result_summary: str | None
    error: str | None
    created_by: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class IntegrationPatchRow:
    id: str
    integration_run_id: str
    tenant_id: int
    agent_execution_id: str | None
    platform_task_id: str | None
    role: str | None
    patch_ref: str | None
    status: str
    conflict_paths: list[str]
    notes: str | None
    apply_mode: str | None = None
    content_sha256: str | None = None
    validation_status: str = "UNVALIDATED"
    base_sha: str | None = None
    file_changes: list[str] | None = None
    attempt_id: str | None = None
    attempt_generation: int | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class DeliveryRecordRow:
    id: str
    tenant_id: int
    integration_run_id: str | None
    orchestration_run_id: str | None
    repository: str | None
    status: str
    delivery_kind: str
    branch: str | None
    pull_request_url: str | None
    summary: str | None
    detail: dict[str, Any]
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class QualityRunRow:
    id: str
    tenant_id: int
    integration_run_id: str
    status: str
    command: str | None
    returncode: int | None
    output: str | None
    detail: dict[str, Any]
    created_by: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class WorkflowDefinitionRow:
    id: str
    tenant_id: int
    slug: str
    name: str
    description: str | None
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class WorkflowVersionRow:
    id: str
    definition_id: str
    tenant_id: int
    version_no: int
    schema: dict[str, Any]
    created_by: int | None
    created_at: str


@dataclass(frozen=True)
class WorkflowRunRow:
    id: str
    tenant_id: int
    definition_id: str
    version_id: str
    orchestration_run_id: str | None
    status: str
    current_step_id: str | None
    error: str | None
    detail: dict[str, Any]
    created_by: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class WorkflowStepRow:
    id: str
    run_id: str
    tenant_id: int
    node_id: str
    kind: str
    sort_order: int
    status: str
    assignment_id: str | None
    agent_instance_id: str | None
    detail: dict[str, Any]
    error: str | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str



@dataclass(frozen=True)
class SkillRow:
    id: str
    tenant_id: int
    slug: str
    name: str
    description: str | None
    source: str
    source_ref: str | None
    enabled: bool
    builtin: bool
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class SkillVersionRow:
    id: str
    skill_id: str
    tenant_id: int
    version_no: int
    status: str
    content: str
    checksum: str
    scan_status: str
    scan_notes: str | None
    created_by: int | None
    created_at: str


@dataclass(frozen=True)
class SkillGrantRow:
    id: str
    tenant_id: int
    skill_id: str
    template_id: str
    created_by: int | None
    created_at: str


@dataclass(frozen=True)
class RepoRow:
    id: int
    tenant_id: int
    project_id: int | None
    installation_id: int
    full_name: str
    private: bool
    enabled: bool
    default_branch: str | None


@dataclass(frozen=True)
class AuditLogRow:
    id: int
    tenant_id: int
    user_id: int | None
    action: str
    resource_type: str | None
    resource_id: str | None
    detail: dict[str, Any] | None
    created_at: str
    actor_login: str | None = None
    correlation_id: str | None = None


@dataclass(frozen=True)
class UsageRecordRow:
    id: str
    tenant_id: int
    recorded_at: str
    cost_usd: float
    api_calls: int | None
    model_name: str | None
    mode: str | None
    repository: str | None
    task_id: str | None
    attempt_id: int | None
    agent_execution_id: str | None
    agent_instance_id: str | None
    project_id: int | None
    correlation_id: str | None
    source: str
    detail: dict[str, Any] | None


@dataclass(frozen=True)
class TaskRow:
    id: str
    tenant_id: int
    repository: str
    issue_number: int | None
    issue_title: str | None
    mode: str | None
    status: str
    queue_job_id: str
    delivery_id: str | None
    attempts: int
    max_attempts: int
    last_error: str | None
    reason: str | None
    client_payload_json: str | None
    github_run_id: int | None
    github_run_url: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TaskAttemptRow:
    id: int
    task_id: str
    attempt_no: int
    status: str
    error: str | None
    created_at: str
    finished_at: str | None


@dataclass(frozen=True)
class TaskArtifactRow:
    id: int
    task_id: str
    attempt_id: int
    kind: str
    path: str
    content_type: str
    bytes: int
    created_at: str


@dataclass(frozen=True)
class ProviderConfigRow:
    id: int
    tenant_id: int
    provider: str
    api_base_url: str | None
    api_key_encrypted: str | None
    model: str | None
    fallback_models_json: str | None
    mode_models_json: str | None
    cost_limit: float | None
    daily_cost_limit: float | None
    max_steps: int | None
    timeout_seconds: int | None
    created_at: str
    updated_at: str
    agent_backend: str | None = None


class PlatformStore:
    def __init__(self, db: PlatformDB) -> None:
        self.db = db

    def upsert_user_from_github(self, profile: dict[str, Any]) -> UserRow:
        github_id = int(profile["id"])
        login = str(profile["login"])
        name = profile.get("name")
        avatar = profile.get("avatar_url")
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE github_id = ?", (github_id,)
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE users SET login=?, name=?, avatar_url=?, updated_at=? WHERE id=?",
                    (login, name, avatar, now, row["id"]),
                )
                user_id = int(row["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO users (github_id, login, name, avatar_url, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (github_id, login, name, avatar, now, now),
                )
                user_id = int(cur.lastrowid)
            # single-tenant owner: ensure personal tenant + membership
            membership = conn.execute(
                "SELECT m.tenant_id, t.slug, t.name FROM memberships m "
                "JOIN tenants t ON t.id = m.tenant_id WHERE m.user_id = ? LIMIT 1",
                (user_id,),
            ).fetchone()
            if membership is None:
                slug = _slugify_login(login)
                # uniquify slug
                n = 0
                candidate = slug
                while conn.execute(
                    "SELECT 1 FROM tenants WHERE slug = ?", (candidate,)
                ).fetchone():
                    n += 1
                    candidate = f"{slug}-{n}"
                cur = conn.execute(
                    "INSERT INTO tenants (slug, name, created_at) VALUES (?, ?, ?)",
                    (candidate, f"{login}'s workspace", now),
                )
                tenant_id = int(cur.lastrowid)
                conn.execute(
                    "INSERT INTO memberships (tenant_id, user_id, role, created_at) "
                    "VALUES (?, ?, 'owner', ?)",
                    (tenant_id, user_id, now),
                )
                conn.execute(
                    "INSERT INTO projects "
                    "(tenant_id, slug, name, description, archived, created_at, updated_at) "
                    "VALUES (?, 'default', 'Default', ?, 0, ?, ?)",
                    (tenant_id, f"Default project for {login}", now, now),
                )
            conn.commit()
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return UserRow(
            id=int(user["id"]),
            github_id=int(user["github_id"]),
            login=user["login"],
            name=user["name"],
            avatar_url=user["avatar_url"],
        )

    def get_user(self, user_id: int) -> UserRow | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        return UserRow(
            id=int(row["id"]),
            github_id=int(row["github_id"]),
            login=row["login"],
            name=row["name"],
            avatar_url=row["avatar_url"],
        )

    def get_user_by_github_id(self, github_id: int) -> UserRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE github_id = ?", (int(github_id),)
            ).fetchone()
        if row is None:
            return None
        return UserRow(
            id=int(row["id"]),
            github_id=int(row["github_id"]),
            login=row["login"],
            name=row["name"],
            avatar_url=row["avatar_url"],
        )

    def get_user_by_login(self, login: str) -> UserRow | None:
        cleaned = (login or "").strip()
        if not cleaned:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE login = ? COLLATE NOCASE LIMIT 1",
                (cleaned,),
            ).fetchone()
        if row is None:
            return None
        return UserRow(
            id=int(row["id"]),
            github_id=int(row["github_id"]),
            login=row["login"],
            name=row["name"],
            avatar_url=row["avatar_url"],
        )

    def get_first_user(self) -> UserRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users ORDER BY id ASC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return UserRow(
            id=int(row["id"]),
            github_id=int(row["github_id"]),
            login=row["login"],
            name=row["name"],
            avatar_url=row["avatar_url"],
        )

    def count_users(self) -> int:
        with self.db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        return int(row["n"] if row is not None else 0)

    def user_is_tenant_member(self, *, tenant_id: int, user_id: int) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM memberships WHERE tenant_id = ? AND user_id = ? LIMIT 1",
                (tenant_id, user_id),
            ).fetchone()
        return row is not None

    def get_repository_binding(
        self, *, tenant_id: int, full_name: str
    ) -> RepoRow | None:
        cleaned = (full_name or "").strip()
        if not cleaned:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE tenant_id = ? AND full_name = ?",
                (tenant_id, cleaned),
            ).fetchone()
        return None if row is None else self._repo_from_row(row)

    def primary_tenant_for_user(self, user_id: int) -> TenantRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT t.* FROM tenants t "
                "JOIN memberships m ON m.tenant_id = t.id "
                "WHERE m.user_id = ? ORDER BY m.id ASC LIMIT 1",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return TenantRow(id=int(row["id"]), slug=row["slug"], name=row["name"])

    def create_session(
        self, *, user_id: int, tenant_id: int, ttl_hours: int = 168
    ) -> SessionRow:
        session_id = secrets.token_urlsafe(32)
        now = _utc_now()
        expires = now + timedelta(hours=ttl_hours)
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, user_id, tenant_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (session_id, user_id, tenant_id, _iso(now), _iso(expires)),
            )
            conn.commit()
        return SessionRow(
            id=session_id,
            user_id=user_id,
            tenant_id=tenant_id,
            expires_at=_iso(expires),
        )

    def get_session(self, session_id: str) -> SessionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        expires = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        if expires < _utc_now():
            self.delete_session(session_id)
            return None
        return SessionRow(
            id=row["id"],
            user_id=int(row["user_id"]),
            tenant_id=int(row["tenant_id"]),
            expires_at=row["expires_at"],
        )

    def delete_session(self, session_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()

    def save_oauth_state(self, state: str, *, next_path: str | None = None, ttl_minutes: int = 15) -> None:
        now = _utc_now()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO oauth_states (state, created_at, expires_at, next_path) "
                "VALUES (?, ?, ?, ?)",
                (state, _iso(now), _iso(now + timedelta(minutes=ttl_minutes)), next_path),
            )
            conn.commit()

    def consume_oauth_state(self, state: str) -> str | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM oauth_states WHERE state = ?", (state,)
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            conn.commit()
        expires = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        if expires < _utc_now():
            return None
        return row["next_path"]

    def upsert_installation(
        self,
        *,
        tenant_id: int,
        installation_id: int,
        account_login: str | None,
        account_type: str | None,
    ) -> InstallationRow:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM github_installations WHERE installation_id = ?",
                (installation_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE github_installations SET tenant_id=?, account_login=?, "
                    "account_type=?, updated_at=? WHERE installation_id=?",
                    (tenant_id, account_login, account_type, now, installation_id),
                )
                row_id = int(existing["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO github_installations "
                    "(tenant_id, installation_id, account_login, account_type, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (tenant_id, installation_id, account_login, account_type, now, now),
                )
                row_id = int(cur.lastrowid)
            conn.commit()
            row = conn.execute(
                "SELECT * FROM github_installations WHERE id = ?", (row_id,)
            ).fetchone()
        return InstallationRow(
            id=int(row["id"]),
            tenant_id=int(row["tenant_id"]),
            installation_id=int(row["installation_id"]),
            account_login=row["account_login"],
            account_type=row["account_type"],
        )

    def list_installations(self, tenant_id: int) -> list[InstallationRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM github_installations WHERE tenant_id = ? ORDER BY id",
                (tenant_id,),
            ).fetchall()
        return [
            InstallationRow(
                id=int(r["id"]),
                tenant_id=int(r["tenant_id"]),
                installation_id=int(r["installation_id"]),
                account_login=r["account_login"],
                account_type=r["account_type"],
            )
            for r in rows
        ]

    def ensure_default_project(self, tenant_id: int) -> ProjectRow:
        existing = self.list_projects(tenant_id, include_archived=True)
        if existing:
            return existing[0]
        return self.create_project(
            tenant_id=tenant_id,
            slug="default",
            name="Default",
            description="Default project",
        )

    def create_project(
        self,
        *,
        tenant_id: int,
        name: str,
        slug: str | None = None,
        description: str | None = None,
    ) -> ProjectRow:
        now = _iso(_utc_now())
        base = (slug or name).strip().lower()
        base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-") or "project"
        if not _SLUG_RE.fullmatch(base):
            base = f"project-{secrets.token_hex(3)}"
        base = base[:64]
        with self.db.connect() as conn:
            candidate = base
            n = 0
            while conn.execute(
                "SELECT 1 FROM projects WHERE tenant_id = ? AND slug = ?",
                (tenant_id, candidate),
            ).fetchone():
                n += 1
                candidate = f"{base}-{n}"[:64]
            cur = conn.execute(
                "INSERT INTO projects "
                "(tenant_id, slug, name, description, archived, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 0, ?, ?)",
                (tenant_id, candidate, name.strip() or candidate, description, now, now),
            )
            row_id = int(cur.lastrowid)
            conn.commit()
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (row_id,)).fetchone()
        return self._project_from_row(row)

    def get_project(self, *, tenant_id: int, project_id: int) -> ProjectRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND tenant_id = ?",
                (project_id, tenant_id),
            ).fetchone()
        return None if row is None else self._project_from_row(row)

    def list_projects(
        self, tenant_id: int, *, include_archived: bool = False
    ) -> list[ProjectRow]:
        with self.db.connect() as conn:
            if include_archived:
                rows = conn.execute(
                    "SELECT * FROM projects WHERE tenant_id = ? ORDER BY id ASC",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM projects WHERE tenant_id = ? AND archived = 0 "
                    "ORDER BY id ASC",
                    (tenant_id,),
                ).fetchall()
        return [self._project_from_row(r) for r in rows]

    def update_project(
        self,
        *,
        tenant_id: int,
        project_id: int,
        name: str | None = None,
        description: str | None = None,
        archived: bool | None = None,
    ) -> ProjectRow | None:
        current = self.get_project(tenant_id=tenant_id, project_id=project_id)
        if current is None:
            return None
        now = _iso(_utc_now())
        new_name = current.name if name is None else (name.strip() or current.name)
        new_desc = current.description if description is None else description
        new_archived = current.archived if archived is None else archived
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE projects SET name=?, description=?, archived=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    new_name,
                    new_desc,
                    1 if new_archived else 0,
                    now,
                    project_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND tenant_id = ?",
                (project_id, tenant_id),
            ).fetchone()
        return None if row is None else self._project_from_row(row)

    def list_repositories_for_project(
        self, *, tenant_id: int, project_id: int
    ) -> list[RepoRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM repositories WHERE tenant_id = ? AND project_id = ? "
                "ORDER BY full_name",
                (tenant_id, project_id),
            ).fetchall()
        return [self._repo_from_row(r) for r in rows]

    def create_requirement(
        self,
        *,
        tenant_id: int,
        project_id: int,
        title: str,
        description: str | None = None,
        req_type: str = "Feature",
        priority: str = "medium",
        status: str = "NEW",
        source_type: str = "platform",
        source_external_id: str | None = None,
        source_url: str | None = None,
        repository: str | None = None,
        created_by: int | None = None,
        requirement_id: str | None = None,
    ) -> RequirementRow:
        if self.get_project(tenant_id=tenant_id, project_id=project_id) is None:
            raise ValueError("project_not_found")
        now = _iso(_utc_now())
        req_id = requirement_id or f"req_{secrets.token_hex(8)}"
        title_clean = title.strip()
        if not title_clean:
            raise ValueError("title_required")
        with self.db.connect() as conn:
            if source_type == "github_issue" and source_external_id:
                existing = conn.execute(
                    "SELECT * FROM requirements WHERE tenant_id = ? AND source_type = ? "
                    "AND source_external_id = ? LIMIT 1",
                    (tenant_id, source_type, source_external_id),
                ).fetchone()
                if existing:
                    return self._requirement_from_row(existing)
            conn.execute(
                "INSERT INTO requirements "
                "(id, tenant_id, project_id, repository, title, description, req_type, "
                "priority, status, source_type, source_external_id, source_url, "
                "created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    req_id,
                    tenant_id,
                    project_id,
                    repository,
                    title_clean,
                    description,
                    req_type,
                    priority,
                    status,
                    source_type,
                    source_external_id,
                    source_url,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM requirements WHERE id = ?", (req_id,)
            ).fetchone()
        return self._requirement_from_row(row)

    def get_requirement(
        self, *, tenant_id: int, requirement_id: str
    ) -> RequirementRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM requirements WHERE id = ? AND tenant_id = ?",
                (requirement_id, tenant_id),
            ).fetchone()
        return None if row is None else self._requirement_from_row(row)

    def list_requirements(
        self,
        tenant_id: int,
        *,
        project_id: int | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[RequirementRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM requirements WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._requirement_from_row(r) for r in rows]

    def update_requirement(
        self,
        *,
        tenant_id: int,
        requirement_id: str,
        title: str | None = None,
        description: str | None = None,
        req_type: str | None = None,
        priority: str | None = None,
        status: str | None = None,
        repository: str | None = None,
    ) -> RequirementRow | None:
        current = self.get_requirement(
            tenant_id=tenant_id, requirement_id=requirement_id
        )
        if current is None:
            return None
        now = _iso(_utc_now())
        new_title = current.title if title is None else title.strip() or current.title
        new_desc = current.description if description is None else description
        new_type = current.req_type if req_type is None else req_type
        new_priority = current.priority if priority is None else priority
        new_status = current.status if status is None else status
        new_repo = current.repository if repository is None else repository
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE requirements SET title=?, description=?, req_type=?, priority=?, "
                "status=?, repository=?, updated_at=? WHERE id=? AND tenant_id=?",
                (
                    new_title,
                    new_desc,
                    new_type,
                    new_priority,
                    new_status,
                    new_repo,
                    now,
                    requirement_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM requirements WHERE id = ? AND tenant_id = ?",
                (requirement_id, tenant_id),
            ).fetchone()
        return None if row is None else self._requirement_from_row(row)

    def ensure_project_context(
        self,
        *,
        tenant_id: int,
        project_id: int,
        repository: str | None = None,
    ) -> ProjectContextRow:
        if self.get_project(tenant_id=tenant_id, project_id=project_id) is None:
            raise ValueError("project_not_found")
        repo_key = (repository or "").strip()
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_contexts WHERE tenant_id = ? AND project_id = ? "
                "AND IFNULL(repository, '') = ?",
                (tenant_id, project_id, repo_key),
            ).fetchone()
            if row is None:
                ctx_id = f"ctx_{secrets.token_hex(8)}"
                conn.execute(
                    "INSERT INTO project_contexts "
                    "(id, tenant_id, project_id, repository, status, current_version_id, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, 'empty', NULL, ?, ?)",
                    (
                        ctx_id,
                        tenant_id,
                        project_id,
                        repo_key,
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM project_contexts WHERE id = ?", (ctx_id,)
                ).fetchone()
        return self._project_context_from_row(row)

    def get_project_context(
        self, *, tenant_id: int, context_id: str
    ) -> ProjectContextRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_contexts WHERE id = ? AND tenant_id = ?",
                (context_id, tenant_id),
            ).fetchone()
        return None if row is None else self._project_context_from_row(row)

    def list_project_contexts(
        self, tenant_id: int, *, project_id: int | None = None
    ) -> list[ProjectContextRow]:
        sql = "SELECT * FROM project_contexts WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        sql += " ORDER BY updated_at DESC"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._project_context_from_row(r) for r in rows]

    def create_context_version(
        self,
        *,
        tenant_id: int,
        context_id: str,
        package: dict[str, Any],
        sources: list[dict[str, Any]] | None = None,
        commit_sha: str | None = None,
        scanner_version: str | None = None,
        notes: str | None = None,
        created_by: int | None = None,
        status: str = "DRAFT",
    ) -> ContextVersionRow:
        context = self.get_project_context(tenant_id=tenant_id, context_id=context_id)
        if context is None:
            raise ValueError("context_not_found")
        now = _iso(_utc_now())
        version_id = f"ctxv_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            max_row = conn.execute(
                "SELECT MAX(version_no) AS m FROM context_versions WHERE context_id = ?",
                (context_id,),
            ).fetchone()
            version_no = int(max_row["m"] or 0) + 1
            conn.execute(
                "INSERT INTO context_versions "
                "(id, context_id, tenant_id, project_id, version_no, status, commit_sha, "
                "scanner_version, package_json, sources_json, notes, created_by, "
                "confirmed_by, confirmed_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)",
                (
                    version_id,
                    context_id,
                    tenant_id,
                    context.project_id,
                    version_no,
                    status,
                    commit_sha,
                    scanner_version,
                    json.dumps(package, ensure_ascii=False),
                    json.dumps(sources or [], ensure_ascii=False),
                    notes,
                    created_by,
                    now,
                    now,
                ),
            )
            ctx_status = "confirmed" if status == "CONFIRMED" else "draft"
            current_id = version_id if status == "CONFIRMED" else context.current_version_id
            conn.execute(
                "UPDATE project_contexts SET status=?, current_version_id=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (ctx_status, current_id, now, context_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM context_versions WHERE id = ?", (version_id,)
            ).fetchone()
        return self._context_version_from_row(row)

    def get_context_version(
        self, *, tenant_id: int, version_id: str
    ) -> ContextVersionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM context_versions WHERE id = ? AND tenant_id = ?",
                (version_id, tenant_id),
            ).fetchone()
        return None if row is None else self._context_version_from_row(row)

    def list_context_versions(
        self, *, tenant_id: int, context_id: str, limit: int = 20
    ) -> list[ContextVersionRow]:
        limit = max(1, min(int(limit), 100))
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM context_versions WHERE tenant_id = ? AND context_id = ? "
                "ORDER BY version_no DESC LIMIT ?",
                (tenant_id, context_id, limit),
            ).fetchall()
        return [self._context_version_from_row(r) for r in rows]

    def update_context_version(
        self,
        *,
        tenant_id: int,
        version_id: str,
        package: dict[str, Any] | None = None,
        notes: str | None = None,
        commit_sha: str | None = None,
    ) -> ContextVersionRow | None:
        current = self.get_context_version(tenant_id=tenant_id, version_id=version_id)
        if current is None:
            return None
        if current.status != "DRAFT":
            raise ValueError("version_not_editable")
        now = _iso(_utc_now())
        new_package = current.package if package is None else package
        new_notes = current.notes if notes is None else notes
        new_sha = current.commit_sha if commit_sha is None else commit_sha
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE context_versions SET package_json=?, notes=?, commit_sha=?, "
                "updated_at=? WHERE id=? AND tenant_id=?",
                (
                    json.dumps(new_package, ensure_ascii=False),
                    new_notes,
                    new_sha,
                    now,
                    version_id,
                    tenant_id,
                ),
            )
            conn.execute(
                "UPDATE project_contexts SET updated_at=? WHERE id=? AND tenant_id=?",
                (now, current.context_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM context_versions WHERE id = ? AND tenant_id = ?",
                (version_id, tenant_id),
            ).fetchone()
        return None if row is None else self._context_version_from_row(row)

    def confirm_context_version(
        self,
        *,
        tenant_id: int,
        version_id: str,
        confirmed_by: int | None = None,
    ) -> ContextVersionRow | None:
        current = self.get_context_version(tenant_id=tenant_id, version_id=version_id)
        if current is None:
            return None
        if current.status not in {"DRAFT", "CONFIRMED"}:
            raise ValueError("version_not_confirmable")
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE context_versions SET status='SUPERSEDED', updated_at=? "
                "WHERE context_id=? AND tenant_id=? AND status='CONFIRMED' AND id != ?",
                (now, current.context_id, tenant_id, version_id),
            )
            conn.execute(
                "UPDATE context_versions SET status='CONFIRMED', confirmed_by=?, "
                "confirmed_at=?, updated_at=? WHERE id=? AND tenant_id=?",
                (confirmed_by, now, now, version_id, tenant_id),
            )
            conn.execute(
                "UPDATE project_contexts SET status='confirmed', current_version_id=?, "
                "updated_at=? WHERE id=? AND tenant_id=?",
                (version_id, now, current.context_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM context_versions WHERE id = ? AND tenant_id = ?",
                (version_id, tenant_id),
            ).fetchone()
        return None if row is None else self._context_version_from_row(row)

    def create_development_plan(
        self,
        *,
        tenant_id: int,
        project_id: int,
        title: str,
        goal: str | None = None,
        scope: str | None = None,
        tech_approach: str | None = None,
        requirement_id: str | None = None,
        context_version_id: str | None = None,
        estimated_cost_usd: float | None = None,
        tasks: list[dict[str, Any]] | None = None,
        created_by: int | None = None,
        auto_policy: bool = True,
    ) -> tuple[DevelopmentPlanRow, list[PlanTaskRow], DecisionRow | None]:
        from issue_fix_bot.platform.policy import evaluate_plan_risk

        if self.get_project(tenant_id=tenant_id, project_id=project_id) is None:
            raise ValueError("project_not_found")
        title_clean = title.strip()
        if not title_clean:
            raise ValueError("title_required")
        if requirement_id:
            req = self.get_requirement(
                tenant_id=tenant_id, requirement_id=requirement_id
            )
            if req is None:
                raise ValueError("requirement_not_found")
            if req.project_id != project_id:
                raise ValueError("requirement_project_mismatch")

        task_specs = tasks or []
        all_paths: list[str] = []
        for spec in task_specs:
            paths = spec.get("affected_paths") or []
            if isinstance(paths, list):
                all_paths.extend(str(p) for p in paths if p)

        if auto_policy:
            assessment = evaluate_plan_risk(
                title=title_clean,
                goal=goal,
                scope=scope,
                tech_approach=tech_approach,
                affected_paths=all_paths,
            )
            risk_level = assessment.risk_level
            risk_reason = assessment.reason
            risk_confidence = assessment.confidence
            policy_decision = assessment.policy_decision
            policy_evidence = assessment.evidence
        else:
            risk_level = "medium"
            risk_reason = None
            risk_confidence = None
            policy_decision = "REQUIRE_APPROVAL"
            policy_evidence = []

        if policy_decision == "DENY":
            status = "REJECTED"
        elif policy_decision == "REQUIRE_APPROVAL":
            status = "AWAITING_APPROVAL"
        elif policy_decision == "PAUSE":
            status = "AWAITING_APPROVAL"
        else:
            status = "READY"

        now = _iso(_utc_now())
        plan_id = f"plan_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO development_plans "
                "(id, tenant_id, project_id, requirement_id, context_version_id, title, "
                "goal, scope, tech_approach, risk_level, risk_reason, risk_confidence, "
                "policy_decision, policy_evidence_json, status, version_no, "
                "estimated_cost_usd, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    plan_id,
                    tenant_id,
                    project_id,
                    requirement_id,
                    context_version_id,
                    title_clean,
                    goal,
                    scope,
                    tech_approach,
                    risk_level,
                    risk_reason,
                    risk_confidence,
                    policy_decision,
                    json.dumps(policy_evidence, ensure_ascii=False),
                    status,
                    estimated_cost_usd,
                    created_by,
                    now,
                    now,
                ),
            )
            plan_tasks: list[PlanTaskRow] = []
            for idx, spec in enumerate(task_specs):
                task_title = str(spec.get("title") or "").strip()
                if not task_title:
                    continue
                task_id = f"ptask_{secrets.token_hex(6)}"
                depends = spec.get("depends_on") or []
                paths = spec.get("affected_paths") or []
                if not isinstance(depends, list):
                    depends = []
                if not isinstance(paths, list):
                    paths = []
                conn.execute(
                    "INSERT INTO plan_tasks "
                    "(id, plan_id, tenant_id, title, description, acceptance, "
                    "suggested_role, depends_on_json, affected_paths_json, sort_order, "
                    "status, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'TODO', ?, ?)",
                    (
                        task_id,
                        plan_id,
                        tenant_id,
                        task_title,
                        spec.get("description"),
                        spec.get("acceptance"),
                        spec.get("suggested_role"),
                        json.dumps([str(d) for d in depends], ensure_ascii=False),
                        json.dumps([str(p) for p in paths], ensure_ascii=False),
                        int(spec.get("sort_order") or idx),
                        now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM plan_tasks WHERE id = ?", (task_id,)
                ).fetchone()
                plan_tasks.append(self._plan_task_from_row(row))

            decision_row = None
            if status == "AWAITING_APPROVAL":
                decision_id = f"dec_{secrets.token_hex(8)}"
                summary = f"Approve plan '{title_clean}' ({risk_level})"
                conn.execute(
                    "INSERT INTO decisions "
                    "(id, tenant_id, project_id, plan_id, plan_version_no, status, "
                    "risk_level, action_summary, policy_decision, rationale, "
                    "decision_reason, decided_by, decided_at, expires_at, created_by, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 1, 'PENDING', ?, ?, ?, ?, NULL, NULL, NULL, "
                    "NULL, ?, ?, ?)",
                    (
                        decision_id,
                        tenant_id,
                        project_id,
                        plan_id,
                        risk_level,
                        summary,
                        policy_decision,
                        risk_reason,
                        created_by,
                        now,
                        now,
                    ),
                )
                decision_row = conn.execute(
                    "SELECT * FROM decisions WHERE id = ?", (decision_id,)
                ).fetchone()

            conn.commit()
            plan_row = conn.execute(
                "SELECT * FROM development_plans WHERE id = ?", (plan_id,)
            ).fetchone()

        plan = self._development_plan_from_row(plan_row)
        decision = (
            None if decision_row is None else self._decision_from_row(decision_row)
        )
        return plan, plan_tasks, decision

    def get_development_plan(
        self, *, tenant_id: int, plan_id: str
    ) -> DevelopmentPlanRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM development_plans WHERE id = ? AND tenant_id = ?",
                (plan_id, tenant_id),
            ).fetchone()
        return None if row is None else self._development_plan_from_row(row)

    def list_development_plans(
        self,
        tenant_id: int,
        *,
        project_id: int | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[DevelopmentPlanRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM development_plans WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._development_plan_from_row(r) for r in rows]

    def list_plan_tasks(
        self, *, tenant_id: int, plan_id: str
    ) -> list[PlanTaskRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM plan_tasks WHERE tenant_id = ? AND plan_id = ? "
                "ORDER BY sort_order, created_at",
                (tenant_id, plan_id),
            ).fetchall()
        return [self._plan_task_from_row(r) for r in rows]

    def list_decisions(
        self,
        tenant_id: int,
        *,
        status: str | None = None,
        plan_id: str | None = None,
        limit: int = 50,
    ) -> list[DecisionRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM decisions WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if plan_id:
            sql += " AND plan_id = ?"
            params.append(plan_id)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._decision_from_row(r) for r in rows]

    def get_decision(
        self, *, tenant_id: int, decision_id: str
    ) -> DecisionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM decisions WHERE id = ? AND tenant_id = ?",
                (decision_id, tenant_id),
            ).fetchone()
        return None if row is None else self._decision_from_row(row)

    def resolve_decision(
        self,
        *,
        tenant_id: int,
        decision_id: str,
        outcome: str,
        decided_by: int | None = None,
        decision_reason: str | None = None,
    ) -> tuple[DecisionRow, DevelopmentPlanRow]:
        if outcome not in {"APPROVED", "REJECTED", "CHANGES_REQUESTED", "CANCELLED"}:
            raise ValueError("invalid_decision_outcome")
        decision = self.get_decision(tenant_id=tenant_id, decision_id=decision_id)
        if decision is None:
            raise ValueError("decision_not_found")
        if decision.status != "PENDING":
            raise ValueError("decision_not_pending")
        plan = self.get_development_plan(tenant_id=tenant_id, plan_id=decision.plan_id)
        if plan is None:
            raise ValueError("plan_not_found")
        if plan.version_no != decision.plan_version_no:
            raise ValueError("decision_stale_plan_version")

        if outcome == "APPROVED":
            plan_status = "APPROVED"
        elif outcome == "REJECTED":
            plan_status = "REJECTED"
        elif outcome == "CHANGES_REQUESTED":
            plan_status = "CHANGES_REQUESTED"
        else:
            plan_status = "CANCELLED"

        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE decisions SET status=?, decision_reason=?, decided_by=?, "
                "decided_at=?, updated_at=? WHERE id=? AND tenant_id=?",
                (
                    outcome,
                    decision_reason,
                    decided_by,
                    now,
                    now,
                    decision_id,
                    tenant_id,
                ),
            )
            conn.execute(
                "UPDATE development_plans SET status=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (plan_status, now, plan.id, tenant_id),
            )
            conn.commit()
            d_row = conn.execute(
                "SELECT * FROM decisions WHERE id = ?", (decision_id,)
            ).fetchone()
            p_row = conn.execute(
                "SELECT * FROM development_plans WHERE id = ?", (plan.id,)
            ).fetchone()
        return self._decision_from_row(d_row), self._development_plan_from_row(p_row)

    def ensure_builtin_agent_templates(self, tenant_id: int) -> list[AgentTemplateRow]:
        from issue_fix_bot.platform.agent_registry import BUILTIN_AGENT_TEMPLATES

        for spec in BUILTIN_AGENT_TEMPLATES:
            existing = self.get_agent_template_by_slug(
                tenant_id=tenant_id, slug=spec["slug"]
            )
            if existing is not None:
                continue
            self.create_agent_template(
                tenant_id=tenant_id,
                slug=spec["slug"],
                name=spec["name"],
                role=spec["role"],
                description=spec.get("description"),
                builtin=True,
                prompt=spec.get("prompt"),
                capabilities=list(spec.get("capabilities") or []),
                tools=list(spec.get("tools") or []),
                max_steps=spec.get("max_steps"),
                timeout_seconds=spec.get("timeout_seconds"),
            )
        return self.list_agent_templates(tenant_id)

    def create_agent_template(
        self,
        *,
        tenant_id: int,
        slug: str,
        name: str,
        role: str,
        description: str | None = None,
        builtin: bool = False,
        prompt: str | None = None,
        model: str | None = None,
        capabilities: list[str] | None = None,
        tools: list[str] | None = None,
        max_steps: int | None = None,
        timeout_seconds: int | None = None,
        cost_limit: float | None = None,
        created_by: int | None = None,
    ) -> tuple[AgentTemplateRow, AgentTemplateVersionRow]:
        slug_clean = slug.strip().lower().replace(" ", "-")
        name_clean = name.strip()
        role_clean = role.strip().lower()
        if not slug_clean or not name_clean or not role_clean:
            raise ValueError("invalid_template")
        now = _iso(_utc_now())
        template_id = f"agt_{secrets.token_hex(8)}"
        version_id = f"agtv_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO agent_templates "
                "(id, tenant_id, slug, name, description, role, enabled, builtin, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    template_id,
                    tenant_id,
                    slug_clean,
                    name_clean,
                    description,
                    role_clean,
                    1 if builtin else 0,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO agent_template_versions "
                "(id, template_id, tenant_id, version_no, status, prompt, model, "
                "capabilities_json, tools_json, max_steps, timeout_seconds, cost_limit, "
                "created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, 1, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    version_id,
                    template_id,
                    tenant_id,
                    prompt,
                    model,
                    json.dumps(capabilities or [], ensure_ascii=False),
                    json.dumps(tools or [], ensure_ascii=False),
                    max_steps,
                    timeout_seconds,
                    cost_limit,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            t_row = conn.execute(
                "SELECT * FROM agent_templates WHERE id = ?", (template_id,)
            ).fetchone()
            v_row = conn.execute(
                "SELECT * FROM agent_template_versions WHERE id = ?", (version_id,)
            ).fetchone()
        return self._agent_template_from_row(t_row), self._agent_template_version_from_row(
            v_row
        )

    def get_agent_template(
        self, *, tenant_id: int, template_id: str
    ) -> AgentTemplateRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_templates WHERE id = ? AND tenant_id = ?",
                (template_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_template_from_row(row)

    def get_agent_template_by_slug(
        self, *, tenant_id: int, slug: str
    ) -> AgentTemplateRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_templates WHERE tenant_id = ? AND slug = ?",
                (tenant_id, slug),
            ).fetchone()
        return None if row is None else self._agent_template_from_row(row)

    def list_agent_templates(
        self, tenant_id: int, *, include_disabled: bool = False
    ) -> list[AgentTemplateRow]:
        sql = "SELECT * FROM agent_templates WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if not include_disabled:
            sql += " AND enabled = 1"
        sql += " ORDER BY builtin DESC, name"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._agent_template_from_row(r) for r in rows]

    def list_agent_template_versions(
        self, *, tenant_id: int, template_id: str
    ) -> list[AgentTemplateVersionRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_template_versions WHERE tenant_id = ? "
                "AND template_id = ? ORDER BY version_no DESC",
                (tenant_id, template_id),
            ).fetchall()
        return [self._agent_template_version_from_row(r) for r in rows]

    def get_agent_template_version(
        self, *, tenant_id: int, version_id: str
    ) -> AgentTemplateVersionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_template_versions WHERE id = ? AND tenant_id = ?",
                (version_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_template_version_from_row(row)

    def latest_active_template_version(
        self, *, tenant_id: int, template_id: str
    ) -> AgentTemplateVersionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_template_versions WHERE tenant_id = ? "
                "AND template_id = ? AND status = 'ACTIVE' "
                "ORDER BY version_no DESC LIMIT 1",
                (tenant_id, template_id),
            ).fetchone()
        return None if row is None else self._agent_template_version_from_row(row)

    def create_agent_instance(
        self,
        *,
        tenant_id: int,
        template_id: str,
        name: str,
        template_version_id: str | None = None,
        project_id: int | None = None,
        plan_id: str | None = None,
        plan_task_id: str | None = None,
        prompt_override: str | None = None,
        model_override: str | None = None,
        created_by: int | None = None,
    ) -> AgentInstanceRow:
        template = self.get_agent_template(tenant_id=tenant_id, template_id=template_id)
        if template is None or not template.enabled:
            raise ValueError("template_not_found")
        if template_version_id:
            version = self.get_agent_template_version(
                tenant_id=tenant_id, version_id=template_version_id
            )
            if version is None or version.template_id != template_id:
                raise ValueError("template_version_not_found")
        else:
            version = self.latest_active_template_version(
                tenant_id=tenant_id, template_id=template_id
            )
            if version is None:
                raise ValueError("template_version_not_found")
        if project_id is not None and self.get_project(
            tenant_id=tenant_id, project_id=project_id
        ) is None:
            raise ValueError("project_not_found")
        name_clean = name.strip() or f"{template.name} instance"
        now = _iso(_utc_now())
        instance_id = f"agi_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO agent_instances "
                "(id, tenant_id, project_id, plan_id, plan_task_id, template_id, "
                "template_version_id, name, status, prompt_override, model_override, "
                "created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CREATED', ?, ?, ?, ?, ?)",
                (
                    instance_id,
                    tenant_id,
                    project_id,
                    plan_id,
                    plan_task_id,
                    template_id,
                    version.id,
                    name_clean,
                    prompt_override,
                    model_override,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_instances WHERE id = ?", (instance_id,)
            ).fetchone()
        return self._agent_instance_from_row(row)

    def get_agent_instance(
        self, *, tenant_id: int, instance_id: str
    ) -> AgentInstanceRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_instances WHERE id = ? AND tenant_id = ?",
                (instance_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_instance_from_row(row)

    def list_agent_instances(
        self,
        tenant_id: int,
        *,
        template_id: str | None = None,
        limit: int = 50,
    ) -> list[AgentInstanceRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM agent_instances WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if template_id:
            sql += " AND template_id = ?"
            params.append(template_id)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._agent_instance_from_row(r) for r in rows]

    def update_agent_instance_status(
        self,
        *,
        tenant_id: int,
        instance_id: str,
        status: str,
    ) -> AgentInstanceRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE agent_instances SET status=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (status, now, instance_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_instances WHERE id = ? AND tenant_id = ?",
                (instance_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_instance_from_row(row)

    def create_agent_execution(
        self,
        *,
        tenant_id: int,
        agent_instance_id: str,
        orchestration_run_id: str | None = None,
        assignment_id: str | None = None,
        platform_task_id: str | None = None,
        queue_job_id: str | None = None,
        repository: str | None = None,
        mode: str | None = None,
        status: str = "QUEUED",
        adapter: str = "issue_fix_bot.cli",
        error: str | None = None,
        created_by: int | None = None,
    ) -> AgentExecutionRow:
        now = _iso(_utc_now())
        execution_id = f"aex_{secrets.token_hex(8)}"
        started_at = now if status in {"QUEUED", "RUNNING"} else None
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO agent_executions "
                "(id, tenant_id, agent_instance_id, orchestration_run_id, assignment_id, "
                "platform_task_id, queue_job_id, repository, mode, status, adapter, error, "
                "created_by, started_at, finished_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                (
                    execution_id,
                    tenant_id,
                    agent_instance_id,
                    orchestration_run_id,
                    assignment_id,
                    platform_task_id,
                    queue_job_id,
                    repository,
                    mode,
                    status,
                    adapter,
                    error,
                    created_by,
                    started_at,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_executions WHERE id = ?", (execution_id,)
            ).fetchone()
        return self._agent_execution_from_row(row)

    def get_agent_execution(
        self, *, tenant_id: int, execution_id: str
    ) -> AgentExecutionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_executions WHERE id = ? AND tenant_id = ?",
                (execution_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_execution_from_row(row)

    def list_agent_executions(
        self,
        tenant_id: int,
        *,
        agent_instance_id: str | None = None,
        orchestration_run_id: str | None = None,
        template_id: str | None = None,
        limit: int = 50,
    ) -> list[AgentExecutionRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM agent_executions WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if agent_instance_id:
            sql += " AND agent_instance_id = ?"
            params.append(agent_instance_id)
        if orchestration_run_id:
            sql += " AND orchestration_run_id = ?"
            params.append(orchestration_run_id)
        if template_id:
            sql += (
                " AND agent_instance_id IN ("
                "SELECT id FROM agent_instances WHERE tenant_id = ? AND template_id = ?"
                ")"
            )
            params.extend([tenant_id, template_id])
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._agent_execution_from_row(r) for r in rows]

    def update_agent_execution_status(
        self,
        *,
        tenant_id: int,
        execution_id: str,
        status: str,
        error: str | None = None,
    ) -> AgentExecutionRow | None:
        now = _iso(_utc_now())
        finished = status in {"SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"}
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE agent_executions SET status=?, error=COALESCE(?, error), "
                "finished_at=CASE WHEN ? THEN ? ELSE finished_at END, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (status, error, 1 if finished else 0, now, now, execution_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_executions WHERE id = ? AND tenant_id = ?",
                (execution_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_execution_from_row(row)

    def create_sandbox_instance(
        self,
        *,
        tenant_id: int,
        mode: str = "local",
        status: str = "ALLOCATED",
        agent_execution_id: str | None = None,
        platform_task_id: str | None = None,
        lease_id: str | None = None,
        repository: str | None = None,
        workspace_path: str | None = None,
        image: str | None = None,
        hardening: dict[str, Any] | None = None,
        error: str | None = None,
        created_by: int | None = None,
    ) -> SandboxInstanceRow:
        now = _iso(_utc_now())
        sandbox_id = f"sbx_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO sandbox_instances "
                "(id, tenant_id, agent_execution_id, platform_task_id, lease_id, mode, "
                "status, repository, workspace_path, image, hardening_json, error, "
                "created_by, started_at, released_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                (
                    sandbox_id,
                    tenant_id,
                    agent_execution_id,
                    platform_task_id,
                    lease_id,
                    mode,
                    status,
                    repository,
                    workspace_path,
                    image,
                    json.dumps(hardening or {}, ensure_ascii=False),
                    error,
                    created_by,
                    now,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM sandbox_instances WHERE id = ?", (sandbox_id,)
            ).fetchone()
        return self._sandbox_instance_from_row(row)

    def get_sandbox_instance(
        self, *, tenant_id: int, sandbox_id: str
    ) -> SandboxInstanceRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sandbox_instances WHERE id = ? AND tenant_id = ?",
                (sandbox_id, tenant_id),
            ).fetchone()
        return None if row is None else self._sandbox_instance_from_row(row)

    def list_sandbox_instances(
        self,
        tenant_id: int,
        *,
        status: str | None = None,
        agent_execution_id: str | None = None,
        limit: int = 50,
    ) -> list[SandboxInstanceRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM sandbox_instances WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if agent_execution_id:
            sql += " AND agent_execution_id = ?"
            params.append(agent_execution_id)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._sandbox_instance_from_row(r) for r in rows]

    def update_sandbox_instance_status(
        self,
        *,
        tenant_id: int,
        sandbox_id: str,
        status: str,
        error: str | None = None,
    ) -> SandboxInstanceRow | None:
        now = _iso(_utc_now())
        released = status in {"RELEASED", "EXPIRED", "FAILED", "DESTROYED"}
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE sandbox_instances SET status=?, error=COALESCE(?, error), "
                "released_at=CASE WHEN ? THEN ? ELSE released_at END, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (status, error, 1 if released else 0, now, now, sandbox_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM sandbox_instances WHERE id = ? AND tenant_id = ?",
                (sandbox_id, tenant_id),
            ).fetchone()
        return None if row is None else self._sandbox_instance_from_row(row)

    def update_sandbox_instance(
        self,
        *,
        tenant_id: int,
        sandbox_id: str,
        status: str | None = None,
        image: str | None = None,
        workspace_path: str | None = None,
        hardening: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> SandboxInstanceRow | None:
        now = _iso(_utc_now())
        fields: list[str] = ["updated_at=?"]
        params: list[Any] = [now]
        if status is not None:
            fields.append("status=?")
            params.append(status)
            if status in {"RELEASED", "EXPIRED", "FAILED", "DESTROYED"}:
                fields.append("released_at=?")
                params.append(now)
        if image is not None:
            fields.append("image=?")
            params.append(image)
        if workspace_path is not None:
            fields.append("workspace_path=?")
            params.append(workspace_path)
        if hardening is not None:
            fields.append("hardening_json=?")
            params.append(json.dumps(hardening, ensure_ascii=False))
        if error is not None:
            fields.append("error=?")
            params.append(error)
        params.extend([sandbox_id, tenant_id])
        with self.db.connect() as conn:
            conn.execute(
                f"UPDATE sandbox_instances SET {', '.join(fields)} "
                "WHERE id=? AND tenant_id=?",
                params,
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM sandbox_instances WHERE id = ? AND tenant_id = ?",
                (sandbox_id, tenant_id),
            ).fetchone()
        return None if row is None else self._sandbox_instance_from_row(row)

    def create_integration_run(
        self,
        *,
        tenant_id: int,
        project_id: int | None = None,
        orchestration_run_id: str | None = None,
        plan_id: str | None = None,
        repository: str | None = None,
        base_sha: str | None = None,
        created_by: int | None = None,
    ) -> IntegrationRunRow:
        if orchestration_run_id:
            run = self.get_orchestration_run(
                tenant_id=tenant_id, run_id=orchestration_run_id
            )
            if run is None:
                raise ValueError("orchestration_not_found")
            project_id = project_id or run.project_id
            plan_id = plan_id or run.plan_id
        if project_id is not None and self.get_project(
            tenant_id=tenant_id, project_id=project_id
        ) is None:
            raise ValueError("project_not_found")
        now = _iso(_utc_now())
        run_id = f"int_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO integration_runs "
                "(id, tenant_id, project_id, orchestration_run_id, plan_id, repository, "
                "status, base_sha, result_summary, error, created_by, started_at, "
                "finished_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'CREATED', ?, NULL, NULL, ?, NULL, NULL, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    project_id,
                    orchestration_run_id,
                    plan_id,
                    repository,
                    base_sha,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM integration_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._integration_run_from_row(row)

    def get_integration_run(
        self, *, tenant_id: int, run_id: str
    ) -> IntegrationRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM integration_runs WHERE id = ? AND tenant_id = ?",
                (run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._integration_run_from_row(row)

    def list_integration_runs(
        self,
        tenant_id: int,
        *,
        orchestration_run_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[IntegrationRunRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM integration_runs WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if orchestration_run_id:
            sql += " AND orchestration_run_id = ?"
            params.append(orchestration_run_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._integration_run_from_row(r) for r in rows]

    def transition_integration_run(
        self,
        *,
        tenant_id: int,
        run_id: str,
        action: str,
        result_summary: str | None = None,
        error: str | None = None,
    ) -> IntegrationRunRow:
        run = self.get_integration_run(tenant_id=tenant_id, run_id=run_id)
        if run is None:
            raise ValueError("integration_not_found")
        action = action.strip().lower()
        now = _iso(_utc_now())
        started_at = run.started_at
        finished_at = run.finished_at
        new_status = run.status
        if action == "start":
            if run.status not in {"CREATED", "FAILED"}:
                raise ValueError("invalid_integration_transition")
            new_status = "RUNNING"
            started_at = started_at or now
            finished_at = None
        elif action == "complete":
            if run.status not in {"RUNNING", "CREATED"}:
                raise ValueError("invalid_integration_transition")
            new_status = "SUCCEEDED"
            finished_at = now
        elif action == "fail":
            if run.status not in {"RUNNING", "CREATED"}:
                raise ValueError("invalid_integration_transition")
            new_status = "FAILED"
            finished_at = now
        elif action == "cancel":
            if run.status in {"SUCCEEDED", "CANCELLED"}:
                raise ValueError("invalid_integration_transition")
            new_status = "CANCELLED"
            finished_at = now
        else:
            raise ValueError("invalid_integration_action")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE integration_runs SET status=?, started_at=?, finished_at=?, "
                "result_summary=COALESCE(?, result_summary), error=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    new_status,
                    started_at,
                    finished_at,
                    result_summary,
                    error if action == "fail" else None,
                    now,
                    run_id,
                    tenant_id,
                ),
            )
            conn.commit()
        updated = self.get_integration_run(tenant_id=tenant_id, run_id=run_id)
        assert updated is not None
        return updated

    def add_integration_patch(
        self,
        *,
        tenant_id: int,
        integration_run_id: str,
        agent_execution_id: str | None = None,
        platform_task_id: str | None = None,
        role: str | None = None,
        patch_ref: str | None = None,
        status: str = "PENDING",
        conflict_paths: list[str] | None = None,
        notes: str | None = None,
        attempt_id: str | None = None,
        attempt_generation: int | None = None,
    ) -> IntegrationPatchRow:
        run = self.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
        if run is None:
            raise ValueError("integration_not_found")
        now = _iso(_utc_now())
        patch_id = f"inp_{secrets.token_hex(6)}"
        with self.db.connect() as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(integration_patches)")}
            if "attempt_id" in cols:
                conn.execute(
                    "INSERT INTO integration_patches "
                    "(id, integration_run_id, tenant_id, agent_execution_id, platform_task_id, "
                    "role, patch_ref, status, conflict_paths_json, notes, "
                    "attempt_id, attempt_generation, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        patch_id,
                        integration_run_id,
                        tenant_id,
                        agent_execution_id,
                        platform_task_id,
                        role,
                        patch_ref,
                        status,
                        json.dumps(conflict_paths or [], ensure_ascii=False),
                        notes,
                        attempt_id,
                        attempt_generation,
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO integration_patches "
                    "(id, integration_run_id, tenant_id, agent_execution_id, platform_task_id, "
                    "role, patch_ref, status, conflict_paths_json, notes, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        patch_id,
                        integration_run_id,
                        tenant_id,
                        agent_execution_id,
                        platform_task_id,
                        role,
                        patch_ref,
                        status,
                        json.dumps(conflict_paths or [], ensure_ascii=False),
                        notes,
                        now,
                        now,
                    ),
                )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM integration_patches WHERE id = ?", (patch_id,)
            ).fetchone()
        return self._integration_patch_from_row(row)

    def list_integration_patches(
        self, *, tenant_id: int, integration_run_id: str
    ) -> list[IntegrationPatchRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM integration_patches WHERE tenant_id = ? "
                "AND integration_run_id = ? ORDER BY created_at ASC",
                (tenant_id, integration_run_id),
            ).fetchall()
        return [self._integration_patch_from_row(r) for r in rows]

    def update_integration_patch_status(
        self,
        *,
        tenant_id: int,
        patch_id: str,
        status: str,
        conflict_paths: list[str] | None = None,
        notes: str | None = None,
        apply_mode: str | None = None,
        content_sha256: str | None = None,
        validation_status: str | None = None,
        base_sha: str | None = None,
        file_changes: list[str] | None = None,
        expected_status: str | None = None,
    ) -> IntegrationPatchRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            sql = (
                "UPDATE integration_patches SET status=?, "
                "conflict_paths_json=COALESCE(?, conflict_paths_json), "
                "notes=COALESCE(?, notes), "
                "apply_mode=COALESCE(?, apply_mode), "
                "content_sha256=COALESCE(?, content_sha256), "
                "validation_status=COALESCE(?, validation_status), "
                "base_sha=COALESCE(?, base_sha), "
                "file_changes_json=COALESCE(?, file_changes_json), "
                "updated_at=? "
                "WHERE id=? AND tenant_id=?"
            )
            params: list[Any] = [
                status,
                json.dumps(conflict_paths, ensure_ascii=False)
                if conflict_paths is not None
                else None,
                notes,
                apply_mode,
                content_sha256,
                validation_status,
                base_sha,
                json.dumps(file_changes, ensure_ascii=False)
                if file_changes is not None
                else None,
                now,
                patch_id,
                tenant_id,
            ]
            if expected_status is not None:
                sql += " AND status=?"
                params.append(expected_status)
            cur = conn.execute(sql, params)
            conn.commit()
            if cur.rowcount == 0 and expected_status is not None:
                return None
            row = conn.execute(
                "SELECT * FROM integration_patches WHERE id = ? AND tenant_id = ?",
                (patch_id, tenant_id),
            ).fetchone()
        return None if row is None else self._integration_patch_from_row(row)

    def create_delivery_record(
        self,
        *,
        tenant_id: int,
        integration_run_id: str | None = None,
        orchestration_run_id: str | None = None,
        repository: str | None = None,
        status: str = "DRAFT_READY",
        delivery_kind: str = "draft_pr",
        branch: str | None = None,
        pull_request_url: str | None = None,
        summary: str | None = None,
        detail: dict[str, Any] | None = None,
        created_by: int | None = None,
    ) -> DeliveryRecordRow:
        now = _iso(_utc_now())
        delivery_id = f"del_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO delivery_records "
                "(id, tenant_id, integration_run_id, orchestration_run_id, repository, "
                "status, delivery_kind, branch, pull_request_url, summary, detail_json, "
                "created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    delivery_id,
                    tenant_id,
                    integration_run_id,
                    orchestration_run_id,
                    repository,
                    status,
                    delivery_kind,
                    branch,
                    pull_request_url,
                    summary,
                    json.dumps(detail or {}, ensure_ascii=False),
                    created_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM delivery_records WHERE id = ?", (delivery_id,)
            ).fetchone()
        return self._delivery_record_from_row(row)

    def get_delivery_record(
        self, *, tenant_id: int, delivery_id: str
    ) -> DeliveryRecordRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM delivery_records WHERE id = ? AND tenant_id = ?",
                (delivery_id, tenant_id),
            ).fetchone()
        return None if row is None else self._delivery_record_from_row(row)

    def list_delivery_records(
        self,
        tenant_id: int,
        *,
        integration_run_id: str | None = None,
        limit: int = 50,
    ) -> list[DeliveryRecordRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM delivery_records WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if integration_run_id:
            sql += " AND integration_run_id = ?"
            params.append(integration_run_id)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._delivery_record_from_row(r) for r in rows]

    def update_delivery_record(
        self,
        *,
        tenant_id: int,
        delivery_id: str,
        status: str | None = None,
        branch: str | None = None,
        pull_request_url: str | None = None,
        summary: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> DeliveryRecordRow | None:
        existing = self.get_delivery_record(
            tenant_id=tenant_id, delivery_id=delivery_id
        )
        if existing is None:
            return None
        now = _iso(_utc_now())
        next_status = existing.status if status is None else status
        next_branch = existing.branch if branch is None else branch
        next_url = (
            existing.pull_request_url
            if pull_request_url is None
            else pull_request_url
        )
        next_summary = existing.summary if summary is None else summary
        next_detail = existing.detail if detail is None else detail
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE delivery_records SET status=?, branch=?, pull_request_url=?, "
                "summary=?, detail_json=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    next_status,
                    next_branch,
                    next_url,
                    next_summary,
                    json.dumps(next_detail or {}, ensure_ascii=False),
                    now,
                    delivery_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM delivery_records WHERE id = ? AND tenant_id = ?",
                (delivery_id, tenant_id),
            ).fetchone()
        return None if row is None else self._delivery_record_from_row(row)

    def create_quality_run(
        self,
        *,
        tenant_id: int,
        integration_run_id: str,
        status: str = "PENDING",
        command: str | None = None,
        returncode: int | None = None,
        output: str | None = None,
        detail: dict[str, Any] | None = None,
        created_by: int | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> QualityRunRow:
        now = _iso(_utc_now())
        run_id = f"qlt_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO quality_runs "
                "(id, tenant_id, integration_run_id, status, command, returncode, "
                "output, detail_json, created_by, started_at, finished_at, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    integration_run_id,
                    status,
                    command,
                    returncode,
                    output,
                    json.dumps(detail or {}, ensure_ascii=False),
                    created_by,
                    started_at,
                    finished_at,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM quality_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._quality_run_from_row(row)

    def get_quality_run(
        self, *, tenant_id: int, quality_run_id: str
    ) -> QualityRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM quality_runs WHERE id = ? AND tenant_id = ?",
                (quality_run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._quality_run_from_row(row)

    def list_quality_runs(
        self,
        tenant_id: int,
        *,
        integration_run_id: str | None = None,
        limit: int = 50,
    ) -> list[QualityRunRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM quality_runs WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if integration_run_id:
            sql += " AND integration_run_id = ?"
            params.append(integration_run_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._quality_run_from_row(r) for r in rows]

    def latest_quality_run(
        self, *, tenant_id: int, integration_run_id: str
    ) -> QualityRunRow | None:
        runs = self.list_quality_runs(
            tenant_id, integration_run_id=integration_run_id, limit=1
        )
        return runs[0] if runs else None

    def update_quality_run(
        self,
        *,
        tenant_id: int,
        quality_run_id: str,
        status: str | None = None,
        command: str | None = None,
        returncode: int | None = None,
        output: str | None = None,
        detail: dict[str, Any] | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> QualityRunRow | None:
        existing = self.get_quality_run(
            tenant_id=tenant_id, quality_run_id=quality_run_id
        )
        if existing is None:
            return None
        now = _iso(_utc_now())
        next_status = existing.status if status is None else status
        next_command = existing.command if command is None else command
        next_rc = existing.returncode if returncode is None else returncode
        next_output = existing.output if output is None else output
        next_detail = existing.detail if detail is None else detail
        next_started = existing.started_at if started_at is None else started_at
        next_finished = existing.finished_at if finished_at is None else finished_at
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE quality_runs SET status=?, command=?, returncode=?, output=?, "
                "detail_json=?, started_at=?, finished_at=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    next_status,
                    next_command,
                    next_rc,
                    next_output,
                    json.dumps(next_detail or {}, ensure_ascii=False),
                    next_started,
                    next_finished,
                    now,
                    quality_run_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM quality_runs WHERE id = ? AND tenant_id = ?",
                (quality_run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._quality_run_from_row(row)

    def create_workflow_definition(
        self,
        *,
        tenant_id: int,
        name: str,
        slug: str,
        schema: dict[str, Any],
        description: str | None = None,
        created_by: int | None = None,
    ) -> tuple[WorkflowDefinitionRow, WorkflowVersionRow]:
        now = _iso(_utc_now())
        definition_id = f"wfd_{secrets.token_hex(8)}"
        version_id = f"wfv_{secrets.token_hex(8)}"
        slug_clean = (slug or "").strip() or definition_id
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO workflow_definitions "
                "(id, tenant_id, slug, name, description, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    definition_id,
                    tenant_id,
                    slug_clean,
                    name,
                    description,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO workflow_versions "
                "(id, definition_id, tenant_id, version_no, schema_json, created_by, created_at) "
                "VALUES (?, ?, ?, 1, ?, ?, ?)",
                (
                    version_id,
                    definition_id,
                    tenant_id,
                    json.dumps(schema or {}, ensure_ascii=False),
                    created_by,
                    now,
                ),
            )
            conn.commit()
            drow = conn.execute(
                "SELECT * FROM workflow_definitions WHERE id = ?", (definition_id,)
            ).fetchone()
            vrow = conn.execute(
                "SELECT * FROM workflow_versions WHERE id = ?", (version_id,)
            ).fetchone()
        return self._workflow_definition_from_row(drow), self._workflow_version_from_row(
            vrow
        )

    def get_workflow_version(
        self, *, tenant_id: int, version_id: str
    ) -> WorkflowVersionRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_versions WHERE id = ? AND tenant_id = ?",
                (version_id, tenant_id),
            ).fetchone()
        return None if row is None else self._workflow_version_from_row(row)

    def create_workflow_run(
        self,
        *,
        tenant_id: int,
        definition_id: str,
        version_id: str,
        schema: dict[str, Any],
        orchestration_run_id: str | None = None,
        created_by: int | None = None,
    ) -> tuple[WorkflowRunRow, list[WorkflowStepRow]]:
        now = _iso(_utc_now())
        run_id = f"wfr_{secrets.token_hex(8)}"
        nodes = schema.get("nodes") if isinstance(schema, dict) else None
        if not isinstance(nodes, list):
            nodes = []
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO workflow_runs "
                "(id, tenant_id, definition_id, version_id, orchestration_run_id, status, "
                "current_step_id, error, detail_json, created_by, started_at, finished_at, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'CREATED', NULL, NULL, ?, ?, NULL, NULL, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    definition_id,
                    version_id,
                    orchestration_run_id,
                    json.dumps({"schema_nodes": len(nodes)}, ensure_ascii=False),
                    created_by,
                    now,
                    now,
                ),
            )
            for index, node in enumerate(nodes):
                if not isinstance(node, dict):
                    continue
                step_id = f"wfs_{secrets.token_hex(8)}"
                conn.execute(
                    "INSERT INTO workflow_steps "
                    "(id, run_id, tenant_id, node_id, kind, sort_order, status, "
                    "assignment_id, agent_instance_id, detail_json, error, "
                    "started_at, finished_at, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, NULL, NULL, NULL, ?, ?)",
                    (
                        step_id,
                        run_id,
                        tenant_id,
                        str(node.get("id") or f"node_{index}"),
                        str(node.get("kind") or "agent"),
                        index,
                        node.get("assignment_id"),
                        node.get("agent_instance_id"),
                        json.dumps(
                            {
                                "label": node.get("label"),
                                "role": node.get("role"),
                            },
                            ensure_ascii=False,
                        ),
                        now,
                        now,
                    ),
                )
            conn.commit()
            run_row = conn.execute(
                "SELECT * FROM workflow_runs WHERE id = ?", (run_id,)
            ).fetchone()
            step_rows = conn.execute(
                "SELECT * FROM workflow_steps WHERE run_id = ? ORDER BY sort_order",
                (run_id,),
            ).fetchall()
        return self._workflow_run_from_row(run_row), [
            self._workflow_step_from_row(r) for r in step_rows
        ]

    def get_workflow_run(
        self, *, tenant_id: int, run_id: str
    ) -> WorkflowRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_runs WHERE id = ? AND tenant_id = ?",
                (run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._workflow_run_from_row(row)

    def list_workflow_runs(
        self,
        tenant_id: int,
        *,
        orchestration_run_id: str | None = None,
        limit: int = 50,
    ) -> list[WorkflowRunRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM workflow_runs WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if orchestration_run_id:
            sql += " AND orchestration_run_id = ?"
            params.append(orchestration_run_id)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._workflow_run_from_row(r) for r in rows]

    def update_workflow_run(
        self,
        *,
        tenant_id: int,
        run_id: str,
        status: str | None = None,
        current_step_id: str | None = None,
        error: str | None = None,
        detail: dict[str, Any] | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> WorkflowRunRow | None:
        existing = self.get_workflow_run(tenant_id=tenant_id, run_id=run_id)
        if existing is None:
            return None
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE workflow_runs SET status=?, current_step_id=?, error=?, "
                "detail_json=?, started_at=?, finished_at=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    existing.status if status is None else status,
                    existing.current_step_id
                    if current_step_id is None
                    else current_step_id,
                    existing.error if error is None else error,
                    json.dumps(
                        existing.detail if detail is None else detail,
                        ensure_ascii=False,
                    ),
                    existing.started_at if started_at is None else started_at,
                    existing.finished_at if finished_at is None else finished_at,
                    now,
                    run_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM workflow_runs WHERE id = ? AND tenant_id = ?",
                (run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._workflow_run_from_row(row)

    def list_workflow_steps(
        self, *, tenant_id: int, run_id: str
    ) -> list[WorkflowStepRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_steps WHERE tenant_id = ? AND run_id = ? "
                "ORDER BY sort_order",
                (tenant_id, run_id),
            ).fetchall()
        return [self._workflow_step_from_row(r) for r in rows]

    def update_workflow_step(
        self,
        *,
        tenant_id: int,
        step_id: str,
        status: str | None = None,
        error: str | None = None,
        detail: dict[str, Any] | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> WorkflowStepRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_steps WHERE id = ? AND tenant_id = ?",
                (step_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            existing = self._workflow_step_from_row(row)
            now = _iso(_utc_now())
            conn.execute(
                "UPDATE workflow_steps SET status=?, error=?, detail_json=?, "
                "started_at=?, finished_at=?, updated_at=? WHERE id=? AND tenant_id=?",
                (
                    existing.status if status is None else status,
                    existing.error if error is None else error,
                    json.dumps(
                        existing.detail if detail is None else detail,
                        ensure_ascii=False,
                    ),
                    existing.started_at if started_at is None else started_at,
                    existing.finished_at if finished_at is None else finished_at,
                    now,
                    step_id,
                    tenant_id,
                ),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM workflow_steps WHERE id = ? AND tenant_id = ?",
                (step_id, tenant_id),
            ).fetchone()
        return None if updated is None else self._workflow_step_from_row(updated)

    def cancel_pending_workflow_steps(
        self, *, tenant_id: int, run_id: str
    ) -> int:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE workflow_steps SET status='CANCELLED', updated_at=?, "
                "finished_at=COALESCE(finished_at, ?) "
                "WHERE tenant_id=? AND run_id=? AND status IN "
                "('PENDING', 'RUNNING', 'WAITING_APPROVAL')",
                (now, now, tenant_id, run_id),
            )
            conn.commit()
            return int(cur.rowcount or 0)


    def create_skill(
        self,
        *,
        tenant_id: int,
        slug: str,
        name: str,
        content: str,
        description: str | None = None,
        source: str = "manual",
        source_ref: str | None = None,
        builtin: bool = False,
        publish: bool = False,
        created_by: int | None = None,
    ) -> tuple[SkillRow, SkillVersionRow]:
        from issue_fix_bot.platform.skill_manager import (
            checksum_content,
            parse_skill_document,
            scan_skill_content,
        )

        slug_clean = slug.strip().lower().replace(" ", "-")
        name_clean = name.strip()
        if not slug_clean or not name_clean:
            raise ValueError("invalid_skill")
        parsed = parse_skill_document(content)
        scan = scan_skill_content(parsed.raw)
        if publish and not scan.ok:
            raise ValueError(f"skill_scan_rejected:{','.join(scan.notes)}")
        now = _iso(_utc_now())
        skill_id = f"skl_{secrets.token_hex(8)}"
        version_id = f"sklv_{secrets.token_hex(8)}"
        status = "PUBLISHED" if publish else "DRAFT"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO skills "
                "(id, tenant_id, slug, name, description, source, source_ref, enabled, "
                "builtin, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    skill_id,
                    tenant_id,
                    slug_clean,
                    name_clean,
                    description or parsed.description,
                    source,
                    source_ref,
                    1 if builtin else 0,
                    created_by,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO skill_versions "
                "(id, skill_id, tenant_id, version_no, status, content, checksum, "
                "scan_status, scan_notes, created_by, created_at) "
                "VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)",
                (
                    version_id,
                    skill_id,
                    tenant_id,
                    status,
                    parsed.raw,
                    checksum_content(parsed.raw),
                    scan.status,
                    ";".join(scan.notes),
                    created_by,
                    now,
                ),
            )
            conn.commit()
            srow = conn.execute(
                "SELECT * FROM skills WHERE id = ?", (skill_id,)
            ).fetchone()
            vrow = conn.execute(
                "SELECT * FROM skill_versions WHERE id = ?", (version_id,)
            ).fetchone()
        return self._skill_from_row(srow), self._skill_version_from_row(vrow)

    def get_skill(self, *, tenant_id: int, skill_id: str) -> SkillRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM skills WHERE id = ? AND tenant_id = ?",
                (skill_id, tenant_id),
            ).fetchone()
        return None if row is None else self._skill_from_row(row)

    def get_skill_by_slug(self, *, tenant_id: int, slug: str) -> SkillRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM skills WHERE tenant_id = ? AND slug = ?",
                (tenant_id, slug.strip().lower()),
            ).fetchone()
        return None if row is None else self._skill_from_row(row)

    def list_skills(self, tenant_id: int, *, enabled_only: bool = False) -> list[SkillRow]:
        sql = "SELECT * FROM skills WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if enabled_only:
            sql += " AND enabled = 1"
        sql += " ORDER BY slug"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._skill_from_row(r) for r in rows]

    def set_skill_enabled(
        self, *, tenant_id: int, skill_id: str, enabled: bool
    ) -> SkillRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE skills SET enabled=?, updated_at=? WHERE id=? AND tenant_id=?",
                (1 if enabled else 0, now, skill_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM skills WHERE id = ? AND tenant_id = ?",
                (skill_id, tenant_id),
            ).fetchone()
        return None if row is None else self._skill_from_row(row)

    def add_skill_version(
        self,
        *,
        tenant_id: int,
        skill_id: str,
        content: str,
        publish: bool = False,
        scan_status: str | None = None,
        scan_notes: str | None = None,
        created_by: int | None = None,
    ) -> SkillVersionRow:
        from issue_fix_bot.platform.skill_manager import (
            checksum_content,
            parse_skill_document,
            scan_skill_content,
        )

        skill = self.get_skill(tenant_id=tenant_id, skill_id=skill_id)
        if skill is None:
            raise ValueError("skill_not_found")
        parsed = parse_skill_document(content)
        scan = scan_skill_content(parsed.raw)
        if scan_status is None:
            scan_status = scan.status
            scan_notes = ";".join(scan.notes)
        if publish and scan_status == "REJECTED":
            raise ValueError(f"skill_scan_rejected:{scan_notes}")
        now = _iso(_utc_now())
        version_id = f"sklv_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_no), 0) AS m FROM skill_versions "
                "WHERE skill_id = ?",
                (skill_id,),
            ).fetchone()
            version_no = int(row["m"]) + 1
            status = "PUBLISHED" if publish else "DRAFT"
            if publish:
                conn.execute(
                    "UPDATE skill_versions SET status='DRAFT' "
                    "WHERE skill_id=? AND status='PUBLISHED'",
                    (skill_id,),
                )
            conn.execute(
                "INSERT INTO skill_versions "
                "(id, skill_id, tenant_id, version_no, status, content, checksum, "
                "scan_status, scan_notes, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    version_id,
                    skill_id,
                    tenant_id,
                    version_no,
                    status,
                    parsed.raw,
                    checksum_content(parsed.raw),
                    scan_status,
                    scan_notes,
                    created_by,
                    now,
                ),
            )
            conn.execute(
                "UPDATE skills SET updated_at=? WHERE id=? AND tenant_id=?",
                (now, skill_id, tenant_id),
            )
            conn.commit()
            vrow = conn.execute(
                "SELECT * FROM skill_versions WHERE id = ?", (version_id,)
            ).fetchone()
        return self._skill_version_from_row(vrow)

    def latest_skill_version(
        self,
        *,
        tenant_id: int,
        skill_id: str,
        published_only: bool = False,
    ) -> SkillVersionRow | None:
        sql = (
            "SELECT * FROM skill_versions WHERE tenant_id = ? AND skill_id = ?"
        )
        params: list[Any] = [tenant_id, skill_id]
        if published_only:
            sql += " AND status = 'PUBLISHED'"
        sql += " ORDER BY version_no DESC LIMIT 1"
        with self.db.connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return None if row is None else self._skill_version_from_row(row)

    def list_skill_versions(
        self, *, tenant_id: int, skill_id: str
    ) -> list[SkillVersionRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM skill_versions WHERE tenant_id = ? AND skill_id = ? "
                "ORDER BY version_no DESC",
                (tenant_id, skill_id),
            ).fetchall()
        return [self._skill_version_from_row(r) for r in rows]

    def grant_skill(
        self,
        *,
        tenant_id: int,
        skill_id: str,
        template_id: str | None = None,
        created_by: int | None = None,
    ) -> SkillGrantRow:
        skill = self.get_skill(tenant_id=tenant_id, skill_id=skill_id)
        if skill is None:
            raise ValueError("skill_not_found")
        tpl = (template_id or "").strip()
        if tpl:
            template = self.get_agent_template(tenant_id=tenant_id, template_id=tpl)
            if template is None:
                raise ValueError("template_not_found")
        now = _iso(_utc_now())
        grant_id = f"sklg_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM skill_grants WHERE tenant_id=? AND skill_id=? "
                "AND template_id=?",
                (tenant_id, skill_id, tpl),
            ).fetchone()
            if existing is not None:
                return self._skill_grant_from_row(existing)
            conn.execute(
                "INSERT INTO skill_grants "
                "(id, tenant_id, skill_id, template_id, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (grant_id, tenant_id, skill_id, tpl, created_by, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM skill_grants WHERE id = ?", (grant_id,)
            ).fetchone()
        return self._skill_grant_from_row(row)

    def revoke_skill_grant(
        self, *, tenant_id: int, skill_id: str, template_id: str | None = None
    ) -> bool:
        tpl = (template_id or "").strip()
        with self.db.connect() as conn:
            cur = conn.execute(
                "DELETE FROM skill_grants WHERE tenant_id=? AND skill_id=? "
                "AND template_id=?",
                (tenant_id, skill_id, tpl),
            )
            conn.commit()
            return cur.rowcount > 0

    def list_skill_grants(
        self,
        *,
        tenant_id: int,
        skill_id: str | None = None,
        template_id: str | None = None,
        include_tenant_wide: bool = False,
    ) -> list[SkillGrantRow]:
        sql = "SELECT * FROM skill_grants WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if skill_id:
            sql += " AND skill_id = ?"
            params.append(skill_id)
        if template_id is not None:
            tpl = template_id.strip()
            if include_tenant_wide:
                sql += " AND (template_id = ? OR template_id = '')"
                params.append(tpl)
            else:
                sql += " AND template_id = ?"
                params.append(tpl)
        sql += " ORDER BY created_at DESC"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._skill_grant_from_row(r) for r in rows]


    def set_agent_template_enabled(
        self, *, tenant_id: int, template_id: str, enabled: bool
    ) -> AgentTemplateRow | None:
        template = self.get_agent_template(tenant_id=tenant_id, template_id=template_id)
        if template is None:
            return None
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE agent_templates SET enabled=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (1 if enabled else 0, now, template_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_templates WHERE id = ? AND tenant_id = ?",
                (template_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_template_from_row(row)

    def create_orchestration_run(
        self,
        *,
        tenant_id: int,
        plan_id: str,
        created_by: int | None = None,
        max_agents: int | None = None,
        max_replans: int | None = None,
        max_concurrency: int | None = None,
    ) -> tuple[
        OrchestrationRunRow,
        list[OrchestrationAssignmentRow],
        list[AgentInstanceRow],
    ]:
        from issue_fix_bot.platform.orchestrator import (
            DEFAULT_MAX_AGENTS,
            DEFAULT_MAX_CONCURRENCY,
            DEFAULT_MAX_REPLANS,
            build_team_plan,
        )

        plan = self.get_development_plan(tenant_id=tenant_id, plan_id=plan_id)
        if plan is None:
            raise ValueError("plan_not_found")
        if plan.status not in {"READY", "APPROVED"}:
            raise ValueError("plan_not_executable")
        if plan.policy_decision == "DENY":
            raise ValueError("plan_denied_by_policy")

        self.ensure_builtin_agent_templates(tenant_id)
        templates = self.list_agent_templates(tenant_id)
        templates_by_role: dict[str, Any] = {}
        for tpl in templates:
            if tpl.enabled and tpl.role not in templates_by_role:
                templates_by_role[tpl.role] = tpl

        plan_tasks = self.list_plan_tasks(tenant_id=tenant_id, plan_id=plan_id)
        max_agents_v = int(max_agents or DEFAULT_MAX_AGENTS)
        team_plan = build_team_plan(
            plan=plan,
            plan_tasks=plan_tasks,
            templates_by_role=templates_by_role,
            max_agents=max_agents_v,
        )

        now = _iso(_utc_now())
        run_id = f"orc_{secrets.token_hex(8)}"
        trace_id = f"tr_{secrets.token_hex(10)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO orchestration_runs "
                "(id, tenant_id, project_id, plan_id, requirement_id, trace_id, status, "
                "team_plan_json, replan_count, max_agents, max_replans, max_concurrency, "
                "last_error, created_by, started_at, finished_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'PLANNED', ?, 0, ?, ?, ?, NULL, ?, NULL, NULL, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    plan.project_id,
                    plan.id,
                    plan.requirement_id,
                    trace_id,
                    json.dumps(team_plan, ensure_ascii=False),
                    max_agents_v,
                    int(max_replans or DEFAULT_MAX_REPLANS),
                    int(max_concurrency or DEFAULT_MAX_CONCURRENCY),
                    created_by,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO orchestration_events "
                "(run_id, tenant_id, event_type, message, detail_json, created_at) "
                "VALUES (?, ?, 'team_planned', ?, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    f"Team plan created with {len(team_plan['members'])} members",
                    json.dumps(
                        {"trace_id": trace_id, "members": len(team_plan["members"])},
                        ensure_ascii=False,
                    ),
                    now,
                ),
            )
            conn.commit()

        instances: list[AgentInstanceRow] = []
        assignments: list[OrchestrationAssignmentRow] = []
        for member in team_plan["members"]:
            instance = self.create_agent_instance(
                tenant_id=tenant_id,
                template_id=member["template_id"],
                name=f"{member['role']}:{member.get('title') or plan.title}"[:120],
                project_id=plan.project_id,
                plan_id=plan.id,
                plan_task_id=member.get("plan_task_id"),
                created_by=created_by,
            )
            instances.append(instance)
            assignment = self._insert_orchestration_assignment(
                tenant_id=tenant_id,
                run_id=run_id,
                plan_task_id=member.get("plan_task_id"),
                agent_instance_id=instance.id,
                template_id=member["template_id"],
                role=member["role"],
                parallel_group=int(member["parallel_group"]),
                depends_on=list(member.get("depends_on") or []),
                sort_order=int(member.get("sort_order") or 0),
            )
            assignments.append(assignment)

        run = self.get_orchestration_run(tenant_id=tenant_id, run_id=run_id)
        assert run is not None
        return run, assignments, instances

    def _insert_orchestration_assignment(
        self,
        *,
        tenant_id: int,
        run_id: str,
        plan_task_id: str | None,
        agent_instance_id: str | None,
        template_id: str | None,
        role: str | None,
        parallel_group: int,
        depends_on: list[str],
        sort_order: int,
    ) -> OrchestrationAssignmentRow:
        now = _iso(_utc_now())
        assignment_id = f"orcas_{secrets.token_hex(6)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO orchestration_assignments "
                "(id, run_id, tenant_id, plan_task_id, agent_instance_id, template_id, "
                "role, parallel_group, depends_on_json, status, sort_order, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?)",
                (
                    assignment_id,
                    run_id,
                    tenant_id,
                    plan_task_id,
                    agent_instance_id,
                    template_id,
                    role,
                    parallel_group,
                    json.dumps(depends_on, ensure_ascii=False),
                    sort_order,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE id = ?",
                (assignment_id,),
            ).fetchone()
        return self._orchestration_assignment_from_row(row)

    def get_orchestration_run(
        self, *, tenant_id: int, run_id: str
    ) -> OrchestrationRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM orchestration_runs WHERE id = ? AND tenant_id = ?",
                (run_id, tenant_id),
            ).fetchone()
        return None if row is None else self._orchestration_run_from_row(row)

    def list_orchestration_runs(
        self,
        tenant_id: int,
        *,
        plan_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[OrchestrationRunRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM orchestration_runs WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if plan_id:
            sql += " AND plan_id = ?"
            params.append(plan_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._orchestration_run_from_row(r) for r in rows]

    def list_orchestration_assignments(
        self, *, tenant_id: int, run_id: str
    ) -> list[OrchestrationAssignmentRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE tenant_id = ? "
                "AND run_id = ? ORDER BY parallel_group, sort_order",
                (tenant_id, run_id),
            ).fetchall()
        return [self._orchestration_assignment_from_row(r) for r in rows]

    def get_orchestration_assignment(
        self, *, tenant_id: int, assignment_id: str
    ) -> OrchestrationAssignmentRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE id = ? AND tenant_id = ?",
                (assignment_id, tenant_id),
            ).fetchone()
        return None if row is None else self._orchestration_assignment_from_row(row)

    def find_assignment_for_instance(
        self,
        *,
        tenant_id: int,
        run_id: str,
        agent_instance_id: str,
    ) -> OrchestrationAssignmentRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE tenant_id = ? "
                "AND run_id = ? AND agent_instance_id = ? "
                "ORDER BY sort_order ASC LIMIT 1",
                (tenant_id, run_id, agent_instance_id),
            ).fetchone()
        return None if row is None else self._orchestration_assignment_from_row(row)

    def find_latest_assignment_for_instance(
        self, *, tenant_id: int, agent_instance_id: str
    ) -> OrchestrationAssignmentRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE tenant_id = ? "
                "AND agent_instance_id = ? ORDER BY updated_at DESC LIMIT 1",
                (tenant_id, agent_instance_id),
            ).fetchone()
        return None if row is None else self._orchestration_assignment_from_row(row)

    def update_orchestration_assignment_status(
        self,
        *,
        tenant_id: int,
        assignment_id: str,
        status: str,
        expected_status: str | list[str] | None = None,
        expected_concurrency_released: int | None = None,
        failure_reason: str | None = None,
        dispatch_attempt_id: str | None = None,
        queue_job_id: str | None = None,
        platform_task_id: str | None = None,
        completion_execution_id: str | None = None,
        concurrency_released: int | None = None,
        retry_count: int | None = None,
        priority: int | None = None,
        required_capabilities: list[str] | None = None,
        queued_at: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        clear_failure_reason: bool = False,
    ) -> OrchestrationAssignmentRow | None:
        now = _iso(_utc_now())
        sets = ["status=?", "updated_at=?"]
        params: list[Any] = [status, now]
        if failure_reason is not None or clear_failure_reason:
            sets.append("failure_reason=?")
            params.append(None if clear_failure_reason else failure_reason)
        if dispatch_attempt_id is not None:
            sets.append("dispatch_attempt_id=?")
            params.append(dispatch_attempt_id)
        if queue_job_id is not None:
            sets.append("queue_job_id=?")
            params.append(queue_job_id)
        if platform_task_id is not None:
            sets.append("platform_task_id=?")
            params.append(platform_task_id)
        if completion_execution_id is not None:
            sets.append("completion_execution_id=?")
            params.append(completion_execution_id)
        if concurrency_released is not None:
            sets.append("concurrency_released=?")
            params.append(int(concurrency_released))
        if retry_count is not None:
            sets.append("retry_count=?")
            params.append(int(retry_count))
        if priority is not None:
            sets.append("priority=?")
            params.append(int(priority))
        if required_capabilities is not None:
            sets.append("required_capabilities_json=?")
            params.append(json.dumps(required_capabilities, ensure_ascii=False))
        if queued_at is not None:
            sets.append("queued_at=?")
            params.append(queued_at)
        if started_at is not None:
            sets.append("started_at=?")
            params.append(started_at)
        if completed_at is not None:
            sets.append("completed_at=?")
            params.append(completed_at)
        sql = (
            f"UPDATE orchestration_assignments SET {', '.join(sets)} "
            "WHERE id=? AND tenant_id=?"
        )
        params.extend([assignment_id, tenant_id])
        if expected_status is not None:
            if isinstance(expected_status, str):
                sql += " AND status=?"
                params.append(expected_status)
            else:
                placeholders = ",".join("?" for _ in expected_status)
                sql += f" AND status IN ({placeholders})"
                params.extend(list(expected_status))
        if expected_concurrency_released is not None:
            sql += " AND COALESCE(concurrency_released,0)=?"
            params.append(int(expected_concurrency_released))
        with self.db.connect() as conn:
            cur = conn.execute(sql, params)
            conn.commit()
            if cur.rowcount == 0 and (
                expected_status is not None
                or expected_concurrency_released is not None
            ):
                return None
            row = conn.execute(
                "SELECT * FROM orchestration_assignments WHERE id = ? AND tenant_id = ?",
                (assignment_id, tenant_id),
            ).fetchone()
        return None if row is None else self._orchestration_assignment_from_row(row)

    def acquire_agent_assignment_slot(
        self, *, tenant_id: int, instance_id: str
    ) -> AgentInstanceRow | None:
        """Atomically increment running_assignment_count if under max and not disabled."""
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE agent_instances SET "
                "running_assignment_count = running_assignment_count + 1, "
                "status='BUSY', updated_at=? "
                "WHERE id=? AND tenant_id=? "
                "AND COALESCE(status,'') NOT IN ('DISABLED','OFFLINE') "
                "AND COALESCE(running_assignment_count,0) < "
                "COALESCE(max_concurrent_assignments,1)",
                (now, instance_id, tenant_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM agent_instances WHERE id=? AND tenant_id=?",
                (instance_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_instance_from_row(row)

    def release_agent_assignment_slot(
        self, *, tenant_id: int, instance_id: str
    ) -> AgentInstanceRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE agent_instances SET "
                "running_assignment_count = CASE "
                "WHEN COALESCE(running_assignment_count,0) > 0 "
                "THEN running_assignment_count - 1 ELSE 0 END, "
                "status=CASE "
                "WHEN COALESCE(running_assignment_count,0) <= 1 "
                "AND COALESCE(status,'') NOT IN ('DISABLED','OFFLINE','FAILED') "
                "THEN 'AVAILABLE' ELSE status END, "
                "updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (now, instance_id, tenant_id),
            )
            # Fix AVAILABLE when count hits 0 after decrement (SQLite evaluates SET
            # using old row values for CASE on status above — re-sync).
            conn.execute(
                "UPDATE agent_instances SET status='AVAILABLE', updated_at=? "
                "WHERE id=? AND tenant_id=? "
                "AND COALESCE(running_assignment_count,0)=0 "
                "AND COALESCE(status,'') NOT IN ('DISABLED','OFFLINE')",
                (now, instance_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM agent_instances WHERE id=? AND tenant_id=?",
                (instance_id, tenant_id),
            ).fetchone()
        return None if row is None else self._agent_instance_from_row(row)

    def append_orchestration_event(
        self,
        *,
        tenant_id: int,
        run_id: str,
        event_type: str,
        message: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> OrchestrationEventRow:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO orchestration_events "
                "(run_id, tenant_id, event_type, message, detail_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    event_type,
                    message,
                    json.dumps(detail, ensure_ascii=False) if detail is not None else None,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM orchestration_events WHERE id = ?",
                (int(cur.lastrowid),),
            ).fetchone()
        return self._orchestration_event_from_row(row)

    def list_orchestration_events(
        self, *, tenant_id: int, run_id: str, limit: int = 100
    ) -> list[OrchestrationEventRow]:
        limit = max(1, min(int(limit), 500))
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orchestration_events WHERE tenant_id = ? AND run_id = ? "
                "ORDER BY id ASC LIMIT ?",
                (tenant_id, run_id, limit),
            ).fetchall()
        return [self._orchestration_event_from_row(r) for r in rows]

    def transition_orchestration_run(
        self,
        *,
        tenant_id: int,
        run_id: str,
        action: str,
        actor_id: int | None = None,
        reason: str | None = None,
    ) -> OrchestrationRunRow:
        run = self.get_orchestration_run(tenant_id=tenant_id, run_id=run_id)
        if run is None:
            raise ValueError("orchestration_not_found")
        action = action.strip().lower()
        now = _iso(_utc_now())
        started_at = run.started_at
        finished_at = run.finished_at
        new_status = run.status
        event_type = action
        message = reason

        if action == "start":
            if run.status not in {"PLANNED", "PAUSED"}:
                raise ValueError("invalid_orchestration_transition")
            new_status = "RUNNING"
            started_at = started_at or now
            message = message or "Orchestration started"
        elif action == "pause":
            if run.status != "RUNNING":
                raise ValueError("invalid_orchestration_transition")
            new_status = "PAUSED"
            message = message or "Orchestration paused"
        elif action == "resume":
            if run.status != "PAUSED":
                raise ValueError("invalid_orchestration_transition")
            new_status = "RUNNING"
            message = message or "Orchestration resumed"
        elif action == "cancel":
            if run.status in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                raise ValueError("invalid_orchestration_transition")
            new_status = "CANCELLED"
            finished_at = now
            message = message or "Orchestration cancelled"
        elif action == "complete":
            if run.status not in {"RUNNING", "PLANNED"}:
                raise ValueError("invalid_orchestration_transition")
            new_status = "SUCCEEDED"
            finished_at = now
            message = message or "Orchestration completed"
        elif action == "fail":
            if run.status not in {"RUNNING", "PLANNED", "PAUSED"}:
                raise ValueError("invalid_orchestration_transition")
            new_status = "FAILED"
            finished_at = now
            message = message or "Orchestration failed"
        elif action == "replan":
            if run.replan_count >= run.max_replans:
                raise ValueError("max_replans_exceeded")
            if run.status not in {"RUNNING", "PAUSED", "FAILED", "PLANNED"}:
                raise ValueError("invalid_orchestration_transition")
            new_status = "PLANNED"
            event_type = "replanned"
            message = message or "Replan requested (structure kept; count incremented)"
        else:
            raise ValueError("invalid_orchestration_action")

        with self.db.connect() as conn:
            if action == "replan":
                conn.execute(
                    "UPDATE orchestration_runs SET status=?, replan_count=replan_count+1, "
                    "updated_at=?, last_error=NULL WHERE id=? AND tenant_id=?",
                    (new_status, now, run_id, tenant_id),
                )
            else:
                conn.execute(
                    "UPDATE orchestration_runs SET status=?, started_at=?, finished_at=?, "
                    "updated_at=?, last_error=? WHERE id=? AND tenant_id=?",
                    (
                        new_status,
                        started_at,
                        finished_at,
                        now,
                        reason if action == "fail" else None,
                        run_id,
                        tenant_id,
                    ),
                )
            conn.execute(
                "INSERT INTO orchestration_events "
                "(run_id, tenant_id, event_type, message, detail_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    event_type,
                    message,
                    json.dumps(
                        {"actor_id": actor_id, "from": run.status, "to": new_status},
                        ensure_ascii=False,
                    ),
                    now,
                ),
            )
            if action == "start":
                conn.execute(
                    "UPDATE orchestration_assignments SET status='READY', updated_at=? "
                    "WHERE run_id=? AND tenant_id=? AND status='PENDING'",
                    (now, run_id, tenant_id),
                )
            if action in {"cancel", "complete", "fail"}:
                terminal = {
                    "cancel": "CANCELLED",
                    "complete": "SUCCEEDED",
                    "fail": "FAILED",
                }[action]
                conn.execute(
                    "UPDATE orchestration_assignments SET status=?, updated_at=? "
                    "WHERE run_id=? AND tenant_id=? AND status NOT IN "
                    "('SUCCEEDED','FAILED','CANCELLED')",
                    (terminal, now, run_id, tenant_id),
                )
            conn.commit()

        updated = self.get_orchestration_run(tenant_id=tenant_id, run_id=run_id)
        assert updated is not None
        return updated

    def bind_repository(
        self,
        *,
        tenant_id: int,
        installation_id: int,
        full_name: str,
        private: bool,
        default_branch: str | None,
        enabled: bool = True,
        project_id: int | None = None,
    ) -> RepoRow:
        now = _iso(_utc_now())
        if project_id is None:
            project_id = self.ensure_default_project(tenant_id).id
        else:
            owned = self.get_project(tenant_id=tenant_id, project_id=project_id)
            if owned is None:
                raise ValueError("project_not_found")
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM repositories WHERE tenant_id = ? AND full_name = ?",
                (tenant_id, full_name),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE repositories SET installation_id=?, private=?, enabled=?, "
                    "default_branch=?, project_id=?, updated_at=? WHERE id=?",
                    (
                        installation_id,
                        1 if private else 0,
                        1 if enabled else 0,
                        default_branch,
                        project_id,
                        now,
                        existing["id"],
                    ),
                )
                row_id = int(existing["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO repositories "
                    "(tenant_id, project_id, installation_id, full_name, private, enabled, "
                    "default_branch, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tenant_id,
                        project_id,
                        installation_id,
                        full_name,
                        1 if private else 0,
                        1 if enabled else 0,
                        default_branch,
                        now,
                        now,
                    ),
                )
                row_id = int(cur.lastrowid)
            conn.commit()
            row = conn.execute("SELECT * FROM repositories WHERE id = ?", (row_id,)).fetchone()
        return self._repo_from_row(row)

    def set_repository_enabled(
        self, *, tenant_id: int, full_name: str, enabled: bool
    ) -> RepoRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE repositories SET enabled=?, updated_at=? "
                "WHERE tenant_id=? AND full_name=?",
                (1 if enabled else 0, now, tenant_id, full_name),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM repositories WHERE tenant_id=? AND full_name=?",
                (tenant_id, full_name),
            ).fetchone()
        return None if row is None else self._repo_from_row(row)

    def unbind_repository(self, *, tenant_id: int, full_name: str) -> bool:
        with self.db.connect() as conn:
            cur = conn.execute(
                "DELETE FROM repositories WHERE tenant_id=? AND full_name=?",
                (tenant_id, full_name),
            )
            conn.commit()
            return cur.rowcount > 0

    def list_repositories(self, tenant_id: int) -> list[RepoRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM repositories WHERE tenant_id = ? ORDER BY full_name",
                (tenant_id,),
            ).fetchall()
        return [self._repo_from_row(r) for r in rows]

    def has_any_enabled_repositories(self) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM repositories WHERE enabled = 1 LIMIT 1"
            ).fetchone()
        return row is not None

    def get_enabled_repository(self, full_name: str) -> RepoRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE full_name = ? AND enabled = 1 "
                "ORDER BY id ASC LIMIT 1",
                (full_name,),
            ).fetchone()
        return None if row is None else self._repo_from_row(row)

    def get_repository_by_full_name(self, full_name: str) -> RepoRow | None:
        """Any binding for full_name (enabled or not); prefers lowest id."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE full_name = ? ORDER BY id ASC LIMIT 1",
                (full_name,),
            ).fetchone()
        return None if row is None else self._repo_from_row(row)

    def list_all_enabled_repositories(self) -> list[RepoRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM repositories WHERE enabled = 1 ORDER BY full_name, id"
            ).fetchall()
        # Deduplicate by full_name (first wins)
        seen: set[str] = set()
        out: list[RepoRow] = []
        for r in rows:
            repo = self._repo_from_row(r)
            if repo.full_name in seen:
                continue
            seen.add(repo.full_name)
            out.append(repo)
        return out

    @staticmethod
    def _project_from_row(row: Any) -> ProjectRow:
        return ProjectRow(
            id=int(row["id"]),
            tenant_id=int(row["tenant_id"]),
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            archived=bool(row["archived"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _requirement_from_row(row: Any) -> RequirementRow:
        created_by = row["created_by"]
        return RequirementRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            repository=row["repository"],
            title=row["title"],
            description=row["description"],
            req_type=row["req_type"],
            priority=row["priority"],
            status=row["status"],
            source_type=row["source_type"],
            source_external_id=row["source_external_id"],
            source_url=row["source_url"],
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _project_context_from_row(row: Any) -> ProjectContextRow:
        repository = row["repository"]
        if isinstance(repository, str) and not repository.strip():
            repository = None
        return ProjectContextRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            repository=repository,
            status=row["status"],
            current_version_id=row["current_version_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _context_version_from_row(row: Any) -> ContextVersionRow:
        package_raw = row["package_json"] or "{}"
        sources_raw = row["sources_json"] or "[]"
        try:
            package = json.loads(package_raw)
        except json.JSONDecodeError:
            package = {}
        try:
            sources = json.loads(sources_raw)
        except json.JSONDecodeError:
            sources = []
        if not isinstance(package, dict):
            package = {}
        if not isinstance(sources, list):
            sources = []
        created_by = row["created_by"]
        confirmed_by = row["confirmed_by"]
        return ContextVersionRow(
            id=row["id"],
            context_id=row["context_id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            version_no=int(row["version_no"]),
            status=row["status"],
            commit_sha=row["commit_sha"],
            scanner_version=row["scanner_version"],
            package=package,
            sources=[s for s in sources if isinstance(s, dict)],
            notes=row["notes"],
            created_by=None if created_by is None else int(created_by),
            confirmed_by=None if confirmed_by is None else int(confirmed_by),
            confirmed_at=row["confirmed_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _development_plan_from_row(row: Any) -> DevelopmentPlanRow:
        evidence_raw = row["policy_evidence_json"] or "[]"
        try:
            evidence = json.loads(evidence_raw)
        except json.JSONDecodeError:
            evidence = []
        if not isinstance(evidence, list):
            evidence = []
        confidence = row["risk_confidence"]
        cost = row["estimated_cost_usd"]
        created_by = row["created_by"]
        return DevelopmentPlanRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            requirement_id=row["requirement_id"],
            context_version_id=row["context_version_id"],
            title=row["title"],
            goal=row["goal"],
            scope=row["scope"],
            tech_approach=row["tech_approach"],
            risk_level=row["risk_level"],
            risk_reason=row["risk_reason"],
            risk_confidence=None if confidence is None else float(confidence),
            policy_decision=row["policy_decision"],
            policy_evidence=[e for e in evidence if isinstance(e, dict)],
            status=row["status"],
            version_no=int(row["version_no"]),
            estimated_cost_usd=None if cost is None else float(cost),
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _plan_task_from_row(row: Any) -> PlanTaskRow:
        depends_raw = row["depends_on_json"] or "[]"
        paths_raw = row["affected_paths_json"] or "[]"
        try:
            depends = json.loads(depends_raw)
        except json.JSONDecodeError:
            depends = []
        try:
            paths = json.loads(paths_raw)
        except json.JSONDecodeError:
            paths = []
        if not isinstance(depends, list):
            depends = []
        if not isinstance(paths, list):
            paths = []
        return PlanTaskRow(
            id=row["id"],
            plan_id=row["plan_id"],
            tenant_id=int(row["tenant_id"]),
            title=row["title"],
            description=row["description"],
            acceptance=row["acceptance"],
            suggested_role=row["suggested_role"],
            depends_on=[str(d) for d in depends],
            affected_paths=[str(p) for p in paths],
            sort_order=int(row["sort_order"] or 0),
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _decision_from_row(row: Any) -> DecisionRow:
        decided_by = row["decided_by"]
        created_by = row["created_by"]
        return DecisionRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            plan_id=row["plan_id"],
            plan_version_no=int(row["plan_version_no"]),
            status=row["status"],
            risk_level=row["risk_level"],
            action_summary=row["action_summary"],
            policy_decision=row["policy_decision"],
            rationale=row["rationale"],
            decision_reason=row["decision_reason"],
            decided_by=None if decided_by is None else int(decided_by),
            decided_at=row["decided_at"],
            expires_at=row["expires_at"],
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _agent_template_from_row(row: Any) -> AgentTemplateRow:
        return AgentTemplateRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            role=row["role"],
            enabled=bool(row["enabled"]),
            builtin=bool(row["builtin"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _agent_template_version_from_row(row: Any) -> AgentTemplateVersionRow:
        caps_raw = row["capabilities_json"] or "[]"
        tools_raw = row["tools_json"] or "[]"
        try:
            caps = json.loads(caps_raw)
        except json.JSONDecodeError:
            caps = []
        try:
            tools = json.loads(tools_raw)
        except json.JSONDecodeError:
            tools = []
        if not isinstance(caps, list):
            caps = []
        if not isinstance(tools, list):
            tools = []
        created_by = row["created_by"]
        cost = row["cost_limit"]
        return AgentTemplateVersionRow(
            id=row["id"],
            template_id=row["template_id"],
            tenant_id=int(row["tenant_id"]),
            version_no=int(row["version_no"]),
            status=row["status"],
            prompt=row["prompt"],
            model=row["model"],
            capabilities=[str(c) for c in caps],
            tools=[str(t) for t in tools],
            max_steps=None if row["max_steps"] is None else int(row["max_steps"]),
            timeout_seconds=(
                None if row["timeout_seconds"] is None else int(row["timeout_seconds"])
            ),
            cost_limit=None if cost is None else float(cost),
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _agent_instance_from_row(row: Any) -> AgentInstanceRow:
        project_raw = row["project_id"]
        created_by = row["created_by"]
        keys = row.keys() if hasattr(row, "keys") else []
        max_c = 1
        run_c = 0
        if "max_concurrent_assignments" in keys and row["max_concurrent_assignments"] is not None:
            max_c = int(row["max_concurrent_assignments"])
        if "running_assignment_count" in keys and row["running_assignment_count"] is not None:
            run_c = int(row["running_assignment_count"])
        return AgentInstanceRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=None if project_raw is None else int(project_raw),
            plan_id=row["plan_id"],
            plan_task_id=row["plan_task_id"],
            template_id=row["template_id"],
            template_version_id=row["template_version_id"],
            name=row["name"],
            status=row["status"],
            prompt_override=row["prompt_override"],
            model_override=row["model_override"],
            max_concurrent_assignments=max_c,
            running_assignment_count=run_c,
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _orchestration_run_from_row(row: Any) -> OrchestrationRunRow:
        raw = row["team_plan_json"] or "{}"
        try:
            team_plan = json.loads(raw)
        except json.JSONDecodeError:
            team_plan = {}
        if not isinstance(team_plan, dict):
            team_plan = {}
        created_by = row["created_by"]
        return OrchestrationRunRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=int(row["project_id"]),
            plan_id=row["plan_id"],
            requirement_id=row["requirement_id"],
            trace_id=row["trace_id"],
            status=row["status"],
            team_plan=team_plan,
            replan_count=int(row["replan_count"] or 0),
            max_agents=int(row["max_agents"] or 8),
            max_replans=int(row["max_replans"] or 3),
            max_concurrency=int(row["max_concurrency"] or 3),
            last_error=row["last_error"],
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _orchestration_assignment_from_row(row: Any) -> OrchestrationAssignmentRow:
        deps_raw = row["depends_on_json"] or "[]"
        try:
            depends = json.loads(deps_raw)
        except json.JSONDecodeError:
            depends = []
        if not isinstance(depends, list):
            depends = []
        keys = row.keys() if hasattr(row, "keys") else []

        def _col(name: str, default: Any = None) -> Any:
            if name not in keys:
                return default
            return row[name]

        caps_raw = _col("required_capabilities_json") or "[]"
        try:
            caps = json.loads(caps_raw) if caps_raw else []
        except (TypeError, json.JSONDecodeError):
            caps = []
        if not isinstance(caps, list):
            caps = []
        return OrchestrationAssignmentRow(
            id=row["id"],
            run_id=row["run_id"],
            tenant_id=int(row["tenant_id"]),
            plan_task_id=row["plan_task_id"],
            agent_instance_id=row["agent_instance_id"],
            template_id=row["template_id"],
            role=row["role"],
            parallel_group=int(row["parallel_group"] or 0),
            depends_on=[str(d) for d in depends],
            status=row["status"],
            sort_order=int(row["sort_order"] or 0),
            priority=int(_col("priority") or 0),
            required_capabilities=[str(c) for c in caps],
            retry_count=int(_col("retry_count") or 0),
            max_retries=int(_col("max_retries") if _col("max_retries") is not None else 2),
            failure_reason=_col("failure_reason"),
            dispatch_attempt_id=_col("dispatch_attempt_id"),
            queue_job_id=_col("queue_job_id"),
            platform_task_id=_col("platform_task_id"),
            completion_execution_id=_col("completion_execution_id"),
            concurrency_released=int(_col("concurrency_released") or 0),
            started_at=_col("started_at"),
            queued_at=_col("queued_at"),
            completed_at=_col("completed_at"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _orchestration_event_from_row(row: Any) -> OrchestrationEventRow:
        detail_raw = row["detail_json"]
        detail = None
        if detail_raw:
            try:
                parsed = json.loads(detail_raw)
                if isinstance(parsed, dict):
                    detail = parsed
            except json.JSONDecodeError:
                detail = None
        return OrchestrationEventRow(
            id=int(row["id"]),
            run_id=row["run_id"],
            tenant_id=int(row["tenant_id"]),
            event_type=row["event_type"],
            message=row["message"],
            detail=detail,
            created_at=row["created_at"],
        )

    @staticmethod
    def _agent_execution_from_row(row: Any) -> AgentExecutionRow:
        created_by = row["created_by"]
        return AgentExecutionRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            agent_instance_id=row["agent_instance_id"],
            orchestration_run_id=row["orchestration_run_id"],
            assignment_id=row["assignment_id"],
            platform_task_id=row["platform_task_id"],
            queue_job_id=row["queue_job_id"],
            repository=row["repository"],
            mode=row["mode"],
            status=row["status"],
            adapter=row["adapter"] or "issue_fix_bot.cli",
            error=row["error"],
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _sandbox_instance_from_row(row: Any) -> SandboxInstanceRow:
        created_by = row["created_by"]
        raw = row["hardening_json"] or "{}"
        try:
            hardening = json.loads(raw)
        except json.JSONDecodeError:
            hardening = {}
        if not isinstance(hardening, dict):
            hardening = {}
        return SandboxInstanceRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            agent_execution_id=row["agent_execution_id"],
            platform_task_id=row["platform_task_id"],
            lease_id=row["lease_id"],
            mode=row["mode"] or "local",
            status=row["status"],
            repository=row["repository"],
            workspace_path=row["workspace_path"],
            image=row["image"],
            hardening=hardening,
            error=row["error"],
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            released_at=row["released_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _integration_run_from_row(row: Any) -> IntegrationRunRow:
        created_by = row["created_by"]
        project_raw = row["project_id"]
        return IntegrationRunRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            project_id=None if project_raw is None else int(project_raw),
            orchestration_run_id=row["orchestration_run_id"],
            plan_id=row["plan_id"],
            repository=row["repository"],
            status=row["status"],
            base_sha=row["base_sha"],
            result_summary=row["result_summary"],
            error=row["error"],
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _integration_patch_from_row(row: Any) -> IntegrationPatchRow:
        raw = row["conflict_paths_json"] or "[]"
        try:
            paths = json.loads(raw)
        except json.JSONDecodeError:
            paths = []
        if not isinstance(paths, list):
            paths = []
        keys = row.keys() if hasattr(row, "keys") else []
        file_raw = row["file_changes_json"] if "file_changes_json" in keys else None
        try:
            file_changes = json.loads(file_raw) if file_raw else []
        except (TypeError, json.JSONDecodeError):
            file_changes = []
        if not isinstance(file_changes, list):
            file_changes = []
        validation = (
            row["validation_status"]
            if "validation_status" in keys and row["validation_status"]
            else "UNVALIDATED"
        )
        return IntegrationPatchRow(
            id=row["id"],
            integration_run_id=row["integration_run_id"],
            tenant_id=int(row["tenant_id"]),
            agent_execution_id=row["agent_execution_id"],
            platform_task_id=row["platform_task_id"],
            role=row["role"],
            patch_ref=row["patch_ref"],
            status=row["status"],
            conflict_paths=[str(p) for p in paths],
            notes=row["notes"],
            apply_mode=row["apply_mode"] if "apply_mode" in keys else None,
            content_sha256=row["content_sha256"] if "content_sha256" in keys else None,
            validation_status=str(validation),
            base_sha=row["base_sha"] if "base_sha" in keys else None,
            file_changes=[str(p) for p in file_changes],
            attempt_id=row["attempt_id"] if "attempt_id" in keys else None,
            attempt_generation=(
                int(row["attempt_generation"])
                if "attempt_generation" in keys and row["attempt_generation"] is not None
                else None
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _delivery_record_from_row(row: Any) -> DeliveryRecordRow:
        created_by = row["created_by"]
        raw = row["detail_json"] or "{}"
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        return DeliveryRecordRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            integration_run_id=row["integration_run_id"],
            orchestration_run_id=row["orchestration_run_id"],
            repository=row["repository"],
            status=row["status"],
            delivery_kind=row["delivery_kind"] or "draft_pr",
            branch=row["branch"],
            pull_request_url=row["pull_request_url"],
            summary=row["summary"],
            detail=detail,
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _quality_run_from_row(row: Any) -> QualityRunRow:
        created_by = row["created_by"]
        raw = row["detail_json"] or "{}"
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        rc = row["returncode"]
        return QualityRunRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            integration_run_id=row["integration_run_id"],
            status=row["status"],
            command=row["command"],
            returncode=None if rc is None else int(rc),
            output=row["output"],
            detail=detail,
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _workflow_definition_from_row(row: Any) -> WorkflowDefinitionRow:
        created_by = row["created_by"]
        return WorkflowDefinitionRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _workflow_version_from_row(row: Any) -> WorkflowVersionRow:
        created_by = row["created_by"]
        raw = row["schema_json"] or "{}"
        try:
            schema = json.loads(raw)
        except json.JSONDecodeError:
            schema = {}
        if not isinstance(schema, dict):
            schema = {}
        return WorkflowVersionRow(
            id=row["id"],
            definition_id=row["definition_id"],
            tenant_id=int(row["tenant_id"]),
            version_no=int(row["version_no"]),
            schema=schema,
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
        )

    @staticmethod
    def _workflow_run_from_row(row: Any) -> WorkflowRunRow:
        created_by = row["created_by"]
        raw = row["detail_json"] or "{}"
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        return WorkflowRunRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            definition_id=row["definition_id"],
            version_id=row["version_id"],
            orchestration_run_id=row["orchestration_run_id"],
            status=row["status"],
            current_step_id=row["current_step_id"],
            error=row["error"],
            detail=detail,
            created_by=None if created_by is None else int(created_by),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _workflow_step_from_row(row: Any) -> WorkflowStepRow:
        raw = row["detail_json"] or "{}"
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        return WorkflowStepRow(
            id=row["id"],
            run_id=row["run_id"],
            tenant_id=int(row["tenant_id"]),
            node_id=row["node_id"],
            kind=row["kind"],
            sort_order=int(row["sort_order"] or 0),
            status=row["status"],
            assignment_id=row["assignment_id"],
            agent_instance_id=row["agent_instance_id"],
            detail=detail,
            error=row["error"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


    @staticmethod
    def _skill_from_row(row: Any) -> SkillRow:
        created_by = row["created_by"]
        return SkillRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            source=row["source"] or "manual",
            source_ref=row["source_ref"],
            enabled=bool(row["enabled"]),
            builtin=bool(row["builtin"]),
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _skill_version_from_row(row: Any) -> SkillVersionRow:
        created_by = row["created_by"]
        return SkillVersionRow(
            id=row["id"],
            skill_id=row["skill_id"],
            tenant_id=int(row["tenant_id"]),
            version_no=int(row["version_no"]),
            status=row["status"],
            content=row["content"] or "",
            checksum=row["checksum"] or "",
            scan_status=row["scan_status"] or "PENDING",
            scan_notes=row["scan_notes"],
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
        )

    @staticmethod
    def _skill_grant_from_row(row: Any) -> SkillGrantRow:
        created_by = row["created_by"]
        return SkillGrantRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            skill_id=row["skill_id"],
            template_id=row["template_id"] or "",
            created_by=None if created_by is None else int(created_by),
            created_at=row["created_at"],
        )


    @staticmethod
    def _repo_from_row(row: Any) -> RepoRow:
        keys = row.keys() if hasattr(row, "keys") else []
        project_raw = row["project_id"] if "project_id" in keys else None
        return RepoRow(
            id=int(row["id"]),
            tenant_id=int(row["tenant_id"]),
            project_id=None if project_raw is None else int(project_raw),
            installation_id=int(row["installation_id"]),
            full_name=row["full_name"],
            private=bool(row["private"]),
            enabled=bool(row["enabled"]),
            default_branch=row["default_branch"],
        )

    @staticmethod
    def _task_from_row(row: Any) -> TaskRow:
        keys = row.keys() if hasattr(row, "keys") else []
        return TaskRow(
            id=str(row["id"]),
            tenant_id=int(row["tenant_id"]),
            repository=row["repository"],
            issue_number=row["issue_number"],
            issue_title=row["issue_title"],
            mode=row["mode"],
            status=row["status"],
            queue_job_id=row["queue_job_id"],
            delivery_id=row["delivery_id"],
            attempts=int(row["attempts"]),
            max_attempts=int(row["max_attempts"]),
            last_error=row["last_error"],
            reason=row["reason"],
            client_payload_json=row["client_payload_json"],
            github_run_id=(
                int(row["github_run_id"])
                if "github_run_id" in keys and row["github_run_id"] is not None
                else None
            ),
            github_run_url=(
                row["github_run_url"] if "github_run_url" in keys else None
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _attempt_from_row(row: Any) -> TaskAttemptRow:
        return TaskAttemptRow(
            id=int(row["id"]),
            task_id=str(row["task_id"]),
            attempt_no=int(row["attempt_no"]),
            status=row["status"],
            error=row["error"],
            created_at=row["created_at"],
            finished_at=row["finished_at"],
        )

    @staticmethod
    def _artifact_from_row(row: Any) -> TaskArtifactRow:
        return TaskArtifactRow(
            id=int(row["id"]),
            task_id=str(row["task_id"]),
            attempt_id=int(row["attempt_id"]),
            kind=row["kind"],
            path=row["path"],
            content_type=row["content_type"],
            bytes=int(row["bytes"]),
            created_at=row["created_at"],
        )

    def upsert_task(
        self,
        *,
        id: str,
        tenant_id: int,
        repository: str,
        issue_number: int | None,
        issue_title: str | None,
        mode: str | None,
        status: str,
        queue_job_id: str,
        delivery_id: str | None,
        attempts: int,
        max_attempts: int,
        last_error: str | None,
        reason: str | None,
        client_payload: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> TaskRow:
        now = _iso(_utc_now())
        payload_json = (
            json.dumps(client_payload, ensure_ascii=False)
            if client_payload is not None
            else None
        )
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (id,)
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE tasks SET tenant_id=?, repository=?, issue_number=?, "
                    "issue_title=?, mode=?, status=?, queue_job_id=?, delivery_id=?, "
                    "attempts=?, max_attempts=?, last_error=?, reason=?, "
                    "client_payload_json=COALESCE(?, client_payload_json), updated_at=? "
                    "WHERE id=?",
                    (
                        tenant_id,
                        repository,
                        issue_number,
                        issue_title,
                        mode,
                        status,
                        queue_job_id,
                        delivery_id,
                        attempts,
                        max_attempts,
                        last_error,
                        reason,
                        payload_json,
                        now,
                        id,
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO tasks "
                    "(id, tenant_id, repository, issue_number, issue_title, mode, status, "
                    "queue_job_id, delivery_id, attempts, max_attempts, last_error, reason, "
                    "client_payload_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        id,
                        tenant_id,
                        repository,
                        issue_number,
                        issue_title,
                        mode,
                        status,
                        queue_job_id,
                        delivery_id,
                        attempts,
                        max_attempts,
                        last_error,
                        reason,
                        payload_json,
                        created_at or now,
                        now,
                    ),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (id,)).fetchone()
        return self._task_from_row(row)

    def get_task(self, *, tenant_id: int, task_id: str) -> TaskRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND tenant_id = ?",
                (task_id, tenant_id),
            ).fetchone()
        return None if row is None else self._task_from_row(row)

    def get_task_by_id(self, task_id: str) -> TaskRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return None if row is None else self._task_from_row(row)

    def list_tasks(
        self,
        *,
        tenant_id: int,
        status: str | None = None,
        q: str | None = None,
        limit: int = 100,
    ) -> list[TaskRow]:
        limit = max(1, min(int(limit), 500))
        sql = "SELECT * FROM tasks WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if status and status != "all":
            sql += " AND status = ?"
            params.append(status)
        if q and q.strip():
            needle = f"%{q.strip().lower()}%"
            sql += (
                " AND (lower(id) LIKE ? OR lower(repository) LIKE ? "
                "OR lower(COALESCE(issue_title, '')) LIKE ? "
                "OR lower(COALESCE(mode, '')) LIKE ? "
                "OR CAST(COALESCE(issue_number, -1) AS TEXT) LIKE ?)"
            )
            params.extend([needle, needle, needle, needle, needle])
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._task_from_row(r) for r in rows]

    def count_tasks_by_status(self, *, tenant_id: int) -> dict[str, int]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks WHERE tenant_id = ? "
                "GROUP BY status",
                (tenant_id,),
            ).fetchall()
        return {str(r["status"]): int(r["n"]) for r in rows}

    def task_stats_by_repository(
        self, *, tenant_id: int
    ) -> dict[str, dict[str, Any]]:
        """Per-repository task counters for the workspace console."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT repository, COUNT(*) AS task_count, "
                "SUM(CASE WHEN status IN ('pending','queued','running','retrying') "
                "THEN 1 ELSE 0 END) AS active_task_count, "
                "MAX(updated_at) AS last_task_at "
                "FROM tasks WHERE tenant_id = ? GROUP BY repository",
                (tenant_id,),
            ).fetchall()
        stats: dict[str, dict[str, Any]] = {}
        for row in rows:
            repository = str(row["repository"] or "")
            if not repository:
                continue
            stats[repository] = {
                "task_count": int(row["task_count"] or 0),
                "active_task_count": int(row["active_task_count"] or 0),
                "last_task_at": row["last_task_at"],
            }
        return stats

    def set_task_github_run(
        self,
        *,
        task_id: str,
        github_run_id: int | None,
        github_run_url: str | None,
    ) -> TaskRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET github_run_id=?, github_run_url=?, updated_at=? WHERE id=?",
                (github_run_id, github_run_url, now, task_id),
            )
            conn.commit()
            if cur.rowcount <= 0:
                return None
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return None if row is None else self._task_from_row(row)

    def update_task_status(
        self,
        *,
        task_id: str,
        status: str,
        last_error: str | None = None,
        reason: str | None = None,
        attempts: int | None = None,
    ) -> TaskRow | None:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE tasks SET status=?, last_error=?, reason=?, attempts=?, updated_at=? "
                "WHERE id=?",
                (
                    status,
                    last_error if last_error is not None else row["last_error"],
                    reason if reason is not None else row["reason"],
                    attempts if attempts is not None else row["attempts"],
                    now,
                    task_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return self._task_from_row(row)

    def create_task_attempt(
        self,
        *,
        task_id: str,
        attempt_no: int,
        status: str,
        error: str | None = None,
        finished: bool = False,
    ) -> TaskAttemptRow:
        now = _iso(_utc_now())
        finished_at = now if finished else None
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM task_attempts WHERE task_id = ? AND attempt_no = ?",
                (task_id, attempt_no),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE task_attempts SET status=?, error=?, "
                    "finished_at=COALESCE(?, finished_at) WHERE id=?",
                    (status, error, finished_at, existing["id"]),
                )
                row_id = int(existing["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO task_attempts "
                    "(task_id, attempt_no, status, error, created_at, finished_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (task_id, attempt_no, status, error, now, finished_at),
                )
                row_id = int(cur.lastrowid)
            conn.commit()
            row = conn.execute(
                "SELECT * FROM task_attempts WHERE id = ?", (row_id,)
            ).fetchone()
        return self._attempt_from_row(row)

    def list_task_attempts(self, task_id: str) -> list[TaskAttemptRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_attempts WHERE task_id = ? ORDER BY attempt_no ASC",
                (task_id,),
            ).fetchall()
        return [self._attempt_from_row(r) for r in rows]

    def get_latest_attempt(self, task_id: str) -> TaskAttemptRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM task_attempts WHERE task_id = ? "
                "ORDER BY attempt_no DESC LIMIT 1",
                (task_id,),
            ).fetchone()
        return None if row is None else self._attempt_from_row(row)

    def upsert_task_artifact(
        self,
        *,
        task_id: str,
        attempt_id: int,
        kind: str,
        path: str,
        content_type: str,
        bytes_count: int,
    ) -> TaskArtifactRow:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM task_artifacts WHERE attempt_id = ? AND kind = ?",
                (attempt_id, kind),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE task_artifacts SET path=?, content_type=?, bytes=?, created_at=? "
                    "WHERE id=?",
                    (path, content_type, bytes_count, now, existing["id"]),
                )
                row_id = int(existing["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO task_artifacts "
                    "(task_id, attempt_id, kind, path, content_type, bytes, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (task_id, attempt_id, kind, path, content_type, bytes_count, now),
                )
                row_id = int(cur.lastrowid)
            conn.commit()
            row = conn.execute(
                "SELECT * FROM task_artifacts WHERE id = ?", (row_id,)
            ).fetchone()
        return self._artifact_from_row(row)

    def list_task_artifacts(self, task_id: str) -> list[TaskArtifactRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_artifacts WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()
        return [self._artifact_from_row(r) for r in rows]

    def get_task_artifact(
        self, *, task_id: str, kind: str, attempt_id: int | None = None
    ) -> TaskArtifactRow | None:
        with self.db.connect() as conn:
            if attempt_id is not None:
                row = conn.execute(
                    "SELECT * FROM task_artifacts WHERE task_id = ? AND kind = ? "
                    "AND attempt_id = ?",
                    (task_id, kind, attempt_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT a.* FROM task_artifacts a "
                    "JOIN task_attempts t ON t.id = a.attempt_id "
                    "WHERE a.task_id = ? AND a.kind = ? "
                    "ORDER BY t.attempt_no DESC LIMIT 1",
                    (task_id, kind),
                ).fetchone()
        return None if row is None else self._artifact_from_row(row)

    @staticmethod
    def _provider_from_row(row: Any) -> ProviderConfigRow:
        return ProviderConfigRow(
            id=int(row["id"]),
            tenant_id=int(row["tenant_id"]),
            provider=row["provider"] or "deepseek",
            api_base_url=row["api_base_url"],
            api_key_encrypted=row["api_key_encrypted"],
            model=row["model"],
            fallback_models_json=row["fallback_models_json"],
            mode_models_json=row["mode_models_json"],
            cost_limit=row["cost_limit"],
            daily_cost_limit=row["daily_cost_limit"],
            max_steps=row["max_steps"],
            timeout_seconds=row["timeout_seconds"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            agent_backend=row["agent_backend"],
        )

    def get_provider_config(self, tenant_id: int) -> ProviderConfigRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM provider_configs WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()
        return None if row is None else self._provider_from_row(row)

    def upsert_provider_config(
        self,
        *,
        tenant_id: int,
        provider: str = "deepseek",
        api_base_url: str | None = None,
        api_key_encrypted: str | None = None,
        clear_api_key: bool = False,
        keep_api_key: bool = False,
        model: str | None = None,
        fallback_models_json: str | None = None,
        mode_models_json: str | None = None,
        cost_limit: float | None = None,
        daily_cost_limit: float | None = None,
        max_steps: int | None = None,
        timeout_seconds: int | None = None,
        agent_backend: str | None = None,
    ) -> ProviderConfigRow:
        now = _iso(_utc_now())
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM provider_configs WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()
            if existing:
                if keep_api_key:
                    key_value = existing["api_key_encrypted"]
                elif clear_api_key:
                    key_value = None
                else:
                    key_value = api_key_encrypted
                conn.execute(
                    "UPDATE provider_configs SET provider=?, api_base_url=?, "
                    "api_key_encrypted=?, model=?, fallback_models_json=?, mode_models_json=?, "
                    "cost_limit=?, daily_cost_limit=?, max_steps=?, timeout_seconds=?, "
                    "agent_backend=?, updated_at=? WHERE tenant_id=?",
                    (
                        provider,
                        api_base_url,
                        key_value,
                        model,
                        fallback_models_json,
                        mode_models_json,
                        cost_limit,
                        daily_cost_limit,
                        max_steps,
                        timeout_seconds,
                        agent_backend,
                        now,
                        tenant_id,
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO provider_configs "
                    "(tenant_id, provider, api_base_url, api_key_encrypted, model, "
                    "fallback_models_json, mode_models_json, cost_limit, daily_cost_limit, "
                    "max_steps, timeout_seconds, agent_backend, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tenant_id,
                        provider,
                        api_base_url,
                        None if clear_api_key else api_key_encrypted,
                        model,
                        fallback_models_json,
                        mode_models_json,
                        cost_limit,
                        daily_cost_limit,
                        max_steps,
                        timeout_seconds,
                        agent_backend,
                        now,
                        now,
                    ),
                )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM provider_configs WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()
        return self._provider_from_row(row)

    @staticmethod
    def _audit_from_row(row: Any, *, actor_login: str | None = None) -> AuditLogRow:
        detail = None
        raw = row["detail_json"]
        if raw:
            try:
                parsed = json.loads(raw)
                detail = parsed if isinstance(parsed, dict) else {"value": parsed}
            except json.JSONDecodeError:
                detail = {"raw": raw}
        login = actor_login
        if login is None:
            try:
                login = row["actor_login"]
            except (KeyError, IndexError):
                login = None
        correlation_id = None
        try:
            correlation_id = row["correlation_id"]
        except (KeyError, IndexError):
            correlation_id = None
        return AuditLogRow(
            id=int(row["id"]),
            tenant_id=int(row["tenant_id"]),
            user_id=int(row["user_id"]) if row["user_id"] is not None else None,
            action=row["action"],
            resource_type=row["resource_type"],
            resource_id=row["resource_id"],
            detail=detail,
            created_at=row["created_at"],
            actor_login=login,
            correlation_id=correlation_id,
        )

    def insert_audit_log(
        self,
        *,
        tenant_id: int,
        action: str,
        user_id: int | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        detail: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> AuditLogRow:
        now = _iso(_utc_now())
        detail_json = (
            json.dumps(detail, ensure_ascii=False) if detail is not None else None
        )
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO audit_logs "
                "(tenant_id, user_id, action, resource_type, resource_id, detail_json, "
                "correlation_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tenant_id,
                    user_id,
                    action,
                    resource_type,
                    resource_id,
                    detail_json,
                    correlation_id,
                    now,
                ),
            )
            conn.commit()
            row_id = int(cur.lastrowid)
            row = conn.execute(
                "SELECT a.*, u.login AS actor_login FROM audit_logs a "
                "LEFT JOIN users u ON u.id = a.user_id WHERE a.id = ?",
                (row_id,),
            ).fetchone()
        return self._audit_from_row(row)

    def list_audit_logs(
        self,
        *,
        tenant_id: int,
        action: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        correlation_id: str | None = None,
        q: str | None = None,
        limit: int = 100,
    ) -> list[AuditLogRow]:
        limit = max(1, min(int(limit), 500))
        sql = (
            "SELECT a.*, u.login AS actor_login FROM audit_logs a "
            "LEFT JOIN users u ON u.id = a.user_id "
            "WHERE a.tenant_id = ?"
        )
        params: list[Any] = [tenant_id]
        if action and action.strip() and action != "all":
            sql += " AND a.action = ?"
            params.append(action.strip())
        if resource_type and resource_type.strip():
            sql += " AND a.resource_type = ?"
            params.append(resource_type.strip())
        if resource_id and resource_id.strip():
            sql += " AND a.resource_id = ?"
            params.append(resource_id.strip())
        if correlation_id and correlation_id.strip():
            sql += " AND a.correlation_id = ?"
            params.append(correlation_id.strip())
        if q and q.strip():
            like = f"%{q.strip()}%"
            sql += (
                " AND (a.action LIKE ? OR IFNULL(a.resource_type,'') LIKE ? "
                "OR IFNULL(a.resource_id,'') LIKE ? OR IFNULL(a.correlation_id,'') LIKE ? "
                "OR IFNULL(a.detail_json,'') LIKE ? OR IFNULL(u.login,'') LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])
        sql += " ORDER BY a.id DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._audit_from_row(r) for r in rows]

    @staticmethod
    def _usage_from_row(row: Any) -> UsageRecordRow:
        detail = None
        raw = row["detail_json"]
        if raw:
            try:
                parsed = json.loads(raw)
                detail = parsed if isinstance(parsed, dict) else {"value": parsed}
            except json.JSONDecodeError:
                detail = {"raw": raw}
        return UsageRecordRow(
            id=row["id"],
            tenant_id=int(row["tenant_id"]),
            recorded_at=row["recorded_at"],
            cost_usd=float(row["cost_usd"] or 0),
            api_calls=int(row["api_calls"]) if row["api_calls"] is not None else None,
            model_name=row["model_name"],
            mode=row["mode"],
            repository=row["repository"],
            task_id=row["task_id"],
            attempt_id=int(row["attempt_id"]) if row["attempt_id"] is not None else None,
            agent_execution_id=row["agent_execution_id"],
            agent_instance_id=row["agent_instance_id"],
            project_id=int(row["project_id"]) if row["project_id"] is not None else None,
            correlation_id=row["correlation_id"],
            source=row["source"] or "artifact",
            detail=detail,
        )

    def insert_usage_record(
        self,
        *,
        tenant_id: int,
        cost_usd: float,
        api_calls: int | None = None,
        model_name: str | None = None,
        mode: str | None = None,
        repository: str | None = None,
        task_id: str | None = None,
        attempt_id: int | None = None,
        agent_execution_id: str | None = None,
        agent_instance_id: str | None = None,
        project_id: int | None = None,
        correlation_id: str | None = None,
        source: str = "artifact",
        detail: dict[str, Any] | None = None,
        recorded_at: str | None = None,
    ) -> UsageRecordRow:
        now = recorded_at or _iso(_utc_now())
        usage_id = f"usage_{secrets.token_hex(8)}"
        detail_json = (
            json.dumps(detail, ensure_ascii=False) if detail is not None else None
        )
        with self.db.connect() as conn:
            if task_id is not None:
                existing = conn.execute(
                    "SELECT * FROM usage_records WHERE tenant_id=? AND task_id=? "
                    "AND IFNULL(attempt_id, -1)=IFNULL(?, -1) AND source=?",
                    (tenant_id, task_id, attempt_id, source),
                ).fetchone()
                if existing is not None:
                    return self._usage_from_row(existing)
            conn.execute(
                "INSERT INTO usage_records "
                "(id, tenant_id, recorded_at, cost_usd, api_calls, model_name, mode, "
                "repository, task_id, attempt_id, agent_execution_id, agent_instance_id, "
                "project_id, correlation_id, source, detail_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    usage_id,
                    tenant_id,
                    now,
                    float(cost_usd),
                    api_calls,
                    model_name,
                    mode,
                    repository,
                    task_id,
                    attempt_id,
                    agent_execution_id,
                    agent_instance_id,
                    project_id,
                    correlation_id,
                    source,
                    detail_json,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM usage_records WHERE id = ?", (usage_id,)
            ).fetchone()
        return self._usage_from_row(row)

    def list_usage_records(
        self,
        *,
        tenant_id: int,
        since: str | None = None,
        task_id: str | None = None,
        limit: int = 100,
    ) -> list[UsageRecordRow]:
        limit = max(1, min(int(limit), 500))
        sql = "SELECT * FROM usage_records WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if since:
            sql += " AND recorded_at >= ?"
            params.append(since)
        if task_id:
            sql += " AND task_id = ?"
            params.append(task_id)
        sql += " ORDER BY recorded_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._usage_from_row(r) for r in rows]

    def sum_usage_usd(
        self, *, tenant_id: int, since: str | None = None
    ) -> float:
        sql = "SELECT COALESCE(SUM(cost_usd), 0) AS total FROM usage_records WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]
        if since:
            sql += " AND recorded_at >= ?"
            params.append(since)
        with self.db.connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return float(row["total"] or 0)
