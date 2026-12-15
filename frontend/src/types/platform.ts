export interface PlatformUser {
  id: number
  login: string
  name: string | null
  avatar_url: string | null
}

export interface PlatformTenant {
  id: number
  slug: string
  name: string
}

export interface PlatformProject {
  id: number
  tenant_id: number
  workspace_id: number
  slug: string
  name: string
  description: string | null
  archived: boolean
  created_at: string
  updated_at: string
}

export interface BoundRepository {
  id?: number
  full_name: string
  private: boolean
  enabled: boolean
  installation_id: number
  default_branch: string | null
  project_id?: number | null
  task_count?: number
  active_task_count?: number
  last_task_at?: string | null
}

export type RequirementType = 'Feature' | 'Bug' | 'Chore' | 'Docs' | 'Refactor' | 'Other'
export type RequirementPriority = 'low' | 'medium' | 'high' | 'critical'
export type RequirementStatus =
  | 'NEW'
  | 'TRIAGED'
  | 'PLANNED'
  | 'IN_PROGRESS'
  | 'DONE'
  | 'CANCELLED'

export interface PlatformRequirement {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  repository: string | null
  title: string
  description: string | null
  req_type: RequirementType | string
  priority: RequirementPriority | string
  status: RequirementStatus | string
  source_type: string
  source_external_id: string | null
  source_url: string | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export type ContextStatus = 'empty' | 'draft' | 'confirmed' | 'stale' | string
export type ContextVersionStatus = 'DRAFT' | 'CONFIRMED' | 'SUPERSEDED' | string

export interface ContextPackage {
  identity?: { name?: string; purpose?: string }
  tech_stack?: {
    languages?: string[]
    frameworks?: string[]
    dependencies?: string[]
  }
  structure?: {
    root_dirs?: string[]
    modules?: string[]
    file_count?: number
  }
  architecture?: string
  conventions?: string
  summary?: string
  [key: string]: unknown
}

export interface PlatformContext {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  repository: string | null
  status: ContextStatus
  current_version_id: string | null
  created_at: string
  updated_at: string
}

export interface ContextVersion {
  id: string
  context_id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  version_no: number
  status: ContextVersionStatus
  commit_sha: string | null
  scanner_version: string | null
  package: ContextPackage
  sources: Array<Record<string, unknown>>
  notes: string | null
  created_by: number | null
  confirmed_by: number | null
  confirmed_at: string | null
  created_at: string
  updated_at: string
}

export type PlanStatus =
  | 'DRAFT'
  | 'READY'
  | 'AWAITING_APPROVAL'
  | 'APPROVED'
  | 'REJECTED'
  | 'CHANGES_REQUESTED'
  | 'CANCELLED'
  | string

export type PolicyDecision = 'ALLOW' | 'DENY' | 'REQUIRE_APPROVAL' | 'PAUSE' | string
export type RiskLevel = 'low' | 'medium' | 'high' | 'critical' | string
export type DecisionStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'
  | 'CHANGES_REQUESTED'
  | 'CANCELLED'
  | 'EXPIRED'
  | string

export interface DevelopmentPlan {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  requirement_id: string | null
  context_version_id: string | null
  title: string
  goal: string | null
  scope: string | null
  tech_approach: string | null
  risk_level: RiskLevel
  risk_reason: string | null
  risk_confidence: number | null
  policy_decision: PolicyDecision
  policy_evidence: Array<Record<string, unknown>>
  status: PlanStatus
  version_no: number
  estimated_cost_usd: number | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface PlanTask {
  id: string
  plan_id: string
  tenant_id: number
  title: string
  description: string | null
  acceptance: string | null
  suggested_role: string | null
  depends_on: string[]
  affected_paths: string[]
  sort_order: number
  status: string
  created_at: string
  updated_at: string
}

export interface PlatformDecision {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  plan_id: string
  plan_version_no: number
  status: DecisionStatus
  risk_level: RiskLevel
  action_summary: string | null
  policy_decision: PolicyDecision
  rationale: string | null
  decision_reason: string | null
  decided_by: number | null
  decided_at: string | null
  expires_at: string | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface AgentTemplate {
  id: string
  tenant_id: number
  workspace_id: number
  slug: string
  name: string
  description: string | null
  role: string
  enabled: boolean
  builtin: boolean
  created_at: string
  updated_at: string
}

export interface AgentTemplateVersion {
  id: string
  template_id: string
  tenant_id: number
  workspace_id: number
  version_no: number
  status: string
  prompt: string | null
  model: string | null
  capabilities: string[]
  tools: string[]
  max_steps: number | null
  timeout_seconds: number | null
  cost_limit: number | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface AgentInstance {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number | null
  plan_id: string | null
  plan_task_id: string | null
  template_id: string
  template_version_id: string
  name: string
  status: string
  prompt_override: string | null
  model_override: string | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface AgentExecution {
  id: string
  tenant_id: number
  workspace_id: number
  agent_instance_id: string
  orchestration_run_id: string | null
  assignment_id: string | null
  platform_task_id: string | null
  queue_job_id: string | null
  repository: string | null
  mode: string | null
  status: string
  adapter: string
  error: string | null
  created_by: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface OrchestrationRun {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number
  plan_id: string
  requirement_id: string | null
  trace_id: string
  status: string
  team_plan: Record<string, unknown>
  replan_count: number
  max_agents: number
  max_replans: number
  max_concurrency: number
  last_error: string | null
  created_by: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface OrchestrationAssignment {
  id: string
  run_id: string
  tenant_id: number
  plan_task_id: string | null
  agent_instance_id: string | null
  template_id: string | null
  role: string | null
  parallel_group: number
  depends_on: string[]
  status: string
  sort_order: number
  created_at: string
  updated_at: string
}

export interface OrchestrationEvent {
  id: number
  run_id: string
  tenant_id: number
  event_type: string
  message: string | null
  detail: Record<string, unknown> | null
  created_at: string
}

export interface SandboxInstance {
  id: string
  tenant_id: number
  workspace_id: number
  agent_execution_id: string | null
  platform_task_id: string | null
  lease_id: string | null
  mode: string
  status: string
  repository: string | null
  workspace_path: string | null
  image: string | null
  hardening: Record<string, unknown>
  error: string | null
  created_by: number | null
  started_at: string | null
  released_at: string | null
  created_at: string
  updated_at: string
}

export interface IntegrationRun {
  id: string
  tenant_id: number
  workspace_id: number
  project_id: number | null
  orchestration_run_id: string | null
  plan_id: string | null
  repository: string | null
  status: string
  base_sha: string | null
  result_summary: string | null
  error: string | null
  created_by: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface IntegrationPatch {
  id: string
  integration_run_id: string
  tenant_id: number
  agent_execution_id: string | null
  platform_task_id: string | null
  role: string | null
  patch_ref: string | null
  status: string
  conflict_paths: string[]
  notes: string | null
  created_at: string
  updated_at: string
}

export interface DeliveryRecord {
  id: string
  tenant_id: number
  workspace_id: number
  integration_run_id: string | null
  orchestration_run_id: string | null
  repository: string | null
  status: string
  delivery_kind: string
  branch: string | null
  pull_request_url: string | null
  summary: string | null
  detail: Record<string, unknown>
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface QualityRun {
  id: string
  tenant_id: number
  workspace_id: number
  integration_run_id: string
  status: string
  command: string | null
  returncode: number | null
  output: string | null
  detail: Record<string, unknown>
  created_by: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface WorkflowRun {
  id: string
  tenant_id: number
  workspace_id: number
  definition_id: string
  version_id: string
  orchestration_run_id: string | null
  status: string
  current_step_id: string | null
  error: string | null
  detail: Record<string, unknown>
  created_by: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface WorkflowStep {
  id: string
  run_id: string
  tenant_id: number
  node_id: string
  kind: string
  sort_order: number
  status: string
  assignment_id: string | null
  agent_instance_id: string | null
  detail: Record<string, unknown>
  error: string | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface Skill {
  id: string
  tenant_id: number
  workspace_id: number
  slug: string
  name: string
  description: string | null
  source: string
  source_ref: string | null
  enabled: boolean
  builtin: boolean
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface SkillVersion {
  id: string
  skill_id: string
  tenant_id: number
  version_no: number
  status: string
  content: string
  checksum: string
  scan_status: string
  scan_notes: string | null
  created_by: number | null
  created_at: string
}

export interface SkillGrant {
  id: string
  tenant_id: number
  skill_id: string
  template_id: string | null
  created_by: number | null
  created_at: string
}

export interface LoadedSkill {
  skill: Skill
  version: SkillVersion
}

export interface AvailableRepository {
  full_name?: string
  private?: boolean
  default_branch?: string | null
  installation_id?: number
  error?: string
}

export interface PlatformMe {
  authenticated: boolean
  oauth_configured: boolean
  user: PlatformUser | null
  tenant: PlatformTenant | null
  workspace?: PlatformTenant | null
  projects?: PlatformProject[]
  github: {
    app_install_url: string | null
    installations: Array<{
      installation_id: number
      account_login: string | null
      account_type: string | null
    }>
    connected: boolean
  }
  repositories: BoundRepository[]
  onboarding: {
    needs_login: boolean
    needs_app: boolean
    needs_repo: boolean
    complete: boolean
  }
}

export interface TaskRecoveryInfo {
  recoverable: boolean
  stale_lease?: boolean
  orphan_running?: boolean
  queue_status?: string | null
  worker_id?: string | null
  lease_expires_at?: string | null
  last_heartbeat_at?: string | null
  started_at?: string | null
}

export interface PlatformTask {
  id: string
  tenant_id: number
  repository: string
  issue_number: number | null
  issue_title: string | null
  mode: string | null
  status: string
  queue_job_id: string
  delivery_id: string | null
  attempts: number
  max_attempts: number
  last_error: string | null
  reason: string
  github_run_id?: number | null
  github_run_url?: string | null
  created_at: string
  updated_at: string
  recovery?: TaskRecoveryInfo
}

export interface PlatformTaskAttempt {
  id: number
  attempt_no: number
  status: string
  error: string | null
  created_at: string
  finished_at: string | null
}

export interface PlatformTaskArtifactMeta {
  kind: string
  attempt_id: number
  content_type: string
  bytes: number
  created_at: string
}

export interface PlatformTaskSummary {
  cost: { cost_usd?: number | null; model_name?: string | null; api_calls?: number | null } | null
  model: { name?: string } | Record<string, unknown> | null
  test: { status?: string | null; has_output?: boolean } | null
  exit_status: string | null
  agent_status: string | null
  backend?: string | null
}

export interface PlatformTaskDetail {
  task: PlatformTask
  recovery?: TaskRecoveryInfo
  attempts: PlatformTaskAttempt[]
  artifacts: PlatformTaskArtifactMeta[]
  summary: PlatformTaskSummary
}

export interface ModelSettings {
  provider: string
  api_base_url: string | null
  api_key_set: boolean
  api_key_masked: string | null
  model: string | null
  fallback_models: string[]
  mode_models: Record<string, string>
  cost_limit: number | null
  daily_cost_limit: number | null
  max_steps: number | null
  timeout_seconds: number | null
  agent_backend: string | null
}

export interface RuntimeDescriptor {
  id: string
  label: string
  kind: 'api' | 'cli'
  command: string | null
  detected: boolean
  runnable: boolean
  version: string | null
  notes: string | null
  capabilities: string[]
  authenticated?: boolean | null
  auth_hint?: string | null
}

export interface ModelSettingsInput {
  provider?: string
  api_base_url?: string | null
  api_key?: string
  model?: string | null
  fallback_models?: string[]
  mode_models?: Record<string, string>
  cost_limit?: number | null
  daily_cost_limit?: number | null
  max_steps?: number | null
  timeout_seconds?: number | null
  agent_backend?: string | null
}

export interface OverviewTaskBrief {
  id: string
  repository: string
  issue_number: number | null
  issue_title: string | null
  mode: string | null
  status: string
  last_error: string | null
  reason: string
  updated_at: string
  created_at: string
}

export interface AuditLogEntry {
  id: number
  tenant_id: number
  user_id: number | null
  actor_login: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  correlation_id: string | null
  detail: Record<string, unknown> | null
  created_at: string
}

export interface PlatformOverview {
  generated_at: string
  repositories: { bound: number; enabled: number }
  tasks: {
    total: number
    pending: number
    running: number
    succeeded: number
    failed: number
    cancelled: number
    by_status: Record<string, number>
    recent: OverviewTaskBrief[]
    recent_errors: OverviewTaskBrief[]
  }
  costs: {
    today_usd: number
    week_usd: number
    month_usd: number
    task_count_with_cost: number
    scanned_tasks: number
    daily_cost_limit: number | null
    over_daily_limit: boolean
    by_repository: Array<{ repository: string; today_usd: number; total_usd: number }>
    by_mode: Array<{ mode: string; cost_usd: number }>
    by_model: Array<{ model: string; cost_usd: number }>
    source: string
    note: string
  }
  health: {
    platform_db: boolean
    has_enabled_repos: boolean
    active_tasks: number
    worker?: {
      alive: boolean
      stale: boolean
      seen: boolean
      status: string
      updated_at: string | null
      age_seconds?: number | null
      source?: string | null
      pid?: number | null
    }
    sandbox?: {
      docker_available?: boolean
      active_leases?: number
      error?: string
    }
    webhook?: {
      alive?: boolean
      stale?: boolean
      seen?: boolean
      status?: string
      updated_at?: string | null
      last_delivery_at?: string | null
      last_event?: string | null
      last_repository?: string | null
      last_reason?: string | null
      source?: string | null
    }
  }
}

export type ValidationRunStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'PASSED'
  | 'FAILED'
  | 'BLOCKED'
  | 'CANCELLED'
  | 'TIMEOUT'
  | 'SKIPPED'
  | 'NOT_RUN'
  | string

export interface ValidationModuleSummary {
  key: string
  name: string
  category: string
  suite_id: string
  total: number
  passed: number
  failed: number
  blocked: number
  status: ValidationRunStatus
  last_run_id: string | null
  last_run_at: string | null
}

export interface ValidationOverview {
  total_cases: number
  enabled_cases: number
  running_runs: number
  recent_pass_rate: number | null
  recent_window: string
  recent_failed_runs: number
  modules: ValidationModuleSummary[]
  recent_runs: Array<{
    id: string
    run_type: string
    status: ValidationRunStatus
    suite_id: string | null
    created_at: string
    commit_sha: string | null
  }>
}

export interface ValidationSuite {
  id: string
  name: string
  key: string
  description: string | null
  category: string
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface ValidationCase {
  id: string
  suite_id: string
  key: string
  name: string
  description: string | null
  test_type: string
  priority: string
  executor_key: string
  config: Record<string, unknown>
  required: boolean
  enabled: boolean
  sort_order: number
  created_at: string
  updated_at: string
}

export interface ValidationRun {
  id: string
  run_type: string
  status: ValidationRunStatus
  suite_id: string | null
  case_id: string | null
  environment_id: string | null
  commit_sha: string | null
  queue_job_id: string | null
  cancel_requested: boolean
  started_at: string | null
  finished_at: string | null
  triggered_by: string | null
  summary: {
    passed?: number
    failed?: number
    blocked?: number
    skipped?: number
    cancelled?: number
    total?: number
    [key: string]: unknown
  }
  created_at: string
  updated_at: string
}

export interface ValidationCaseRun {
  id: string
  run_id: string
  case_id: string
  status: ValidationRunStatus
  attempt: number
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  result: {
    assertions?: Array<Record<string, unknown>>
    message?: string
    blocked?: boolean
    [key: string]: unknown
  }
  error_message: string | null
  created_at: string
  updated_at: string
  case?: ValidationCase | null
}

export interface ValidationLogEntry {
  id: number
  run_id: string
  case_run_id: string | null
  level: string
  message: string
  created_at: string
}

export interface ValidationEvidence {
  id: string
  run_id: string
  case_run_id: string | null
  evidence_type: string
  storage_path: string | null
  metadata: Record<string, unknown>
  checksum: string | null
  created_at: string
}
