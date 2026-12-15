import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { friendlyError } from '../lib/errors'
import { formatRelativeTime } from '../lib/taskCopy'
import {
  executionDuration,
  executionStatusMeta,
  isExecutionActive,
} from '../lib/agentCopy'
import {
  fetchAgentExecutions,
  fetchAgentInstances,
  fetchAgentTemplates,
} from '../lib/platformApi'
import type {
  AgentExecution,
  AgentInstance,
  AgentTemplate,
} from '../types/platform'

function Kpi({
  label,
  value,
  hint,
}: {
  label: string
  value: string
  hint: string
}) {
  return (
    <div className="rounded-xl border border-border bg-surface p-3.5">
      <div className="text-[11px] font-medium text-text-muted">{label}</div>
      <div className="mt-2 text-[22px] font-semibold leading-none tracking-tight text-text">
        {value}
      </div>
      <div className="mt-1.5 truncate text-[10px] text-text-faint">{hint}</div>
    </div>
  )
}

function templateStats(
  template: AgentTemplate,
  instances: AgentInstance[],
  executions: AgentExecution[],
  instanceById: Map<string, AgentInstance>,
) {
  const templateInstances = instances.filter(
    (instance) => instance.template_id === template.id,
  )
  const ids = new Set(templateInstances.map((instance) => instance.id))
  const templateExecutions = executions.filter((execution) =>
    ids.has(execution.agent_instance_id),
  )
  const running = templateExecutions.filter((execution) =>
    isExecutionActive(execution.status),
  )
  const finished = templateExecutions.filter(
    (execution) =>
      !isExecutionActive(execution.status) &&
      executionStatusMeta(execution.status).label !== '未知',
  )
  const succeeded = finished.filter(
    (execution) => executionStatusMeta(execution.status).label === '成功',
  )
  const successRate =
    finished.length > 0 ? Math.round((succeeded.length / finished.length) * 100) : null
  const latest = [...templateExecutions].sort(
    (a, b) =>
      new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
  )[0]
  // Keep the instance map argument meaningful for callers that only have IDs.
  void instanceById
  return {
    instances: templateInstances,
    executions: templateExecutions,
    running,
    successRate,
    latest,
  }
}

export function TeamPage() {
  const [templates, setTemplates] = useState<AgentTemplate[]>([])
  const [instances, setInstances] = useState<AgentInstance[]>([])
  const [executions, setExecutions] = useState<AgentExecution[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async (silent = false) => {
    if (silent) setRefreshing(true)
    else setLoading(true)
    setError(null)
    const [templateResult, instanceResult, executionResult] =
      await Promise.allSettled([
        fetchAgentTemplates(true),
        fetchAgentInstances(),
        fetchAgentExecutions({ limit: 100 }),
      ])
    if (templateResult.status === 'fulfilled') setTemplates(templateResult.value)
    if (instanceResult.status === 'fulfilled') setInstances(instanceResult.value)
    if (executionResult.status === 'fulfilled') setExecutions(executionResult.value)
    if (
      templateResult.status === 'rejected' &&
      instanceResult.status === 'rejected'
    ) {
      setError(
        friendlyError(
          templateResult.status === 'rejected'
            ? templateResult.reason
            : instanceResult.status === 'rejected'
              ? instanceResult.reason
              : null,
        ),
      )
    }
    setLoading(false)
    setRefreshing(false)
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const instanceById = useMemo(() => {
    const map = new Map<string, AgentInstance>()
    for (const instance of instances) map.set(instance.id, instance)
    return map
  }, [instances])

  const runningExecutions = useMemo(
    () =>
      executions
        .filter((execution) => isExecutionActive(execution.status))
        .sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        ),
    [executions],
  )

  const recentExecutions = useMemo(
    () =>
      [...executions]
        .sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        )
        .slice(0, 8),
    [executions],
  )

  const statsByTemplate = useMemo(() => {
    const map = new Map<
      string,
      ReturnType<typeof templateStats>
    >()
    for (const template of templates) {
      map.set(
        template.id,
        templateStats(template, instances, executions, instanceById),
      )
    }
    return map
  }, [executions, instanceById, instances, templates])

  const totalFinished = executions.filter(
    (execution) => !isExecutionActive(execution.status),
  ).length
  const totalSucceeded = executions.filter(
    (execution) => executionStatusMeta(execution.status).label === '成功',
  ).length
  const successRate =
    totalFinished > 0 ? Math.round((totalSucceeded / totalFinished) * 100) : 0
  const enabledCount = templates.filter((template) => template.enabled).length

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf={
          <span className="flex items-center gap-1.5">
            智能体
            <span className="rounded bg-surface-hover px-1.5 py-0.5 text-[10px] font-normal tabular-nums text-text-faint">
              {templates.length}
            </span>
          </span>
        }
        actions={
          <>
            <HeaderButton title="刷新" onClick={() => void load(true)}>
              {refreshing ? (
                <Icon name="loader" className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Icon name="refresh" className="h-3.5 w-3.5" />
              )}
            </HeaderButton>
            <Link
              to="/agents"
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-text px-3 text-[12px] font-medium text-white transition hover:bg-text/90"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              管理智能体
            </Link>
          </>
        }
      />

      <div className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-text">
            团队
          </h1>
          <p className="text-[12px] text-text-muted">
            每个智能体负责一种工作：修复、审查、解释或处理 CI 失败。
          </p>
        </div>

        {error ? (
          <div className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">
            {error}
          </div>
        ) : null}

        <div className="mt-4 grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <Kpi
            label="已启用"
            value={String(enabledCount)}
            hint={`${templates.length} 个模板`}
          />
          <Kpi
            label="正在工作"
            value={String(runningExecutions.length)}
            hint={runningExecutions.length ? '有运行中的任务' : '当前空闲'}
          />
          <Kpi
            label="实例"
            value={String(instances.length)}
            hint={`${instances.filter((instance) => instance.status === 'RUNNING').length} 个运行中`}
          />
          <Kpi
            label="成功率"
            value={`${successRate}%`}
            hint={`${totalSucceeded} / ${totalFinished} 次运行`}
          />
        </div>

        {runningExecutions.length > 0 ? (
          <section className="mt-4 rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center gap-2 border-b border-border px-3.5">
              <span className="h-2 w-2 animate-pulse rounded-full bg-amber-500" />
              <h2 className="text-[12px] font-semibold text-text">正在工作</h2>
              <span className="text-[11px] text-text-faint">
                {runningExecutions.length}
              </span>
            </div>
            <div className="divide-y divide-border">
              {runningExecutions.slice(0, 5).map((execution) => {
                const instance = instanceById.get(execution.agent_instance_id)
                const template = templates.find(
                  (item) => item.id === instance?.template_id,
                )
                const status = executionStatusMeta(execution.status)
                return (
                  <div
                    key={execution.id}
                    className="flex items-center gap-3 px-3.5 py-2.5"
                  >
                    <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[#f1e9f8] text-[#6d4399]">
                      <Icon name="bot" className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[12px] font-medium text-text">
                        {template?.name || instance?.name || '智能体'}
                      </div>
                      <div className="truncate text-[10px] text-text-faint">
                        {execution.repository || '未指定仓库'} ·{' '}
                        {execution.adapter}
                      </div>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${status.badge}`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${status.dot}`} />
                      {status.label}
                    </span>
                    {execution.platform_task_id ? (
                      <Link
                        to={`/tasks/${execution.platform_task_id}`}
                        className="text-[10px] text-text-muted hover:text-text"
                      >
                        打开任务
                      </Link>
                    ) : null}
                  </div>
                )
              })}
            </div>
          </section>
        ) : null}

        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {loading && templates.length === 0
            ? Array.from({ length: 6 }).map((_, index) => (
                <div
                  key={index}
                  className="h-[136px] animate-pulse rounded-xl bg-surface-hover"
                />
              ))
            : templates.map((template) => {
                const stats = statsByTemplate.get(template.id)
                const running = stats?.running.length || 0
                return (
                  <Link
                    key={template.id}
                    to={`/team/${template.id}`}
                    className="group flex flex-col rounded-xl border border-border bg-surface p-4 transition hover:border-border-strong hover:bg-surface-hover/30"
                  >
                    <div className="flex items-start gap-3">
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#f1e9f8] text-[#6d4399]">
                        <Icon name="bot" className="h-5 w-5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-[13px] font-semibold text-text">
                            {template.name}
                          </span>
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              template.enabled ? 'bg-success' : 'bg-text-faint/50'
                            }`}
                          />
                        </div>
                        <div className="truncate text-[11px] text-text-faint">
                          {template.role || template.slug}
                        </div>
                      </div>
                      {running > 0 ? (
                        <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] text-amber-700">
                          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-amber-500" />
                          {running}
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-3 line-clamp-2 min-h-[32px] text-[11px] leading-4 text-text-muted">
                      {template.description || '暂无描述'}
                    </p>
                    <div className="mt-3 flex items-center justify-between border-t border-border/70 pt-2.5 text-[10px] text-text-faint">
                      <span>{stats?.instances.length || 0} 个实例</span>
                      <span>
                        {stats?.successRate != null
                          ? `${stats.successRate}% 成功`
                          : '暂无运行'}
                      </span>
                      <span>
                        {stats?.latest
                          ? formatRelativeTime(stats.latest.created_at)
                          : '—'}
                      </span>
                    </div>
                  </Link>
                )
              })}
        </div>

        <section className="mt-4 rounded-xl border border-border bg-surface">
          <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
            <h2 className="text-[12px] font-semibold text-text">最近工作</h2>
            <span className="text-[10px] text-text-faint">
              {executions.length} 次运行
            </span>
          </div>
          {recentExecutions.length > 0 ? (
            <div className="divide-y divide-border">
              {recentExecutions.map((execution) => {
                const instance = instanceById.get(execution.agent_instance_id)
                const template = templates.find(
                  (item) => item.id === instance?.template_id,
                )
                const status = executionStatusMeta(execution.status)
                return (
                  <div
                    key={execution.id}
                    className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 px-3.5 py-2.5 sm:grid-cols-[auto_minmax(0,1fr)_140px_90px_92px]"
                  >
                    <span
                      className={`flex h-5 w-5 items-center justify-center rounded-full ${status.badge}`}
                    >
                      <Icon
                        name={
                          status.label === '成功'
                            ? 'check'
                            : status.label === '失败'
                              ? 'x-circle'
                              : 'refresh'
                        }
                        className="h-3 w-3"
                      />
                    </span>
                    <div className="min-w-0">
                      <div className="truncate text-[12px] text-text">
                        {template?.name || instance?.name || '智能体'} ·{' '}
                        {execution.mode || '任务'}
                      </div>
                      <div className="truncate text-[10px] text-text-faint">
                        {execution.repository || '—'}
                        {execution.platform_task_id
                          ? ` · 任务 ${execution.platform_task_id.slice(0, 8)}`
                          : ''}
                      </div>
                    </div>
                    <span className={`hidden text-[11px] sm:block ${status.text}`}>
                      {status.label}
                    </span>
                    <span className="hidden text-[10px] text-text-faint sm:block">
                      {executionDuration(execution)}
                    </span>
                    <span className="text-right text-[10px] text-text-faint">
                      {formatRelativeTime(execution.created_at)}
                    </span>
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="px-4 py-10 text-center text-[12px] text-text-faint">
              智能体开始工作后，运行记录会出现在这里。
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
