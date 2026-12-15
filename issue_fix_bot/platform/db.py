from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  github_id INTEGER NOT NULL UNIQUE,
  login TEXT NOT NULL,
  name TEXT,
  avatar_url TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tenants (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memberships (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'owner',
  created_at TEXT NOT NULL,
  UNIQUE(tenant_id, user_id)
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS oauth_states (
  state TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  next_path TEXT
);

CREATE TABLE IF NOT EXISTS github_installations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  installation_id INTEGER NOT NULL UNIQUE,
  account_login TEXT,
  account_type TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, slug)
);

CREATE TABLE IF NOT EXISTS repositories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  installation_id INTEGER NOT NULL,
  full_name TEXT NOT NULL,
  private INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  default_branch TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, full_name)
);

CREATE TABLE IF NOT EXISTS requirements (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  repository TEXT,
  title TEXT NOT NULL,
  description TEXT,
  req_type TEXT NOT NULL DEFAULT 'Feature',
  priority TEXT NOT NULL DEFAULT 'medium',
  status TEXT NOT NULL DEFAULT 'NEW',
  source_type TEXT NOT NULL DEFAULT 'platform',
  source_external_id TEXT,
  source_url TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_contexts (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  repository TEXT,
  status TEXT NOT NULL DEFAULT 'empty',
  current_version_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, project_id, repository)
);

CREATE TABLE IF NOT EXISTS context_versions (
  id TEXT PRIMARY KEY,
  context_id TEXT NOT NULL REFERENCES project_contexts(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'DRAFT',
  commit_sha TEXT,
  scanner_version TEXT,
  package_json TEXT NOT NULL,
  sources_json TEXT,
  notes TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  confirmed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  confirmed_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(context_id, version_no)
);

CREATE TABLE IF NOT EXISTS development_plans (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  requirement_id TEXT REFERENCES requirements(id) ON DELETE SET NULL,
  context_version_id TEXT,
  title TEXT NOT NULL,
  goal TEXT,
  scope TEXT,
  tech_approach TEXT,
  risk_level TEXT NOT NULL DEFAULT 'medium',
  risk_reason TEXT,
  risk_confidence REAL,
  policy_decision TEXT NOT NULL DEFAULT 'REQUIRE_APPROVAL',
  policy_evidence_json TEXT,
  status TEXT NOT NULL DEFAULT 'DRAFT',
  version_no INTEGER NOT NULL DEFAULT 1,
  estimated_cost_usd REAL,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_tasks (
  id TEXT PRIMARY KEY,
  plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  description TEXT,
  acceptance TEXT,
  suggested_role TEXT,
  depends_on_json TEXT,
  affected_paths_json TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'TODO',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
  plan_version_no INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING',
  risk_level TEXT NOT NULL,
  action_summary TEXT,
  policy_decision TEXT NOT NULL,
  rationale TEXT,
  decision_reason TEXT,
  decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  decided_at TEXT,
  expires_at TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_templates (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  role TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  builtin INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, slug)
);

CREATE TABLE IF NOT EXISTS agent_template_versions (
  id TEXT PRIMARY KEY,
  template_id TEXT NOT NULL REFERENCES agent_templates(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE',
  prompt TEXT,
  model TEXT,
  capabilities_json TEXT,
  tools_json TEXT,
  max_steps INTEGER,
  timeout_seconds INTEGER,
  cost_limit REAL,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(template_id, version_no)
);

CREATE TABLE IF NOT EXISTS agent_instances (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  plan_id TEXT,
  plan_task_id TEXT,
  template_id TEXT NOT NULL REFERENCES agent_templates(id) ON DELETE CASCADE,
  template_version_id TEXT NOT NULL REFERENCES agent_template_versions(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'CREATED',
  prompt_override TEXT,
  model_override TEXT,
  max_concurrent_assignments INTEGER NOT NULL DEFAULT 1,
  running_assignment_count INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orchestration_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
  requirement_id TEXT,
  trace_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'CREATED',
  team_plan_json TEXT,
  replan_count INTEGER NOT NULL DEFAULT 0,
  max_agents INTEGER NOT NULL DEFAULT 8,
  max_replans INTEGER NOT NULL DEFAULT 3,
  max_concurrency INTEGER NOT NULL DEFAULT 3,
  last_error TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orchestration_assignments (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES orchestration_runs(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  plan_task_id TEXT,
  agent_instance_id TEXT REFERENCES agent_instances(id) ON DELETE SET NULL,
  template_id TEXT,
  role TEXT,
  parallel_group INTEGER NOT NULL DEFAULT 0,
  depends_on_json TEXT,
  status TEXT NOT NULL DEFAULT 'PENDING',
  sort_order INTEGER NOT NULL DEFAULT 0,
  priority INTEGER NOT NULL DEFAULT 0,
  required_capabilities_json TEXT,
  retry_count INTEGER NOT NULL DEFAULT 0,
  max_retries INTEGER NOT NULL DEFAULT 2,
  failure_reason TEXT,
  dispatch_attempt_id TEXT,
  queue_job_id TEXT,
  platform_task_id TEXT,
  completion_execution_id TEXT,
  concurrency_released INTEGER NOT NULL DEFAULT 0,
  started_at TEXT,
  queued_at TEXT,
  completed_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orchestration_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL REFERENCES orchestration_runs(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  message TEXT,
  detail_json TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_executions (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  agent_instance_id TEXT NOT NULL REFERENCES agent_instances(id) ON DELETE CASCADE,
  orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
  assignment_id TEXT REFERENCES orchestration_assignments(id) ON DELETE SET NULL,
  platform_task_id TEXT,
  queue_job_id TEXT,
  repository TEXT,
  mode TEXT,
  status TEXT NOT NULL DEFAULT 'QUEUED',
  adapter TEXT NOT NULL DEFAULT 'issue_fix_bot.cli',
  error TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sandbox_instances (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  agent_execution_id TEXT REFERENCES agent_executions(id) ON DELETE SET NULL,
  platform_task_id TEXT,
  lease_id TEXT,
  mode TEXT NOT NULL DEFAULT 'local',
  status TEXT NOT NULL DEFAULT 'ALLOCATED',
  repository TEXT,
  workspace_path TEXT,
  image TEXT,
  hardening_json TEXT,
  error TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  released_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- B3.0 Docker Sandbox foundation (contracts/schema only; no real Docker tools)
CREATE TABLE IF NOT EXISTS execution_attempts (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  execution_id TEXT NOT NULL REFERENCES agent_executions(id) ON DELETE CASCADE,
  attempt_generation INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'PENDING',
  provision_lease_owner TEXT,
  provision_lease_until TEXT,
  scanner_claim_owner TEXT,
  scanner_claim_until TEXT,
  bound_container_id TEXT,
  tools_armed INTEGER NOT NULL DEFAULT 0,
  workspace_key TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(execution_id, attempt_generation)
);

CREATE TABLE IF NOT EXISTS tool_operations (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  attempt_id TEXT NOT NULL REFERENCES execution_attempts(id) ON DELETE CASCADE,
  attempt_generation INTEGER NOT NULL,
  workspace_key TEXT,
  op_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING',
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS execution_outbox (
  id TEXT PRIMARY KEY,
  idempotency_key TEXT NOT NULL UNIQUE,
  delivery_id TEXT NOT NULL,
  execution_id TEXT NOT NULL REFERENCES agent_executions(id) ON DELETE CASCADE,
  attempt_id TEXT REFERENCES execution_attempts(id) ON DELETE SET NULL,
  attempt_generation INTEGER,
  purpose TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  queue_job_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dispatcher_singleton (
  id TEXT PRIMARY KEY CHECK (id = 'default'),
  owner TEXT,
  fence_token INTEGER NOT NULL DEFAULT 0,
  lease_until TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
  workspace_key TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'WRITABLE',
  sandbox_instance_id TEXT REFERENCES sandbox_instances(id) ON DELETE SET NULL,
  path TEXT,
  dirty_reason TEXT,
  recovery_notes TEXT,
  active_apply_operation_id TEXT,
  active_agent_write_op_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS apply_operations (
  id TEXT PRIMARY KEY,
  workspace_key TEXT NOT NULL REFERENCES workspaces(workspace_key) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  execution_id TEXT REFERENCES agent_executions(id) ON DELETE SET NULL,
  attempt_id TEXT REFERENCES execution_attempts(id) ON DELETE SET NULL,
  attempt_generation INTEGER,
  owner TEXT,
  status TEXT NOT NULL DEFAULT 'CLAIMED',
  lease_until TEXT,
  artifact_id TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_execution_attempts_execution
  ON execution_attempts(execution_id, attempt_generation DESC);
CREATE INDEX IF NOT EXISTS idx_execution_attempts_tenant
  ON execution_attempts(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_operations_attempt
  ON tool_operations(attempt_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_operations_workspace
  ON tool_operations(workspace_key, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_execution_outbox_delivery
  ON execution_outbox(delivery_id);
CREATE INDEX IF NOT EXISTS idx_execution_outbox_status
  ON execution_outbox(status, updated_at);
CREATE INDEX IF NOT EXISTS idx_workspaces_tenant
  ON workspaces(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_apply_operations_workspace
  ON apply_operations(workspace_key, created_at DESC);

CREATE TABLE IF NOT EXISTS integration_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
  plan_id TEXT,
  repository TEXT,
  status TEXT NOT NULL DEFAULT 'CREATED',
  base_sha TEXT,
  result_summary TEXT,
  error TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integration_patches (
  id TEXT PRIMARY KEY,
  integration_run_id TEXT NOT NULL REFERENCES integration_runs(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  agent_execution_id TEXT,
  platform_task_id TEXT,
  role TEXT,
  patch_ref TEXT,
  status TEXT NOT NULL DEFAULT 'PENDING',
  conflict_paths_json TEXT,
  notes TEXT,
  apply_mode TEXT,
  content_sha256 TEXT,
  validation_status TEXT NOT NULL DEFAULT 'UNVALIDATED',
  base_sha TEXT,
  file_changes_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_records (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  integration_run_id TEXT REFERENCES integration_runs(id) ON DELETE SET NULL,
  orchestration_run_id TEXT,
  repository TEXT,
  status TEXT NOT NULL DEFAULT 'DRAFT_READY',
  delivery_kind TEXT NOT NULL DEFAULT 'draft_pr',
  branch TEXT,
  pull_request_url TEXT,
  summary TEXT,
  detail_json TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quality_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  integration_run_id TEXT NOT NULL REFERENCES integration_runs(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'PENDING',
  command TEXT,
  returncode INTEGER,
  output TEXT,
  detail_json TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_definitions (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, slug)
);

CREATE TABLE IF NOT EXISTS workflow_versions (
  id TEXT PRIMARY KEY,
  definition_id TEXT NOT NULL REFERENCES workflow_definitions(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL,
  schema_json TEXT NOT NULL,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(definition_id, version_no)
);

CREATE TABLE IF NOT EXISTS workflow_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  definition_id TEXT NOT NULL REFERENCES workflow_definitions(id) ON DELETE CASCADE,
  version_id TEXT NOT NULL REFERENCES workflow_versions(id) ON DELETE CASCADE,
  orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'CREATED',
  current_step_id TEXT,
  error TEXT,
  detail_json TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_steps (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  node_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'PENDING',
  assignment_id TEXT,
  agent_instance_id TEXT,
  detail_json TEXT,
  error TEXT,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skills (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  source TEXT NOT NULL DEFAULT 'manual',
  source_ref TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  builtin INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, slug)
);

CREATE TABLE IF NOT EXISTS skill_versions (
  id TEXT PRIMARY KEY,
  skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'DRAFT',
  content TEXT NOT NULL,
  checksum TEXT NOT NULL,
  scan_status TEXT NOT NULL DEFAULT 'PENDING',
  scan_notes TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(skill_id, version_no)
);

CREATE TABLE IF NOT EXISTS skill_grants (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
  template_id TEXT NOT NULL DEFAULT '',
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(tenant_id, skill_id, template_id)
);

CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  repository TEXT NOT NULL,
  issue_number INTEGER,
  issue_title TEXT,
  mode TEXT,
  status TEXT NOT NULL,
  queue_job_id TEXT NOT NULL,
  delivery_id TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  last_error TEXT,
  reason TEXT,
  client_payload_json TEXT,
  github_run_id INTEGER,
  github_run_url TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  attempt_no INTEGER NOT NULL,
  status TEXT NOT NULL,
  error TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE(task_id, attempt_no)
);

CREATE TABLE IF NOT EXISTS task_artifacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  attempt_id INTEGER NOT NULL REFERENCES task_attempts(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  content_type TEXT NOT NULL,
  bytes INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(attempt_id, kind)
);

CREATE TABLE IF NOT EXISTS provider_configs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
  provider TEXT NOT NULL DEFAULT 'deepseek',
  api_base_url TEXT,
  api_key_encrypted TEXT,
  model TEXT,
  fallback_models_json TEXT,
  mode_models_json TEXT,
  cost_limit REAL,
  daily_cost_limit REAL,
  max_steps INTEGER,
  timeout_seconds INTEGER,
  agent_backend TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  action TEXT NOT NULL,
  resource_type TEXT,
  resource_id TEXT,
  detail_json TEXT,
  correlation_id TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_records (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  recorded_at TEXT NOT NULL,
  cost_usd REAL NOT NULL DEFAULT 0,
  api_calls INTEGER,
  model_name TEXT,
  mode TEXT,
  repository TEXT,
  task_id TEXT,
  attempt_id INTEGER,
  agent_execution_id TEXT,
  agent_instance_id TEXT,
  project_id INTEGER,
  correlation_id TEXT,
  source TEXT NOT NULL DEFAULT 'artifact',
  detail_json TEXT,
  UNIQUE(tenant_id, task_id, attempt_id, source)
);

CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_projects_tenant ON projects(tenant_id);
CREATE INDEX IF NOT EXISTS idx_repos_tenant ON repositories(tenant_id);
CREATE INDEX IF NOT EXISTS idx_repos_project ON repositories(project_id);
CREATE INDEX IF NOT EXISTS idx_requirements_tenant ON requirements(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_requirements_project ON requirements(project_id, status);
CREATE INDEX IF NOT EXISTS idx_requirements_source ON requirements(tenant_id, source_type, source_external_id);
CREATE INDEX IF NOT EXISTS idx_project_contexts_tenant ON project_contexts(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_project_contexts_project ON project_contexts(project_id);
CREATE INDEX IF NOT EXISTS idx_context_versions_context ON context_versions(context_id, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_development_plans_tenant ON development_plans(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_development_plans_project ON development_plans(project_id, status);
CREATE INDEX IF NOT EXISTS idx_plan_tasks_plan ON plan_tasks(plan_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_decisions_tenant ON decisions(tenant_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_plan ON decisions(plan_id);
CREATE INDEX IF NOT EXISTS idx_agent_templates_tenant ON agent_templates(tenant_id, enabled);
CREATE INDEX IF NOT EXISTS idx_agent_template_versions_tpl ON agent_template_versions(template_id, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_agent_instances_tenant ON agent_instances(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_orchestration_runs_tenant ON orchestration_runs(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_orchestration_runs_plan ON orchestration_runs(plan_id);
CREATE INDEX IF NOT EXISTS idx_orchestration_assignments_run ON orchestration_assignments(run_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_orchestration_events_run ON orchestration_events(run_id, id);
CREATE INDEX IF NOT EXISTS idx_agent_executions_tenant ON agent_executions(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_executions_instance ON agent_executions(agent_instance_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_executions_run ON agent_executions(orchestration_run_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sandbox_instances_tenant ON sandbox_instances(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sandbox_instances_execution ON sandbox_instances(agent_execution_id);
CREATE INDEX IF NOT EXISTS idx_integration_runs_tenant ON integration_runs(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_integration_runs_orch ON integration_runs(orchestration_run_id);
CREATE INDEX IF NOT EXISTS idx_integration_patches_run ON integration_patches(integration_run_id, created_at);
CREATE INDEX IF NOT EXISTS idx_delivery_records_tenant ON delivery_records(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_delivery_records_integration ON delivery_records(integration_run_id);
CREATE INDEX IF NOT EXISTS idx_quality_runs_tenant ON quality_runs(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_quality_runs_integration ON quality_runs(integration_run_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_workflow_definitions_tenant ON workflow_definitions(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_workflow_versions_def ON workflow_versions(definition_id, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_tenant ON workflow_runs(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_orch ON workflow_runs(orchestration_run_id);
CREATE INDEX IF NOT EXISTS idx_workflow_steps_run ON workflow_steps(run_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_skills_tenant ON skills(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_skill_versions_skill ON skill_versions(skill_id, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_skill_grants_tenant ON skill_grants(tenant_id, skill_id);
CREATE INDEX IF NOT EXISTS idx_tasks_tenant ON tasks(tenant_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_task_attempts_task ON task_attempts(task_id);
CREATE INDEX IF NOT EXISTS idx_task_artifacts_task ON task_artifacts(task_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_tenant ON audit_logs(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(tenant_id, action);
CREATE INDEX IF NOT EXISTS idx_usage_records_tenant ON usage_records(tenant_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_usage_records_task ON usage_records(tenant_id, task_id);

CREATE TABLE IF NOT EXISTS test_suites (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  key TEXT NOT NULL,
  description TEXT,
  category TEXT NOT NULL DEFAULT 'general',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, key)
);

CREATE TABLE IF NOT EXISTS test_cases (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  suite_id TEXT NOT NULL REFERENCES test_suites(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  test_type TEXT NOT NULL DEFAULT 'integration',
  priority TEXT NOT NULL DEFAULT 'P1',
  executor_key TEXT NOT NULL,
  config_json TEXT,
  required INTEGER NOT NULL DEFAULT 1,
  enabled INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, key)
);

CREATE TABLE IF NOT EXISTS test_environments (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  environment_type TEXT NOT NULL DEFAULT 'LOCAL',
  config_json TEXT,
  credential_ref TEXT,
  status TEXT NOT NULL DEFAULT 'AVAILABLE',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(tenant_id, name)
);

CREATE TABLE IF NOT EXISTS test_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  run_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'QUEUED',
  suite_id TEXT REFERENCES test_suites(id) ON DELETE SET NULL,
  case_id TEXT REFERENCES test_cases(id) ON DELETE SET NULL,
  environment_id TEXT REFERENCES test_environments(id) ON DELETE SET NULL,
  commit_sha TEXT,
  queue_job_id TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  started_at TEXT,
  finished_at TEXT,
  triggered_by TEXT,
  summary_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_case_runs (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  run_id TEXT NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
  case_id TEXT NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'QUEUED',
  attempt INTEGER NOT NULL DEFAULT 1,
  started_at TEXT,
  finished_at TEXT,
  duration_ms INTEGER,
  result_json TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_evidence (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  run_id TEXT NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
  case_run_id TEXT REFERENCES test_case_runs(id) ON DELETE SET NULL,
  evidence_type TEXT NOT NULL,
  storage_path TEXT,
  metadata_json TEXT,
  checksum TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_run_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  run_id TEXT NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
  case_run_id TEXT,
  level TEXT NOT NULL DEFAULT 'INFO',
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_test_suites_tenant ON test_suites(tenant_id, category);
CREATE INDEX IF NOT EXISTS idx_test_cases_suite ON test_cases(suite_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_test_cases_tenant ON test_cases(tenant_id, key);
CREATE INDEX IF NOT EXISTS idx_test_runs_tenant ON test_runs(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_test_case_runs_run ON test_case_runs(run_id, created_at);
CREATE INDEX IF NOT EXISTS idx_test_evidence_run ON test_evidence(run_id, created_at);
CREATE INDEX IF NOT EXISTS idx_test_run_logs_run ON test_run_logs(run_id, id);
CREATE INDEX IF NOT EXISTS idx_test_environments_tenant ON test_environments(tenant_id);
"""


def default_db_path(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "platform.sqlite3"


class PlatformDB:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            # Existing DBs may lack repositories.project_id; SCHEMA creates an
            # index on that column, so pre-migrate before executescript.
            self._ensure_repository_project_id(conn)
            self._ensure_audit_correlation_id(conn)
            conn.executescript(SCHEMA)
            self._migrate(conn)
            # REL-024: record revision ledger after idempotent inline migrate.
            from issue_fix_bot.platform.migrate import apply_tracked_migrations

            apply_tracked_migrations(conn)
            conn.commit()

    @staticmethod
    def _ensure_audit_correlation_id(conn: sqlite3.Connection) -> None:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "audit_logs" not in tables:
            return
        audit_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(audit_logs)").fetchall()
        }
        if "correlation_id" not in audit_cols:
            conn.execute("ALTER TABLE audit_logs ADD COLUMN correlation_id TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_logs_correlation "
            "ON audit_logs(tenant_id, correlation_id)"
        )

    @staticmethod
    def _ensure_repository_project_id(conn: sqlite3.Connection) -> None:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "repositories" not in tables:
            return
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              slug TEXT NOT NULL,
              name TEXT NOT NULL,
              description TEXT,
              archived INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, slug)
            )
            """
        )
        repo_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(repositories)").fetchall()
        }
        if "project_id" not in repo_cols:
            conn.execute(
                "ALTER TABLE repositories ADD COLUMN project_id INTEGER "
                "REFERENCES projects(id) ON DELETE SET NULL"
            )

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
        if "github_run_id" not in cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN github_run_id INTEGER")
        if "github_run_url" not in cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN github_run_url TEXT")

        provider_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(provider_configs)").fetchall()
        }
        if "agent_backend" not in provider_cols:
            conn.execute("ALTER TABLE provider_configs ADD COLUMN agent_backend TEXT")

        # projects + repositories.project_id (existing DBs created before P1)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              slug TEXT NOT NULL,
              name TEXT NOT NULL,
              description TEXT,
              archived INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, slug)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_projects_tenant ON projects(tenant_id)"
        )
        repo_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(repositories)").fetchall()
        }
        if "project_id" not in repo_cols:
            conn.execute(
                "ALTER TABLE repositories ADD COLUMN project_id INTEGER "
                "REFERENCES projects(id) ON DELETE SET NULL"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_repos_project ON repositories(project_id)"
        )

        # Ensure every tenant has a default project; backfill unbound repos
        from datetime import UTC, datetime

        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        tenants = conn.execute("SELECT id, name FROM tenants").fetchall()
        for tenant in tenants:
            tenant_id = int(tenant["id"])
            existing = conn.execute(
                "SELECT id FROM projects WHERE tenant_id = ? ORDER BY id ASC LIMIT 1",
                (tenant_id,),
            ).fetchone()
            if existing is None:
                cur = conn.execute(
                    "INSERT INTO projects "
                    "(tenant_id, slug, name, description, archived, created_at, updated_at) "
                    "VALUES (?, 'default', ?, ?, 0, ?, ?)",
                    (
                        tenant_id,
                        "Default",
                        f"Default project for {tenant['name']}",
                        now,
                        now,
                    ),
                )
                project_id = int(cur.lastrowid)
            else:
                project_id = int(existing["id"])
            conn.execute(
                "UPDATE repositories SET project_id = ? "
                "WHERE tenant_id = ? AND project_id IS NULL",
                (project_id, tenant_id),
            )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS requirements (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              repository TEXT,
              title TEXT NOT NULL,
              description TEXT,
              req_type TEXT NOT NULL DEFAULT 'Feature',
              priority TEXT NOT NULL DEFAULT 'medium',
              status TEXT NOT NULL DEFAULT 'NEW',
              source_type TEXT NOT NULL DEFAULT 'platform',
              source_external_id TEXT,
              source_url TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_requirements_tenant "
            "ON requirements(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_requirements_project "
            "ON requirements(project_id, status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_requirements_source "
            "ON requirements(tenant_id, source_type, source_external_id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS project_contexts (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              repository TEXT,
              status TEXT NOT NULL DEFAULT 'empty',
              current_version_id TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, project_id, repository)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS context_versions (
              id TEXT PRIMARY KEY,
              context_id TEXT NOT NULL REFERENCES project_contexts(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              version_no INTEGER NOT NULL,
              status TEXT NOT NULL DEFAULT 'DRAFT',
              commit_sha TEXT,
              scanner_version TEXT,
              package_json TEXT NOT NULL,
              sources_json TEXT,
              notes TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              confirmed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              confirmed_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(context_id, version_no)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_project_contexts_tenant "
            "ON project_contexts(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_project_contexts_project "
            "ON project_contexts(project_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_context_versions_context "
            "ON context_versions(context_id, version_no DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS development_plans (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              requirement_id TEXT REFERENCES requirements(id) ON DELETE SET NULL,
              context_version_id TEXT,
              title TEXT NOT NULL,
              goal TEXT,
              scope TEXT,
              tech_approach TEXT,
              risk_level TEXT NOT NULL DEFAULT 'medium',
              risk_reason TEXT,
              risk_confidence REAL,
              policy_decision TEXT NOT NULL DEFAULT 'REQUIRE_APPROVAL',
              policy_evidence_json TEXT,
              status TEXT NOT NULL DEFAULT 'DRAFT',
              version_no INTEGER NOT NULL DEFAULT 1,
              estimated_cost_usd REAL,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS plan_tasks (
              id TEXT PRIMARY KEY,
              plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              title TEXT NOT NULL,
              description TEXT,
              acceptance TEXT,
              suggested_role TEXT,
              depends_on_json TEXT,
              affected_paths_json TEXT,
              sort_order INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'TODO',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS decisions (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
              plan_version_no INTEGER NOT NULL,
              status TEXT NOT NULL DEFAULT 'PENDING',
              risk_level TEXT NOT NULL,
              action_summary TEXT,
              policy_decision TEXT NOT NULL,
              rationale TEXT,
              decision_reason TEXT,
              decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              decided_at TEXT,
              expires_at TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_development_plans_tenant "
            "ON development_plans(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_development_plans_project "
            "ON development_plans(project_id, status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_plan_tasks_plan "
            "ON plan_tasks(plan_id, sort_order)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_decisions_tenant "
            "ON decisions(tenant_id, status, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_decisions_plan ON decisions(plan_id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_templates (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              slug TEXT NOT NULL,
              name TEXT NOT NULL,
              description TEXT,
              role TEXT NOT NULL,
              enabled INTEGER NOT NULL DEFAULT 1,
              builtin INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, slug)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_template_versions (
              id TEXT PRIMARY KEY,
              template_id TEXT NOT NULL REFERENCES agent_templates(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              version_no INTEGER NOT NULL,
              status TEXT NOT NULL DEFAULT 'ACTIVE',
              prompt TEXT,
              model TEXT,
              capabilities_json TEXT,
              tools_json TEXT,
              max_steps INTEGER,
              timeout_seconds INTEGER,
              cost_limit REAL,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(template_id, version_no)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_instances (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
              plan_id TEXT,
              plan_task_id TEXT,
              template_id TEXT NOT NULL REFERENCES agent_templates(id) ON DELETE CASCADE,
              template_version_id TEXT NOT NULL REFERENCES agent_template_versions(id) ON DELETE CASCADE,
              name TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'CREATED',
              prompt_override TEXT,
              model_override TEXT,
              max_concurrent_assignments INTEGER NOT NULL DEFAULT 1,
              running_assignment_count INTEGER NOT NULL DEFAULT 0,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_templates_tenant "
            "ON agent_templates(tenant_id, enabled)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_template_versions_tpl "
            "ON agent_template_versions(template_id, version_no DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_instances_tenant "
            "ON agent_instances(tenant_id, updated_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orchestration_runs (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              plan_id TEXT NOT NULL REFERENCES development_plans(id) ON DELETE CASCADE,
              requirement_id TEXT,
              trace_id TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'CREATED',
              team_plan_json TEXT,
              replan_count INTEGER NOT NULL DEFAULT 0,
              max_agents INTEGER NOT NULL DEFAULT 8,
              max_replans INTEGER NOT NULL DEFAULT 3,
              max_concurrency INTEGER NOT NULL DEFAULT 3,
              last_error TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orchestration_assignments (
              id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL REFERENCES orchestration_runs(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              plan_task_id TEXT,
              agent_instance_id TEXT REFERENCES agent_instances(id) ON DELETE SET NULL,
              template_id TEXT,
              role TEXT,
              parallel_group INTEGER NOT NULL DEFAULT 0,
              depends_on_json TEXT,
              status TEXT NOT NULL DEFAULT 'PENDING',
              sort_order INTEGER NOT NULL DEFAULT 0,
              priority INTEGER NOT NULL DEFAULT 0,
              required_capabilities_json TEXT,
              retry_count INTEGER NOT NULL DEFAULT 0,
              max_retries INTEGER NOT NULL DEFAULT 2,
              failure_reason TEXT,
              dispatch_attempt_id TEXT,
              queue_job_id TEXT,
              platform_task_id TEXT,
              completion_execution_id TEXT,
              concurrency_released INTEGER NOT NULL DEFAULT 0,
              started_at TEXT,
              queued_at TEXT,
              completed_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orchestration_events (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              run_id TEXT NOT NULL REFERENCES orchestration_runs(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              event_type TEXT NOT NULL,
              message TEXT,
              detail_json TEXT,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_orchestration_runs_tenant "
            "ON orchestration_runs(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_orchestration_runs_plan "
            "ON orchestration_runs(plan_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_orchestration_assignments_run "
            "ON orchestration_assignments(run_id, sort_order)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_orchestration_events_run "
            "ON orchestration_events(run_id, id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_executions (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              agent_instance_id TEXT NOT NULL REFERENCES agent_instances(id) ON DELETE CASCADE,
              orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
              assignment_id TEXT REFERENCES orchestration_assignments(id) ON DELETE SET NULL,
              platform_task_id TEXT,
              queue_job_id TEXT,
              repository TEXT,
              mode TEXT,
              status TEXT NOT NULL DEFAULT 'QUEUED',
              adapter TEXT NOT NULL DEFAULT 'issue_fix_bot.cli',
              error TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_executions_tenant "
            "ON agent_executions(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_executions_instance "
            "ON agent_executions(agent_instance_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_executions_run "
            "ON agent_executions(orchestration_run_id, created_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sandbox_instances (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              agent_execution_id TEXT REFERENCES agent_executions(id) ON DELETE SET NULL,
              platform_task_id TEXT,
              lease_id TEXT,
              mode TEXT NOT NULL DEFAULT 'local',
              status TEXT NOT NULL DEFAULT 'ALLOCATED',
              repository TEXT,
              workspace_path TEXT,
              image TEXT,
              hardening_json TEXT,
              error TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              released_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sandbox_instances_tenant "
            "ON sandbox_instances(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sandbox_instances_execution "
            "ON sandbox_instances(agent_execution_id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS integration_runs (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
              orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
              plan_id TEXT,
              repository TEXT,
              status TEXT NOT NULL DEFAULT 'CREATED',
              base_sha TEXT,
              result_summary TEXT,
              error TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS integration_patches (
              id TEXT PRIMARY KEY,
              integration_run_id TEXT NOT NULL REFERENCES integration_runs(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              agent_execution_id TEXT,
              platform_task_id TEXT,
              role TEXT,
              patch_ref TEXT,
              status TEXT NOT NULL DEFAULT 'PENDING',
              conflict_paths_json TEXT,
              notes TEXT,
              apply_mode TEXT,
              content_sha256 TEXT,
              validation_status TEXT NOT NULL DEFAULT 'UNVALIDATED',
              base_sha TEXT,
              file_changes_json TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_integration_runs_tenant "
            "ON integration_runs(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_integration_runs_orch "
            "ON integration_runs(orchestration_run_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_integration_patches_run "
            "ON integration_patches(integration_run_id, created_at)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS delivery_records (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              integration_run_id TEXT REFERENCES integration_runs(id) ON DELETE SET NULL,
              orchestration_run_id TEXT,
              repository TEXT,
              status TEXT NOT NULL DEFAULT 'DRAFT_READY',
              delivery_kind TEXT NOT NULL DEFAULT 'draft_pr',
              branch TEXT,
              pull_request_url TEXT,
              summary TEXT,
              detail_json TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_delivery_records_tenant "
            "ON delivery_records(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_delivery_records_integration "
            "ON delivery_records(integration_run_id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS quality_runs (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              integration_run_id TEXT NOT NULL REFERENCES integration_runs(id) ON DELETE CASCADE,
              status TEXT NOT NULL DEFAULT 'PENDING',
              command TEXT,
              returncode INTEGER,
              output TEXT,
              detail_json TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quality_runs_tenant "
            "ON quality_runs(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quality_runs_integration "
            "ON quality_runs(integration_run_id, created_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_definitions (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              slug TEXT NOT NULL,
              name TEXT NOT NULL,
              description TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, slug)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_versions (
              id TEXT PRIMARY KEY,
              definition_id TEXT NOT NULL REFERENCES workflow_definitions(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              version_no INTEGER NOT NULL,
              schema_json TEXT NOT NULL,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              UNIQUE(definition_id, version_no)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_runs (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              definition_id TEXT NOT NULL REFERENCES workflow_definitions(id) ON DELETE CASCADE,
              version_id TEXT NOT NULL REFERENCES workflow_versions(id) ON DELETE CASCADE,
              orchestration_run_id TEXT REFERENCES orchestration_runs(id) ON DELETE SET NULL,
              status TEXT NOT NULL DEFAULT 'CREATED',
              current_step_id TEXT,
              error TEXT,
              detail_json TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_steps (
              id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              node_id TEXT NOT NULL,
              kind TEXT NOT NULL,
              sort_order INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'PENDING',
              assignment_id TEXT,
              agent_instance_id TEXT,
              detail_json TEXT,
              error TEXT,
              started_at TEXT,
              finished_at TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_definitions_tenant "
            "ON workflow_definitions(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_versions_def "
            "ON workflow_versions(definition_id, version_no DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_runs_tenant "
            "ON workflow_runs(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_runs_orch "
            "ON workflow_runs(orchestration_run_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_steps_run "
            "ON workflow_steps(run_id, sort_order)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS skills (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              slug TEXT NOT NULL,
              name TEXT NOT NULL,
              description TEXT,
              source TEXT NOT NULL DEFAULT 'manual',
              source_ref TEXT,
              enabled INTEGER NOT NULL DEFAULT 1,
              builtin INTEGER NOT NULL DEFAULT 0,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(tenant_id, slug)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS skill_versions (
              id TEXT PRIMARY KEY,
              skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              version_no INTEGER NOT NULL,
              status TEXT NOT NULL DEFAULT 'DRAFT',
              content TEXT NOT NULL,
              checksum TEXT NOT NULL,
              scan_status TEXT NOT NULL DEFAULT 'PENDING',
              scan_notes TEXT,
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              UNIQUE(skill_id, version_no)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS skill_grants (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
              template_id TEXT NOT NULL DEFAULT '',
              created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL,
              UNIQUE(tenant_id, skill_id, template_id)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_skills_tenant "
            "ON skills(tenant_id, updated_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_skill_versions_skill "
            "ON skill_versions(skill_id, version_no DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_skill_grants_tenant "
            "ON skill_grants(tenant_id, skill_id)"
        )

        # OBS-001: correlation id on audit logs
        audit_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(audit_logs)").fetchall()
        }
        if "correlation_id" not in audit_cols:
            conn.execute("ALTER TABLE audit_logs ADD COLUMN correlation_id TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_logs_correlation "
            "ON audit_logs(tenant_id, correlation_id)"
        )

        # COST-001: provider usage ledger
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_records (
              id TEXT PRIMARY KEY,
              tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
              recorded_at TEXT NOT NULL,
              cost_usd REAL NOT NULL DEFAULT 0,
              api_calls INTEGER,
              model_name TEXT,
              mode TEXT,
              repository TEXT,
              task_id TEXT,
              attempt_id INTEGER,
              agent_execution_id TEXT,
              agent_instance_id TEXT,
              project_id INTEGER,
              correlation_id TEXT,
              source TEXT NOT NULL DEFAULT 'artifact',
              detail_json TEXT,
              UNIQUE(tenant_id, task_id, attempt_id, source)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_usage_records_tenant "
            "ON usage_records(tenant_id, recorded_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_usage_records_task "
            "ON usage_records(tenant_id, task_id)"
        )

        # B2: Patch Artifact metadata on integration_patches
        patch_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(integration_patches)").fetchall()
        }
        for col, decl in (
            ("apply_mode", "TEXT"),
            ("content_sha256", "TEXT"),
            ("validation_status", "TEXT"),
            ("base_sha", "TEXT"),
            ("file_changes_json", "TEXT"),
        ):
            if col not in patch_cols:
                conn.execute(f"ALTER TABLE integration_patches ADD COLUMN {col} {decl}")
        if "validation_status" in patch_cols or True:
            # Backfill NULLs on upgraded DBs
            conn.execute(
                "UPDATE integration_patches SET validation_status='UNVALIDATED' "
                "WHERE validation_status IS NULL OR validation_status=''"
            )

        # B4: Assignment scheduler columns + agent concurrency
        asg_cols = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(orchestration_assignments)"
            ).fetchall()
        }
        for col, decl in (
            ("priority", "INTEGER NOT NULL DEFAULT 0"),
            ("required_capabilities_json", "TEXT"),
            ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
            ("max_retries", "INTEGER NOT NULL DEFAULT 2"),
            ("failure_reason", "TEXT"),
            ("dispatch_attempt_id", "TEXT"),
            ("queue_job_id", "TEXT"),
            ("platform_task_id", "TEXT"),
            ("completion_execution_id", "TEXT"),
            ("concurrency_released", "INTEGER NOT NULL DEFAULT 0"),
            ("started_at", "TEXT"),
            ("queued_at", "TEXT"),
            ("completed_at", "TEXT"),
        ):
            if col not in asg_cols:
                conn.execute(
                    f"ALTER TABLE orchestration_assignments ADD COLUMN {col} {decl}"
                )
        inst_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(agent_instances)").fetchall()
        }
        for col, decl in (
            ("max_concurrent_assignments", "INTEGER NOT NULL DEFAULT 1"),
            ("running_assignment_count", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col not in inst_cols:
                conn.execute(f"ALTER TABLE agent_instances ADD COLUMN {col} {decl}")

        # B3.0 foundation tables (idempotent; also applied via named migration)
        from issue_fix_bot.platform.b3.schema import apply_b3_0_schema
        from issue_fix_bot.platform.b3.schema_b31a import apply_b3_1a_schema

        apply_b3_0_schema(conn)
        apply_b3_1a_schema(conn)
