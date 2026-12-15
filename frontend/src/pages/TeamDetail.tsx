import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { ReactNode } from 'react'
import { Icon } from '../components/common/Icon'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { friendlyError } from '../lib/errors'
import { formatDateTime } from '../lib/format'
import { formatRelativeTime } from '../lib/taskCopy'
import {
  executionDuration,
  executionStatusMeta,
  isExecutionActive,
} from '../lib/agentCopy'
import {
  fetchAgentExecutions,
  fetchAgentInstances,
  fetchAgentTemplateDetail,
  setAgentTemplateEnabled,
} from '../lib/platformApi'
import type {
  AgentExecution,
  AgentInstance,
  AgentTemplate,
  AgentTemplateVersion,
} from '../types/platform'

function PropRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 py-1.5 text-[12px]">
      <span className="w-[80px] shrink-0 text-text-faint">{label}</span>
      <span className="min-w-0 flex-1 break-words text-text">{children}</span>
    </div>
  )
}

export function TeamDetailPage() {
  const { templateId } = useParams<{ templateId: string }>()
  const [template, setTemplate] = useState<AgentTemplate | null>(null)
  const [version, setVersion] = useState<AgentTemplateVersion | null>(null)
  const [instances, setInstances] = useState<AgentInstance[]>([])
  const [executions, setExecutions] = useState<AgentExecution[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    async (silent = false) => {
      if (!templateId) {
        setLoading(false)
        setError('缺少智能体编号')
        return
      }
      if (silent) setRefreshing(true)
      else setLoading(true)
      setError(null)
      try {
        const detail = await fetchAgentTemplateDetail(templateId)
        const [instanceList, executionList] = await Promise.all([
          fetchAgentInstances(templateId),
          fetchAgentExecutions(),
        ])
        setTemplate(detail.template)
        setVersion(detail.latest_version)
        setInstances(instanceList)
        const ids = new Set(instanceList.map((instance) => instance.id))
        setExecutions(
          executionList.filter((execution) =>
            ids.has(execution.agent_instance_id),
          ),
        )
      } catch (err) {
        setError(friendlyError(err))
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [templateId],
  )

  useEffect(() => {
    setTemplate(null)
    setVersion(null)
    setInstances([])
    setExecutions([])
    void load()
  }, [load])

  const running = useMemo(
    () =>
      executions
        .filter((execution) => isExecutionActive(execution.status))
        .sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        ),
    [executions],
  )

  const recent = useMemo(
    () =>
      [...executions]
        .sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        )
        .slice(0, 12),
    [executions],
  )

  const finished = executions.filter(
    (execution) => !isExecutionActive(execution.status),
  )
  const succeeded = finished.filter(
    (execution) => executionStatusMeta(execution.status).label === '成功',
  )
  const successRate =
    finished.length > 0 ? Math.round((succeeded.length / finished.length) * 100) : null

  async function toggleEnabled() {
    if (!template) return
    setBusy(true)
    try {
      const next = await setAgentTemplateEnabled(template.id, !template.enabled)
      setTemplate(next)
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading && !template) {
    return (
      <div className="p-5">
        <div className="h-4 w-28 animate-pulse rounded bg-surface-hover" />
        <div className="mt-4 flex gap-3">
          <div className="h-12 w-12 animate-pulse rounded-xl bg-surface-hover" />
          <div className="h-12 w-64 animate-pulse rounded bg-surface-hover" />
        </div>
        <div className="mt-6 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="h-64 animate-pulse rounded-xl bg-surface-hover" />
          <div className="h-64 animate-pulse rounded-xl bg-surface-hover" />
        </div>
      </div>
    )
  }

  if (error && !template) {
    return (
      <div className="p-6">
        <div className="rounded-xl border border-border bg-surface px-6 py-10 text-center">
          <Icon name="alert" className="mx-auto h-5 w-5 text-danger" />
          <p className="mt-3 text-[13px] font-medium text-text">
            暂时打不开这个智能体
          </p>
          <p className="mt-1 text-[12px] text-text-muted">{error}</p>
          <Link
            to="/team"
            className="mt-4 inline-flex h-8 items-center rounded-md border border-border px-3 text-[12px] text-text hover:bg-surface-hover"
          >
            返回团队
          </Link>
        </div>
      </div>
    )
  }

  if (!template) return null

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '智能体', to: '/team' }]}
        leaf={template.name}
        actions={
          <>
            <HeaderButton title="刷新" onClick={() => void load(true)}>
              {refreshing ? (
                <Icon name="loader" className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Icon name="refresh" className="h-3.5 w-3.5" />
              )}
            </HeaderButton>
            <button
              type="button"
              disabled={busy}
              onClick={() => void toggleEnabled()}
              className={`inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-[12px] font-medium transition disabled:opacity-50 ${
                template.enabled
                  ? 'border border-border bg-surface text-text hover:bg-surface-hover'
                  : 'bg-text text-white hover:bg-text/90'
              }`}
            >
              {busy ? <Icon name="loader" className="h-3.5 w-3.5 animate-spin" /> : null}
              {template.enabled ? '停用' : '启用'}
            </button>
          </>
        }
      />

      <div className="mx-auto grid w-full max-w-[1400px] min-w-0 lg:grid-cols-[minmax(0,1fr)_320px]">
        <main className="min-w-0 px-4 py-5 sm:px-6 lg:px-8">
          <div className="flex items-start gap-3">
            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-[#f1e9f8] text-[#6d4399]">
              <Icon name="bot" className="h-6 w-6" />
            </span>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate text-[24px] font-semibold tracking-[-0.02em] text-text">
                  {template.name}
                </h1>
                <span
                  className={`h-2 w-2 rounded-full ${
                    template.enabled ? 'bg-success' : 'bg-text-faint/50'
                  }`}
                />
              </div>
              <p className="mt-0.5 text-[12px] text-text-muted">
                {template.role || template.slug}
                {running.length > 0 ? ' · 正在工作' : ' · 空闲'}
              </p>
            </div>
          </div>

          <p className="mt-4 max-w-3xl text-[13px] leading-6 text-text-muted">
            {template.description || '这个智能体还没有描述。'}
          </p>

          {error ? (
            <div className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">
              {error}
            </div>
          ) : null}

          <section className="mt-5 rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center gap-2 border-b border-border px-3.5">
              <span className="text-[12px] font-semibold text-text">当前运行</span>
              <span className="text-[10px] text-text-faint">{running.length}</span>
            </div>
            {running.length > 0 ? (
              <div className="divide-y divide-border">
                {running.map((execution) => {
                  const status = executionStatusMeta(execution.status)
                  return (
                    <div
                      key={execution.id}
                      className="flex items-center gap-3 px-3.5 py-3"
                    >
                      <span
                        className={`flex h-8 w-8 items-center justify-center rounded-lg ${status.badge}`}
                      >
                        <Icon name="zap" className="h-4 w-4" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12px] font-medium text-text">
                          {execution.repository || '未指定仓库'} ·{' '}
                          {execution.mode || '任务'}
                        </div>
                        <div className="text-[10px] text-text-faint">
                          开始于 {formatRelativeTime(execution.started_at || execution.created_at)} ·{' '}
                          {executionDuration(execution)}
                        </div>
                      </div>
                      {execution.platform_task_id ? (
                        <Link
                          to={`/tasks/${execution.platform_task_id}`}
                          className="inline-flex h-7 items-center rounded-md border border-border px-2.5 text-[11px] text-text hover:bg-surface-hover"
                        >
                          打开
                        </Link>
                      ) : null}
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="px-3.5 py-6 text-center text-[11px] text-text-faint">
                当前没有运行中的任务。
              </div>
            )}
          </section>

          <section className="mt-4 rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
              <h2 className="text-[12px] font-semibold text-text">最近工作</h2>
              <span className="text-[10px] text-text-faint">
                {executions.length} 次运行
              </span>
            </div>
            {recent.length > 0 ? (
              <div className="divide-y divide-border">
                {recent.map((execution) => {
                  const status = executionStatusMeta(execution.status)
                  return (
                    <div
                      key={execution.id}
                      className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 px-3.5 py-2.5 sm:grid-cols-[auto_minmax(0,1fr)_110px_80px_88px]"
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
                          {execution.repository || '—'} · {execution.mode || '任务'}
                        </div>
                        <div className="truncate text-[10px] text-text-faint">
                          {execution.platform_task_id
                            ? `任务 ${execution.platform_task_id.slice(0, 8)}`
                            : execution.id}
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
              <div className="px-3.5 py-8 text-center text-[11px] text-text-faint">
                还没有运行记录。
              </div>
            )}
          </section>

          {version?.prompt ? (
            <details className="mt-4 rounded-xl border border-border bg-surface">
              <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-3 text-[12px] font-medium text-text">
                <span>指令模板</span>
                <Icon name="chevron-down" className="h-3.5 w-3.5 text-text-faint" />
              </summary>
              <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-words border-t border-border px-3.5 py-3 font-mono text-[10px] leading-4 text-text-muted">
                {version.prompt}
              </pre>
            </details>
          ) : null}
        </main>

        <aside className="border-t border-border bg-sidebar/50 px-4 py-4 lg:border-l lg:border-t-0">
          <h2 className="text-[12px] font-semibold text-text">属性</h2>
          <div className="mt-2 divide-y divide-border/70">
            <PropRow label="状态">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={`h-2 w-2 rounded-full ${
                    template.enabled ? 'bg-success' : 'bg-text-faint/50'
                  }`}
                />
                {template.enabled ? '已启用' : '已停用'}
              </span>
            </PropRow>
            <PropRow label="角色">{template.role || '—'}</PropRow>
            <PropRow label="模型">{version?.model || '默认'}</PropRow>
            <PropRow label="最大步数">{version?.max_steps ?? '—'}</PropRow>
            <PropRow label="成本上限">
              {version?.cost_limit != null ? `$${version.cost_limit}` : '—'}
            </PropRow>
            <PropRow label="超时">
              {version?.timeout_seconds != null
                ? `${version.timeout_seconds}s`
                : '—'}
            </PropRow>
            <PropRow label="实例">{instances.length}</PropRow>
            <PropRow label="成功率">
              {successRate != null ? `${successRate}%` : '—'}
            </PropRow>
            <PropRow label="运行次数">{executions.length}</PropRow>
            <PropRow label="创建">{formatDateTime(template.created_at)}</PropRow>
            <PropRow label="版本">
              v{version?.version_no ?? 1}
            </PropRow>
          </div>

          {version && version.capabilities.length > 0 ? (
            <div className="mt-4">
              <div className="text-[11px] font-medium text-text-faint">能力</div>
              <div className="mt-1.5 flex flex-wrap gap-1">
                {version.capabilities.map((capability) => (
                  <span
                    key={capability}
                    className="rounded bg-surface-hover px-1.5 py-0.5 text-[10px] text-text-muted"
                  >
                    {capability}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          {version && version.tools.length > 0 ? (
            <div className="mt-4">
              <div className="text-[11px] font-medium text-text-faint">工具</div>
              <div className="mt-1.5 flex flex-wrap gap-1">
                {version.tools.map((tool) => (
                  <span
                    key={tool}
                    className="rounded bg-surface-hover px-1.5 py-0.5 font-mono text-[10px] text-text-muted"
                  >
                    {tool}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  )
}
