import {
  createOrchestration,
  createPlan,
  createRequirement,
  orchestrationAction,
} from './platformApi'
import { friendlyError } from './errors'
import type { TaskMode } from './taskCopy'

export interface SimpleTaskInput {
  repository: string
  projectId?: number | null
  mode: TaskMode
  title: string
  description: string
  acceptance?: string
  affectedPaths?: string[]
  issueNumber?: number | null
  priority?: 'low' | 'medium' | 'high'
}

interface OutcomeBase {
  requirementId: string
  planId: string
  planStatus: string
  riskLevel: string | null
  reason: string | null
  decisionId: string | null
  orchestrationId: string | null
  taskIds: string[]
}

export type SimpleTaskOutcome =
  | (OutcomeBase & { kind: 'started'; warning: null })
  | (OutcomeBase & { kind: 'approval'; warning: null })
  | (OutcomeBase & { kind: 'rejected'; warning: null })
  | (OutcomeBase & { kind: 'created'; warning: string })

const ROLE_BY_MODE: Record<TaskMode, string> = {
  fix: 'coder',
  explain: 'explainer',
  review: 'reviewer',
  ci_fix: 'coder',
}

const REQ_TYPE_BY_MODE: Record<TaskMode, string> = {
  fix: 'Bug',
  explain: 'Other',
  review: 'Chore',
  ci_fix: 'Bug',
}

const DEFAULT_ACCEPTANCE: Record<TaskMode, string> = {
  fix: '问题已修复，相关行为经过验证，没有引入明显回归。',
  explain: '说明覆盖代码目的、关键逻辑、影响范围和可执行建议。',
  review: '指出主要缺陷、回归风险和改进建议，并给出明确结论。',
  ci_fix: 'CI 失败原因已定位，构建或测试通过。',
}

export async function createSimpleTask(input: SimpleTaskInput): Promise<SimpleTaskOutcome> {
  const title = input.title.trim()
  if (!title) throw new Error('title_required')
  const description = input.description.trim()
  if (!description) throw new Error('description_required')

  const issuePrefix = input.mode === 'review' ? '关联 PR' : '关联 Issue'
  const issueLine =
    input.issueNumber != null && input.issueNumber > 0
      ? `${issuePrefix}：#${input.issueNumber}`
      : ''
  const fullDescription = [description, issueLine].filter(Boolean).join('\n\n')

  const requirement = await createRequirement({
    title,
    description: fullDescription,
    project_id: input.projectId ?? undefined,
    req_type: REQ_TYPE_BY_MODE[input.mode],
    priority: input.priority || 'medium',
    repository: input.repository,
  })

  const planResult = await createPlan({
    project_id: requirement.project_id,
    title,
    goal: fullDescription,
    scope: input.repository,
    requirement_id: requirement.id,
    tasks: [
      {
        title,
        description: fullDescription,
        acceptance: input.acceptance?.trim() || DEFAULT_ACCEPTANCE[input.mode],
        suggested_role: ROLE_BY_MODE[input.mode],
        affected_paths: input.affectedPaths || [],
      },
    ],
  })

  const base: OutcomeBase = {
    requirementId: requirement.id,
    planId: planResult.plan.id,
    planStatus: planResult.plan.status,
    riskLevel: planResult.plan.risk_level || null,
    reason: planResult.plan.risk_reason || planResult.plan.policy_decision || null,
    decisionId: planResult.decision?.id ?? null,
    orchestrationId: null,
    taskIds: [],
  }

  if (planResult.plan.status === 'AWAITING_APPROVAL') {
    return { ...base, kind: 'approval', warning: null }
  }
  if (planResult.plan.status === 'REJECTED') {
    return { ...base, kind: 'rejected', warning: null }
  }
  if (planResult.plan.status !== 'READY' && planResult.plan.status !== 'APPROVED') {
    return {
      ...base,
      kind: 'created',
      warning: `任务计划当前状态为 ${planResult.plan.status}，没有自动启动。`,
    }
  }

  let orchestrationId: string
  try {
    const created = await createOrchestration({
      plan_id: planResult.plan.id,
      max_agents: 1,
      max_concurrency: 1,
    })
    orchestrationId = created.orchestration.id
  } catch (error) {
    return {
      ...base,
      kind: 'created',
      warning: `任务已保存，但启动失败：${friendlyError(error)}`,
    }
  }

  const withOrchestration = { ...base, orchestrationId }
  try {
    const started = await orchestrationAction(orchestrationId, 'start')
    const taskIds = started.executions
      .map((execution) => execution.platform_task_id)
      .filter((id): id is string => Boolean(id))
    return { ...withOrchestration, kind: 'started', taskIds, warning: null }
  } catch (error) {
    return {
      ...withOrchestration,
      kind: 'created',
      warning: `任务已创建，但暂时没有启动：${friendlyError(error)}`,
    }
  }
}
