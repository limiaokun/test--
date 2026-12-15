import type {
  AuditLogEntry,
  AvailableRepository,
  BoundRepository,
  AgentExecution,
  AgentInstance,
  AgentTemplate,
  AgentTemplateVersion,
  ContextPackage,
  ContextVersion,
  DevelopmentPlan,
  DeliveryRecord,
  IntegrationPatch,
  IntegrationRun,
  QualityRun,
  WorkflowRun,
  WorkflowStep,
  Skill,
  SkillGrant,
  SkillVersion,
  LoadedSkill,
  ModelSettings,
  ModelSettingsInput,
  OrchestrationAssignment,
  OrchestrationEvent,
  OrchestrationRun,
  SandboxInstance,
  PlanTask,
  PlatformContext,
  PlatformDecision,
  PlatformMe,
  PlatformOverview,
  PlatformProject,
  PlatformRequirement,
  PlatformTask,
  PlatformTaskDetail,
  RequirementPriority,
  RequirementStatus,
  RequirementType,
  ValidationCase,
  ValidationCaseRun,
  ValidationEvidence,
  ValidationLogEntry,
  ValidationOverview,
  ValidationRun,
  ValidationSuite,
  RuntimeDescriptor,
} from '../types/platform'
import { apiUrl } from './config'

async function readJson<T>(res: Response): Promise<T> {
  const text = await res.text()
  try {
    return JSON.parse(text) as T
  } catch {
    throw new Error(text || `HTTP ${res.status}`)
  }
}

export async function fetchMe(): Promise<PlatformMe> {
  const res = await fetch(apiUrl('/api/auth/me'), { credentials: 'same-origin' })
  if (!res.ok) throw new Error(`获取登录状态失败（HTTP ${res.status}）`)
  return readJson<PlatformMe>(res)
}

export interface SetupCheckItem {
  id: string
  ok: boolean
  level: 'error' | 'warning' | 'info' | string
  message: string
  hint?: string | null
}

export interface SetupStatus {
  ready: boolean
  bootstrap_needed: boolean
  bootstrap_open: boolean
  admin_initialized: boolean
  allow_signups: boolean
  bootstrap_admin_logins: string[]
  user_count: number
  checks: SetupCheckItem[]
}

export async function fetchSetupStatus(): Promise<SetupStatus> {
  const res = await fetch(apiUrl('/api/setup/status'), { credentials: 'same-origin' })
  if (!res.ok) throw new Error(`获取启动状态失败（HTTP ${res.status}）`)
  return readJson<SetupStatus>(res)
}

export function loginUrl(next = '/onboarding'): string {
  return apiUrl(`/api/auth/login?next=${encodeURIComponent(next)}`)
}

export async function logout(): Promise<void> {
  await fetch(apiUrl('/api/auth/logout'), { method: 'POST', credentials: 'same-origin' })
}

export async function fetchAvailableRepos(): Promise<AvailableRepository[]> {
  const res = await fetch(apiUrl('/api/github/available-repos'), { credentials: 'same-origin' })
  const data = await readJson<{ repositories?: AvailableRepository[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.repositories || []
}

export async function fetchBoundRepos(): Promise<BoundRepository[]> {
  const res = await fetch(apiUrl('/api/repositories'), { credentials: 'same-origin' })
  const data = await readJson<{ repositories?: BoundRepository[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.repositories || []
}

export async function bindRepository(payload: {
  full_name: string
  installation_id: number
  private?: boolean
  default_branch?: string | null
  project_id?: number | null
}): Promise<void> {
  const res = await fetch(apiUrl('/api/repositories/bind'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
}

export async function fetchProjects(includeArchived = false): Promise<PlatformProject[]> {
  const qs = includeArchived ? '?include_archived=1' : ''
  const res = await fetch(apiUrl(`/api/projects${qs}`), { credentials: 'same-origin' })
  const data = await readJson<{ projects?: PlatformProject[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.projects || []
}

export async function createProject(payload: {
  name: string
  slug?: string
  description?: string
}): Promise<PlatformProject> {
  const res = await fetch(apiUrl('/api/projects'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ project?: PlatformProject; error?: string }>(res)
  if (!res.ok || !data.project) throw new Error(data.error || `HTTP ${res.status}`)
  return data.project
}

export async function fetchProjectDetail(projectId: number): Promise<{
  project: PlatformProject
  repositories: BoundRepository[]
}> {
  const res = await fetch(apiUrl(`/api/projects/${projectId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    project?: PlatformProject
    repositories?: BoundRepository[]
    error?: string
  }>(res)
  if (!res.ok || !data.project) throw new Error(data.error || `HTTP ${res.status}`)
  return { project: data.project, repositories: data.repositories || [] }
}

export async function updateProject(
  projectId: number,
  payload: { name?: string; description?: string; archived?: boolean },
): Promise<PlatformProject> {
  const res = await fetch(apiUrl(`/api/projects/${projectId}`), {
    method: 'PATCH',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ project?: PlatformProject; error?: string }>(res)
  if (!res.ok || !data.project) throw new Error(data.error || `HTTP ${res.status}`)
  return data.project
}

export async function fetchRequirements(params?: {
  project_id?: number
  status?: string
  limit?: number
}): Promise<PlatformRequirement[]> {
  const qs = new URLSearchParams()
  if (params?.project_id != null) qs.set('project_id', String(params.project_id))
  if (params?.status) qs.set('status', params.status)
  if (params?.limit != null) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/requirements${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ requirements?: PlatformRequirement[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.requirements || []
}

export async function createRequirement(payload: {
  title: string
  project_id?: number
  description?: string
  req_type?: RequirementType | string
  priority?: RequirementPriority | string
  status?: RequirementStatus | string
  repository?: string | null
}): Promise<PlatformRequirement> {
  const res = await fetch(apiUrl('/api/requirements'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ requirement?: PlatformRequirement; error?: string }>(res)
  if (!res.ok || !data.requirement) throw new Error(data.error || `HTTP ${res.status}`)
  return data.requirement
}

export async function updateRequirement(
  requirementId: string,
  payload: {
    title?: string
    description?: string | null
    req_type?: RequirementType | string
    priority?: RequirementPriority | string
    status?: RequirementStatus | string
    repository?: string | null
  },
): Promise<PlatformRequirement> {
  const res = await fetch(apiUrl(`/api/requirements/${requirementId}`), {
    method: 'PATCH',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ requirement?: PlatformRequirement; error?: string }>(res)
  if (!res.ok || !data.requirement) throw new Error(data.error || `HTTP ${res.status}`)
  return data.requirement
}

export async function fetchContexts(projectId?: number): Promise<PlatformContext[]> {
  const qs = projectId != null ? `?project_id=${projectId}` : ''
  const res = await fetch(apiUrl(`/api/contexts${qs}`), { credentials: 'same-origin' })
  const data = await readJson<{ contexts?: PlatformContext[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.contexts || []
}

export async function fetchContextDetail(contextId: string): Promise<{
  context: PlatformContext
  current_version: ContextVersion | null
  latest_draft: ContextVersion | null
  versions: ContextVersion[]
}> {
  const res = await fetch(apiUrl(`/api/contexts/${contextId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    context?: PlatformContext
    current_version?: ContextVersion | null
    latest_draft?: ContextVersion | null
    versions?: ContextVersion[]
    error?: string
  }>(res)
  if (!res.ok || !data.context) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    context: data.context,
    current_version: data.current_version ?? null,
    latest_draft: data.latest_draft ?? null,
    versions: data.versions || [],
  }
}

export async function scanContext(payload: {
  project_id: number
  repository?: string
  scan_root?: string
}): Promise<{ context: PlatformContext; version: ContextVersion }> {
  const res = await fetch(apiUrl('/api/contexts/scan'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    context?: PlatformContext
    version?: ContextVersion
    error?: string
  }>(res)
  if (!res.ok || !data.context || !data.version) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return { context: data.context, version: data.version }
}

export async function updateContextVersion(
  contextId: string,
  versionId: string,
  payload: { package?: ContextPackage; notes?: string | null; commit_sha?: string | null },
): Promise<ContextVersion> {
  const res = await fetch(apiUrl(`/api/contexts/${contextId}/versions/${versionId}`), {
    method: 'PATCH',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ version?: ContextVersion; error?: string }>(res)
  if (!res.ok || !data.version) throw new Error(data.error || `HTTP ${res.status}`)
  return data.version
}

export async function confirmContextVersion(
  contextId: string,
  versionId: string,
): Promise<{ context: PlatformContext; version: ContextVersion }> {
  const res = await fetch(
    apiUrl(`/api/contexts/${contextId}/versions/${versionId}/confirm`),
    {
      method: 'POST',
      credentials: 'same-origin',
    },
  )
  const data = await readJson<{
    context?: PlatformContext
    version?: ContextVersion
    error?: string
  }>(res)
  if (!res.ok || !data.context || !data.version) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return { context: data.context, version: data.version }
}

export async function fetchPlans(params?: {
  project_id?: number
  status?: string
}): Promise<DevelopmentPlan[]> {
  const qs = new URLSearchParams()
  if (params?.project_id != null) qs.set('project_id', String(params.project_id))
  if (params?.status) qs.set('status', params.status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/plans${suffix}`), { credentials: 'same-origin' })
  const data = await readJson<{ plans?: DevelopmentPlan[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.plans || []
}

export async function fetchPlanDetail(planId: string): Promise<{
  plan: DevelopmentPlan
  tasks: PlanTask[]
  decisions: PlatformDecision[]
}> {
  const res = await fetch(apiUrl(`/api/plans/${planId}`), { credentials: 'same-origin' })
  const data = await readJson<{
    plan?: DevelopmentPlan
    tasks?: PlanTask[]
    decisions?: PlatformDecision[]
    error?: string
  }>(res)
  if (!res.ok || !data.plan) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    plan: data.plan,
    tasks: data.tasks || [],
    decisions: data.decisions || [],
  }
}

export async function createPlan(payload: {
  project_id: number
  title: string
  goal?: string
  scope?: string
  tech_approach?: string
  requirement_id?: string
  context_version_id?: string
  estimated_cost_usd?: number
  tasks?: Array<{
    title: string
    description?: string
    acceptance?: string
    suggested_role?: string
    affected_paths?: string[]
    depends_on?: string[]
  }>
}): Promise<{
  plan: DevelopmentPlan
  tasks: PlanTask[]
  decision: PlatformDecision | null
}> {
  const res = await fetch(apiUrl('/api/plans'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    plan?: DevelopmentPlan
    tasks?: PlanTask[]
    decision?: PlatformDecision | null
    error?: string
  }>(res)
  if (!res.ok || !data.plan) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    plan: data.plan,
    tasks: data.tasks || [],
    decision: data.decision || null,
  }
}

export async function fetchDecisions(status?: string): Promise<PlatformDecision[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  const res = await fetch(apiUrl(`/api/decisions${qs}`), { credentials: 'same-origin' })
  const data = await readJson<{ decisions?: PlatformDecision[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.decisions || []
}

export async function resolveDecision(
  decisionId: string,
  payload: { outcome: string; reason?: string },
): Promise<{ decision: PlatformDecision; plan: DevelopmentPlan }> {
  const res = await fetch(apiUrl(`/api/decisions/${decisionId}/resolve`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    decision?: PlatformDecision
    plan?: DevelopmentPlan
    error?: string
  }>(res)
  if (!res.ok || !data.decision || !data.plan) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return { decision: data.decision, plan: data.plan }
}

export async function fetchAgentTemplates(
  includeDisabled = false,
): Promise<AgentTemplate[]> {
  const qs = includeDisabled ? '?include_disabled=1' : ''
  const res = await fetch(apiUrl(`/api/agents/templates${qs}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ templates?: AgentTemplate[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.templates || []
}

export async function fetchAgentTemplateDetail(templateId: string): Promise<{
  template: AgentTemplate
  latest_version: AgentTemplateVersion | null
  versions: AgentTemplateVersion[]
}> {
  const res = await fetch(apiUrl(`/api/agents/templates/${templateId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    template?: AgentTemplate
    latest_version?: AgentTemplateVersion | null
    versions?: AgentTemplateVersion[]
    error?: string
  }>(res)
  if (!res.ok || !data.template) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    template: data.template,
    latest_version: data.latest_version || null,
    versions: data.versions || [],
  }
}

export async function createAgentTemplate(payload: {
  slug: string
  name: string
  role?: string
  description?: string
  prompt?: string
  model?: string
  capabilities?: string[]
  tools?: string[]
  max_steps?: number
  timeout_seconds?: number
}): Promise<{ template: AgentTemplate; version: AgentTemplateVersion }> {
  const res = await fetch(apiUrl('/api/agents/templates'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    template?: AgentTemplate
    version?: AgentTemplateVersion
    error?: string
  }>(res)
  if (!res.ok || !data.template || !data.version) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return { template: data.template, version: data.version }
}

export async function setAgentTemplateEnabled(
  templateId: string,
  enabled: boolean,
): Promise<AgentTemplate> {
  const res = await fetch(apiUrl(`/api/agents/templates/${templateId}`), {
    method: 'PATCH',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  })
  const data = await readJson<{ template?: AgentTemplate; error?: string }>(res)
  if (!res.ok || !data.template) throw new Error(data.error || `HTTP ${res.status}`)
  return data.template
}

export async function fetchAgentInstances(templateId?: string): Promise<AgentInstance[]> {
  const qs = templateId ? `?template_id=${encodeURIComponent(templateId)}` : ''
  const res = await fetch(apiUrl(`/api/agents/instances${qs}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ instances?: AgentInstance[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.instances || []
}

export async function createAgentInstance(payload: {
  template_id: string
  name?: string
  project_id?: number
  plan_id?: string
  template_version_id?: string
}): Promise<AgentInstance> {
  const res = await fetch(apiUrl('/api/agents/instances'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ instance?: AgentInstance; error?: string }>(res)
  if (!res.ok || !data.instance) throw new Error(data.error || `HTTP ${res.status}`)
  return data.instance
}

export async function executeAgentInstance(
  instanceId: string,
  payload?: {
    repository?: string
    mode?: string
    issue_number?: number
    assignment_id?: string
    orchestration_run_id?: string
  },
): Promise<{
  execution: AgentExecution
  instance: AgentInstance
  task: { id: string; status: string } | null
}> {
  const res = await fetch(apiUrl(`/api/agents/instances/${instanceId}/execute`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {}),
  })
  const data = await readJson<{
    execution?: AgentExecution
    instance?: AgentInstance
    task?: { id: string; status: string } | null
    error?: string
  }>(res)
  if (!res.ok || !data.execution || !data.instance) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return {
    execution: data.execution,
    instance: data.instance,
    task: data.task ?? null,
  }
}

export async function fetchAgentExecutions(params?: {
  agent_instance_id?: string
  orchestration_run_id?: string
  template_id?: string
  limit?: number
}): Promise<AgentExecution[]> {
  const qs = new URLSearchParams()
  if (params?.agent_instance_id) qs.set('agent_instance_id', params.agent_instance_id)
  if (params?.orchestration_run_id) qs.set('orchestration_run_id', params.orchestration_run_id)
  if (params?.template_id) qs.set('template_id', params.template_id)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/agents/executions${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ executions?: AgentExecution[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.executions || []
}

export async function fetchOrchestrations(params?: {
  plan_id?: string
  status?: string
}): Promise<OrchestrationRun[]> {
  const qs = new URLSearchParams()
  if (params?.plan_id) qs.set('plan_id', params.plan_id)
  if (params?.status) qs.set('status', params.status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/orchestrations${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ orchestrations?: OrchestrationRun[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.orchestrations || []
}

export async function fetchOrchestrationDetail(runId: string): Promise<{
  orchestration: OrchestrationRun
  assignments: OrchestrationAssignment[]
  events: OrchestrationEvent[]
  executions: AgentExecution[]
}> {
  const res = await fetch(apiUrl(`/api/orchestrations/${runId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    orchestration?: OrchestrationRun
    assignments?: OrchestrationAssignment[]
    events?: OrchestrationEvent[]
    executions?: AgentExecution[]
    error?: string
  }>(res)
  if (!res.ok || !data.orchestration) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    orchestration: data.orchestration,
    assignments: data.assignments || [],
    events: data.events || [],
    executions: data.executions || [],
  }
}

export async function createOrchestration(payload: {
  plan_id: string
  max_agents?: number
  max_replans?: number
  max_concurrency?: number
}): Promise<{
  orchestration: OrchestrationRun
  assignments: OrchestrationAssignment[]
  instances: AgentInstance[]
}> {
  const res = await fetch(apiUrl('/api/orchestrations'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    orchestration?: OrchestrationRun
    assignments?: OrchestrationAssignment[]
    instances?: AgentInstance[]
    error?: string
  }>(res)
  if (!res.ok || !data.orchestration) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    orchestration: data.orchestration,
    assignments: data.assignments || [],
    instances: data.instances || [],
  }
}

export async function orchestrationAction(
  runId: string,
  action: 'start' | 'pause' | 'resume' | 'cancel' | 'complete' | 'replan',
  reason?: string,
): Promise<{ orchestration: OrchestrationRun; executions: AgentExecution[] }> {
  const res = await fetch(apiUrl(`/api/orchestrations/${runId}/${action}`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(reason ? { reason } : {}),
  })
  const data = await readJson<{
    orchestration?: OrchestrationRun
    executions?: AgentExecution[]
    error?: string
  }>(res)
  if (!res.ok || !data.orchestration) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    orchestration: data.orchestration,
    executions: data.executions || [],
  }
}

export async function fetchSandboxes(params?: {
  status?: string
  agent_execution_id?: string
}): Promise<SandboxInstance[]> {
  const qs = new URLSearchParams()
  if (params?.status) qs.set('status', params.status)
  if (params?.agent_execution_id) qs.set('agent_execution_id', params.agent_execution_id)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/sandboxes${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ sandboxes?: SandboxInstance[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.sandboxes || []
}

export async function reclaimSandboxes(): Promise<SandboxInstance[]> {
  const res = await fetch(apiUrl('/api/sandboxes/reclaim'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
  const data = await readJson<{ reclaimed?: SandboxInstance[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.reclaimed || []
}

export async function releaseSandbox(sandboxId: string): Promise<SandboxInstance> {
  const res = await fetch(apiUrl(`/api/sandboxes/${sandboxId}/release`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
  const data = await readJson<{ sandbox?: SandboxInstance; error?: string }>(res)
  if (!res.ok || !data.sandbox) throw new Error(data.error || `HTTP ${res.status}`)
  return data.sandbox
}

export async function fetchIntegrations(params?: {
  orchestration_run_id?: string
  status?: string
}): Promise<IntegrationRun[]> {
  const qs = new URLSearchParams()
  if (params?.orchestration_run_id) qs.set('orchestration_run_id', params.orchestration_run_id)
  if (params?.status) qs.set('status', params.status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(apiUrl(`/api/integrations${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ integrations?: IntegrationRun[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.integrations || []
}

export async function fetchIntegrationDetail(runId: string): Promise<{
  integration: IntegrationRun
  patches: IntegrationPatch[]
  deliveries: DeliveryRecord[]
  qualities: QualityRun[]
}> {
  const res = await fetch(apiUrl(`/api/integrations/${runId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    integration?: IntegrationRun
    patches?: IntegrationPatch[]
    deliveries?: DeliveryRecord[]
    qualities?: QualityRun[]
    error?: string
  }>(res)
  if (!res.ok || !data.integration) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    integration: data.integration,
    patches: data.patches || [],
    deliveries: data.deliveries || [],
    qualities: data.qualities || [],
  }
}

export async function createIntegration(payload: {
  orchestration_run_id: string
  repository?: string
}): Promise<IntegrationRun> {
  const res = await fetch(apiUrl('/api/integrations'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{ integration?: IntegrationRun; error?: string }>(res)
  if (!res.ok || !data.integration) throw new Error(data.error || `HTTP ${res.status}`)
  return data.integration
}

export async function publishDelivery(
  deliveryId: string,
  body?: { dry_run?: boolean },
): Promise<{
  delivery: DeliveryRecord
  pull_request_url: string | null
  dry_run: boolean
  changed_files: string[]
}> {
  const res = await fetch(apiUrl(`/api/deliveries/${deliveryId}/publish`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  })
  const data = await readJson<{
    delivery?: DeliveryRecord
    pull_request_url?: string | null
    dry_run?: boolean
    changed_files?: string[]
    error?: string
  }>(res)
  if (!res.ok || !data.delivery) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    delivery: data.delivery,
    pull_request_url: data.pull_request_url ?? data.delivery.pull_request_url,
    dry_run: Boolean(data.dry_run),
    changed_files: data.changed_files || [],
  }
}

export async function integrationAction(
  runId: string,
  action:
    | 'collect'
    | 'apply'
    | 'quality'
    | 'deliver'
    | 'start'
    | 'complete'
    | 'fail'
    | 'cancel',
  body?: { reason?: string; result_summary?: string; dry_run?: boolean; command?: string },
): Promise<{
  integration?: IntegrationRun
  patches?: IntegrationPatch[]
  delivery?: DeliveryRecord
  quality?: QualityRun
  workspace?: string
  applied?: string[]
  rejected?: string[]
  created?: number
  skipped?: number | boolean
}> {
  const res = await fetch(apiUrl(`/api/integrations/${runId}/${action}`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  })
  const data = await readJson<{
    integration?: IntegrationRun
    patches?: IntegrationPatch[]
    delivery?: DeliveryRecord
    quality?: QualityRun
    workspace?: string
    applied?: string[]
    rejected?: string[]
    created?: number
    skipped?: number | boolean
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  if (action === 'deliver') {
    if (!data.delivery) throw new Error(data.error || `HTTP ${res.status}`)
    return { delivery: data.delivery }
  }
  if (action === 'quality') {
    if (!data.quality) throw new Error(data.error || `HTTP ${res.status}`)
    return { quality: data.quality, skipped: data.skipped }
  }
  if (!data.integration) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    integration: data.integration,
    patches: data.patches,
    workspace: data.workspace,
    applied: data.applied,
    rejected: data.rejected,
    created: data.created,
    skipped: data.skipped,
  }
}

export async function unbindRepository(full_name: string): Promise<void> {
  const res = await fetch(apiUrl('/api/repositories/unbind'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name }),
  })
  const data = await readJson<{ error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
}

export async function setRepositoryEnabled(full_name: string, enabled: boolean): Promise<void> {
  const res = await fetch(apiUrl('/api/repositories/enable'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name, enabled }),
  })
  const data = await readJson<{ error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
}

export async function listTasks(params?: {
  status?: string
  q?: string
  limit?: number
}): Promise<PlatformTask[]> {
  const qs = new URLSearchParams()
  if (params?.status && params.status !== 'all') qs.set('status', params.status)
  if (params?.q?.trim()) qs.set('q', params.q.trim())
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs}` : ''
  const res = await fetch(apiUrl(`/api/tasks${suffix}`), { credentials: 'same-origin' })
  const data = await readJson<{ tasks?: PlatformTask[]; error?: string; login_required?: boolean }>(res)
  if (res.status === 401) throw new Error('需要登录后查看任务')
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.tasks || []
}

export async function getTask(taskId: string): Promise<PlatformTaskDetail> {
  const res = await fetch(apiUrl(`/api/tasks/${encodeURIComponent(taskId)}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<PlatformTaskDetail & { error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function getTaskArtifact(taskId: string, kind: string): Promise<string> {
  const res = await fetch(
    apiUrl(`/api/tasks/${encodeURIComponent(taskId)}/artifacts/${encodeURIComponent(kind)}`),
    { credentials: 'same-origin' },
  )
  const text = await res.text()
  if (!res.ok) {
    try {
      const data = JSON.parse(text) as { error?: string }
      throw new Error(data.error || `HTTP ${res.status}`)
    } catch (err) {
      if (err instanceof Error && err.message && !err.message.startsWith('HTTP')) throw err
      throw new Error(text || `HTTP ${res.status}`)
    }
  }
  return text
}

export async function retryTask(taskId: string): Promise<PlatformTask | null> {
  const res = await fetch(apiUrl(`/api/tasks/${encodeURIComponent(taskId)}/retry`), {
    method: 'POST',
    credentials: 'same-origin',
  })
  const data = await readJson<{ ok?: boolean; task?: PlatformTask; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.task ?? null
}

export async function cancelTask(taskId: string): Promise<PlatformTask | null> {
  const res = await fetch(apiUrl(`/api/tasks/${encodeURIComponent(taskId)}/cancel`), {
    method: 'POST',
    credentials: 'same-origin',
  })
  const data = await readJson<{ ok?: boolean; task?: PlatformTask; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.task ?? null
}

export async function recoverTask(
  taskId: string,
  action: 'release' | 'requeue' = 'release',
): Promise<{
  ok: boolean
  task?: PlatformTask | null
  new_task?: PlatformTask | null
  action?: string
  error?: string
}> {
  const res = await fetch(apiUrl(`/api/tasks/${encodeURIComponent(taskId)}/recover`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action }),
  })
  const data = await readJson<{
    ok?: boolean
    task?: PlatformTask | null
    new_task?: PlatformTask | null
    action?: string
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { ok: true, ...data }
}

export async function recoverStaleTasks(
  action: 'release' | 'requeue' = 'release',
): Promise<{
  ok: boolean
  recovered_count?: number
  reclaimed_jobs?: number
  recovered?: Array<{ task_id: string; action?: string; new_task_id?: string }>
  error?: string
}> {
  const res = await fetch(apiUrl('/api/tasks/recover-stale'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action }),
  })
  const data = await readJson<{
    ok?: boolean
    recovered_count?: number
    reclaimed_jobs?: number
    recovered?: Array<{ task_id: string; action?: string; new_task_id?: string }>
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { ok: true, ...data }
}

export async function syncTaskArtifacts(taskId: string): Promise<PlatformTaskDetail & {
  ok: boolean
  run_url?: string | null
  run_id?: number | null
  matched_by?: string | null
}> {
  const res = await fetch(apiUrl(`/api/tasks/${encodeURIComponent(taskId)}/sync-artifacts`), {
    method: 'POST',
    credentials: 'same-origin',
  })
  const data = await readJson<
    PlatformTaskDetail & {
      ok?: boolean
      error?: string
      run_url?: string | null
      run_id?: number | null
      matched_by?: string | null
    }
  >(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { ...data, ok: true }
}

export interface ConsoleBootstrap {
  generated_at: string
  overview: PlatformOverview
  tasks: PlatformTask[]
  repositories: BoundRepository[]
  model_settings: ModelSettings
}

export async function fetchConsoleBootstrap(
  taskLimit = 200,
): Promise<ConsoleBootstrap> {
  const res = await fetch(
    apiUrl(`/api/console/bootstrap?task_limit=${encodeURIComponent(String(taskLimit))}`),
    { credentials: 'same-origin' },
  )
  const data = await readJson<ConsoleBootstrap & { error?: string }>(res)
  if (!res.ok || !data.overview) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return data
}

export async function fetchOverview(): Promise<PlatformOverview> {
  const res = await fetch(apiUrl('/api/overview'), { credentials: 'same-origin' })
  const data = await readJson<PlatformOverview & { error?: string; login_required?: boolean }>(res)
  if (res.status === 401) throw new Error('需要登录后查看概览')
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export interface CostReport {
  generated_at: string
  today_usd: number
  week_usd: number
  month_usd: number
  daily_cost_limit: number | null
  remaining_usd: number | null
  over_daily_limit: boolean
  hard_stop: boolean
  budget_reason: string
  by_model: Array<{ model: string; cost_usd: number }>
  by_mode: Array<{ mode: string; cost_usd: number }>
  by_repository: Array<{ repository: string; total_usd: number }>
  recent: Array<{
    id: string
    recorded_at: string
    cost_usd: number
    api_calls: number | null
    model_name: string | null
    mode: string | null
    repository: string | null
    task_id: string | null
    source: string
  }>
  source: string
  note: string
}

export async function fetchCostReport(): Promise<CostReport> {
  const res = await fetch(apiUrl('/api/costs'), { credentials: 'same-origin' })
  const data = await readJson<CostReport & { error?: string }>(res)
  if (res.status === 401) throw new Error('需要登录后查看成本')
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function fetchAuditLogs(params?: {
  action?: string
  resource_type?: string
  resource_id?: string
  correlation_id?: string
  q?: string
  limit?: number
}): Promise<AuditLogEntry[]> {
  const qs = new URLSearchParams()
  if (params?.action && params.action !== 'all') qs.set('action', params.action)
  if (params?.resource_type) qs.set('resource_type', params.resource_type)
  if (params?.resource_id) qs.set('resource_id', params.resource_id)
  if (params?.correlation_id) qs.set('correlation_id', params.correlation_id)
  if (params?.q) qs.set('q', params.q)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs}` : ''
  const res = await fetch(apiUrl(`/api/audit-logs${suffix}`), { credentials: 'same-origin' })
  const data = await readJson<{ logs?: AuditLogEntry[]; error?: string }>(res)
  if (res.status === 401) throw new Error('需要登录后查看审计日志')
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.logs || []
}

export async function fetchTrace(correlationId: string): Promise<{
  correlation_id: string
  logs: AuditLogEntry[]
  count: number
}> {
  const res = await fetch(apiUrl(`/api/traces/${encodeURIComponent(correlationId)}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    correlation_id?: string
    logs?: AuditLogEntry[]
    count?: number
    error?: string
  }>(res)
  if (res.status === 401) throw new Error('需要登录后查看 Trace')
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    correlation_id: data.correlation_id || correlationId,
    logs: data.logs || [],
    count: data.count || 0,
  }
}

export async function fetchRuntimes(): Promise<RuntimeDescriptor[]> {
  const res = await fetch(apiUrl('/api/runtimes'), { credentials: 'same-origin' })
  const data = await readJson<{ runtimes?: RuntimeDescriptor[] }>(res)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return data.runtimes || []
}

export async function getModelSettings(): Promise<ModelSettings> {
  const res = await fetch(apiUrl('/api/settings/model'), { credentials: 'same-origin' })
  const data = await readJson<ModelSettings & { error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function putModelSettings(input: ModelSettingsInput): Promise<ModelSettings> {
  const res = await fetch(apiUrl('/api/settings/model'), {
    method: 'PUT',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  const data = await readJson<{ ok?: boolean; settings?: ModelSettings; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  if (!data.settings) throw new Error('missing settings in response')
  return data.settings
}

export async function fetchWorkflows(params?: {
  orchestration_run_id?: string
}): Promise<WorkflowRun[]> {
  const qs = new URLSearchParams()
  if (params?.orchestration_run_id) {
    qs.set('orchestration_run_id', params.orchestration_run_id)
  }
  const suffix = qs.toString() ? `?${qs}` : ''
  const res = await fetch(apiUrl(`/api/workflows${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ workflows?: WorkflowRun[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.workflows || []
}

export async function fetchWorkflowDetail(runId: string): Promise<{
  workflow: WorkflowRun
  steps: WorkflowStep[]
  schema: Record<string, unknown>
}> {
  const res = await fetch(apiUrl(`/api/workflows/${runId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    workflow?: WorkflowRun
    steps?: WorkflowStep[]
    schema?: Record<string, unknown>
    error?: string
  }>(res)
  if (!res.ok || !data.workflow) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    workflow: data.workflow,
    steps: data.steps || [],
    schema: data.schema || {},
  }
}

export async function createWorkflowFromOrchestration(payload: {
  orchestration_run_id: string
  name?: string
}): Promise<{ workflow: WorkflowRun; steps: WorkflowStep[] }> {
  const res = await fetch(apiUrl('/api/workflows/from-orchestration'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    workflow?: WorkflowRun
    steps?: WorkflowStep[]
    error?: string
  }>(res)
  if (!res.ok || !data.workflow) throw new Error(data.error || `HTTP ${res.status}`)
  return { workflow: data.workflow, steps: data.steps || [] }
}

export async function workflowAction(
  runId: string,
  action: 'start' | 'pause' | 'resume' | 'cancel' | 'advance',
  body?: { fail?: boolean; error?: string },
): Promise<{ workflow: WorkflowRun; steps: WorkflowStep[] }> {
  const res = await fetch(apiUrl(`/api/workflows/${runId}/${action}`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  })
  const data = await readJson<{
    workflow?: WorkflowRun
    steps?: WorkflowStep[]
    error?: string
  }>(res)
  if (!res.ok || !data.workflow) throw new Error(data.error || `HTTP ${res.status}`)
  return { workflow: data.workflow, steps: data.steps || [] }
}

export async function fetchSkills(): Promise<Skill[]> {
  const res = await fetch(apiUrl('/api/skills'), { credentials: 'same-origin' })
  const data = await readJson<{ skills?: Skill[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.skills || []
}

export async function fetchSkillDetail(skillId: string): Promise<{
  skill: Skill
  versions: SkillVersion[]
  grants: SkillGrant[]
}> {
  const res = await fetch(apiUrl(`/api/skills/${skillId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    skill?: Skill
    versions?: SkillVersion[]
    grants?: SkillGrant[]
    error?: string
  }>(res)
  if (!res.ok || !data.skill) throw new Error(data.error || `HTTP ${res.status}`)
  return {
    skill: data.skill,
    versions: data.versions || [],
    grants: data.grants || [],
  }
}

export async function createSkill(payload: {
  slug: string
  name: string
  description?: string
  content: string
  publish?: boolean
}): Promise<{ skill: Skill; version: SkillVersion }> {
  const res = await fetch(apiUrl('/api/skills'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const data = await readJson<{
    skill?: Skill
    version?: SkillVersion
    error?: string
  }>(res)
  if (!res.ok || !data.skill || !data.version) {
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  return { skill: data.skill, version: data.version }
}

export async function skillAction(
  skillId: string,
  action: 'publish' | 'enable' | 'disable' | 'grant' | 'revoke',
  body?: { content?: string; template_id?: string | null },
): Promise<{
  skill?: Skill
  version?: SkillVersion
  grant?: SkillGrant
  ok?: boolean
}> {
  const res = await fetch(apiUrl(`/api/skills/${skillId}/${action}`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  })
  const data = await readJson<{
    skill?: Skill
    version?: SkillVersion
    grant?: SkillGrant
    ok?: boolean
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function fetchTemplateSkills(templateId: string): Promise<LoadedSkill[]> {
  const res = await fetch(apiUrl(`/api/agents/templates/${templateId}/skills`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ skills?: LoadedSkill[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.skills || []
}

export async function fetchValidationOverview(): Promise<ValidationOverview> {
  const res = await fetch(apiUrl('/api/validation/overview'), { credentials: 'same-origin' })
  const data = await readJson<ValidationOverview & { error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function fetchValidationSuites(): Promise<ValidationSuite[]> {
  const res = await fetch(apiUrl('/api/validation/suites'), { credentials: 'same-origin' })
  const data = await readJson<{ suites?: ValidationSuite[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.suites || []
}

export async function fetchValidationSuite(
  suiteId: string,
): Promise<{ suite: ValidationSuite; cases: ValidationCase[] }> {
  const res = await fetch(apiUrl(`/api/validation/suites/${suiteId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    suite?: ValidationSuite
    cases?: ValidationCase[]
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { suite: data.suite!, cases: data.cases || [] }
}

export async function fetchValidationCases(suiteId?: string): Promise<ValidationCase[]> {
  const qs = suiteId ? `?suite_id=${encodeURIComponent(suiteId)}` : ''
  const res = await fetch(apiUrl(`/api/validation/cases${qs}`), { credentials: 'same-origin' })
  const data = await readJson<{ cases?: ValidationCase[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.cases || []
}

export async function fetchValidationCase(
  caseId: string,
): Promise<{ case: ValidationCase; suite: ValidationSuite | null }> {
  const res = await fetch(apiUrl(`/api/validation/cases/${caseId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    case?: ValidationCase
    suite?: ValidationSuite | null
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { case: data.case!, suite: data.suite ?? null }
}

export async function fetchValidationCaseHistory(
  caseId: string,
): Promise<{ case: ValidationCase; history: ValidationCaseRun[] }> {
  const res = await fetch(apiUrl(`/api/validation/cases/${caseId}/history`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    case?: ValidationCase
    history?: ValidationCaseRun[]
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { case: data.case!, history: data.history || [] }
}

export async function runValidationSuite(
  suiteId: string,
  opts?: { sync?: boolean; environment_id?: string },
): Promise<ValidationRun> {
  const res = await fetch(apiUrl(`/api/validation/suites/${suiteId}/runs`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(opts || {}),
  })
  const data = await readJson<{ run?: ValidationRun; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.run!
}

export async function runValidationCase(
  caseId: string,
  opts?: { sync?: boolean; environment_id?: string },
): Promise<ValidationRun> {
  const res = await fetch(apiUrl(`/api/validation/cases/${caseId}/runs`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(opts || {}),
  })
  const data = await readJson<{ run?: ValidationRun; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.run!
}

export async function fetchValidationRuns(params?: {
  status?: string
  run_type?: string
  limit?: number
}): Promise<ValidationRun[]> {
  const qs = new URLSearchParams()
  if (params?.status) qs.set('status', params.status)
  if (params?.run_type) qs.set('run_type', params.run_type)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs}` : ''
  const res = await fetch(apiUrl(`/api/validation/runs${suffix}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ runs?: ValidationRun[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.runs || []
}

export async function fetchValidationRun(
  runId: string,
): Promise<{ run: ValidationRun; case_runs: ValidationCaseRun[] }> {
  const res = await fetch(apiUrl(`/api/validation/runs/${runId}`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    run?: ValidationRun
    case_runs?: ValidationCaseRun[]
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { run: data.run!, case_runs: data.case_runs || [] }
}

export async function fetchValidationRunCases(
  runId: string,
): Promise<{ run: ValidationRun; case_runs: ValidationCaseRun[] }> {
  const res = await fetch(apiUrl(`/api/validation/runs/${runId}/cases`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{
    run?: ValidationRun
    case_runs?: ValidationCaseRun[]
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { run: data.run!, case_runs: data.case_runs || [] }
}

export async function fetchValidationRunLogs(
  runId: string,
  afterId = 0,
): Promise<{ status: string; logs: ValidationLogEntry[] }> {
  const res = await fetch(
    apiUrl(`/api/validation/runs/${runId}/logs?after_id=${afterId}`),
    { credentials: 'same-origin' },
  )
  const data = await readJson<{
    status?: string
    logs?: ValidationLogEntry[]
    error?: string
  }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return { status: data.status || '', logs: data.logs || [] }
}

export async function fetchValidationEvidence(runId: string): Promise<ValidationEvidence[]> {
  const res = await fetch(apiUrl(`/api/validation/runs/${runId}/evidence`), {
    credentials: 'same-origin',
  })
  const data = await readJson<{ evidence?: ValidationEvidence[]; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.evidence || []
}

export async function cancelValidationRun(runId: string): Promise<ValidationRun> {
  const res = await fetch(apiUrl(`/api/validation/runs/${runId}/cancel`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
  const data = await readJson<{ run?: ValidationRun; error?: string }>(res)
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data.run!
}
