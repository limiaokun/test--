import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { ReactNode } from 'react'
import { friendlyError } from '../lib/errors'
import { formatDateTime } from '../lib/format'
import {
  cancelTask,
  getTask,
  getTaskArtifact,
  recoverTask,
  retryTask,
  syncTaskArtifacts,
} from '../lib/platformApi'
import {
  displayIssueRef,
  displayTaskTitle,
  formatRelativeTime,
  isTaskActiveStatus,
  modeMeta,
  needsAttention,
  taskStatusMeta,
} from '../lib/taskCopy'
import { parseTaskResult } from '../lib/taskResult'
import type { PlatformTaskDetail } from '../types/platform'
import { Icon } from '../components/common/Icon'
import { ConfirmDialog } from '../components/common/ConfirmDialog'
import { Spinner } from '../components/common/ui'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { TaskStatusPill } from '../components/tasks/TaskStatusPill'

const BACKEND_LABELS: Record<string, string> = {
  api: 'API 模型',
  'claude-code': 'Claude Code',
  codex: 'Codex',
  'cursor-agent': 'Cursor Agent',
  'deepseek-harness': 'DeepSeek Harness',
}

function backendLabel(value?: string | null): string {
  const key = (value || 'api').toLowerCase()
  return BACKEND_LABELS[key] || value || 'API 模型'
}

const ARTIFACT_LABELS: Record<string, string> = {
  agent_result: 'AI 返回结果',
  patch: '代码补丁',
  agent_log: 'Agent 运行日志',
  cost_report: '成本报告',
  model_report: '模型报告',
  sandbox_report: '沙箱报告',
  test_output: '测试输出',
  prepare_log: '准备日志',
  publish_report: '发布报告',
  reply_report: '回复报告',
}

function artifactLabel(kind: string): string {
  return ARTIFACT_LABELS[kind] || kind
}

function formatMoney(value: unknown): string {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  if (number === 0) return '$0'
  return `$${number.toFixed(number < 0.01 ? 6 : 2)}`
}

function Panel({
  title,
  action,
  children,
  className = '',
}: {
  title?: string
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-xl border border-border bg-surface ${className}`}>
      {title ? (
        <div className="flex h-10 items-center justify-between gap-3 border-b border-border px-3.5">
          <h2 className="text-[12px] font-semibold text-text">{title}</h2>
          {action}
        </div>
      ) : null}
      {children}
    </section>
  )
}

function PropRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 py-1.5 text-[12px]">
      <span className="w-[84px] shrink-0 text-text-faint">{label}</span>
      <span className="min-w-0 flex-1 break-words text-text">{children}</span>
    </div>
  )
}

function StatusDot({ status }: { status?: string | null }) {
  const meta = taskStatusMeta(status)
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`h-2 w-2 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  )
}

export function TaskDetailPage() {
  const { taskId } = useParams<{ taskId: string }>()
  const [detail, setDetail] = useState<PlatformTaskDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [cancelConfirmOpen, setCancelConfirmOpen] = useState(false)
  const [expandedArtifact, setExpandedArtifact] = useState<string | null>(null)
  const [artifactLoading, setArtifactLoading] = useState(false)
  const [artifactText, setArtifactText] = useState('')
  const [artifactError, setArtifactError] = useState<string | null>(null)
  const [agentResult, setAgentResult] = useState('')
  const [agentResultLoading, setAgentResultLoading] = useState(false)
  const [agentResultError, setAgentResultError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const loadedAgentResultKey = useRef<string | null>(null)

  const load = useCallback(
    async (silent = false) => {
      if (!taskId) {
        setLoading(false)
        setError('缺少任务编号')
        return
      }
      if (silent) setRefreshing(true)
      else setLoading(true)
      try {
        const next = await getTask(taskId)
        setDetail(next)
        setError(null)
      } catch (err) {
        setError(friendlyError(err))
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [taskId],
  )

  useEffect(() => {
    setDetail(null)
    setError(null)
    setActionError(null)
    setActionNotice(null)
    setExpandedArtifact(null)
    setAgentResult('')
    loadedAgentResultKey.current = null
    void load(false)
  }, [load])

  const task = detail?.task
  const active = isTaskActiveStatus(task?.status)

  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load(true)
    }, 6000)
    return () => window.clearInterval(timer)
  }, [active, load])

  const agentResultMeta = detail?.artifacts.find(
    (artifact) => artifact.kind === 'agent_result',
  )
  const agentResultKey = agentResultMeta
    ? `${agentResultMeta.attempt_id}:${agentResultMeta.bytes}:${agentResultMeta.created_at}`
    : null

  useEffect(() => {
    if (!taskId || !agentResultMeta || !agentResultKey) return
    if (loadedAgentResultKey.current === agentResultKey) return
    loadedAgentResultKey.current = agentResultKey
    setAgentResultLoading(true)
    setAgentResultError(null)
    void getTaskArtifact(taskId, 'agent_result')
      .then((text) => setAgentResult(text))
      .catch((err) => {
        setAgentResult('')
        setAgentResultError(friendlyError(err))
      })
      .finally(() => setAgentResultLoading(false))
  }, [agentResultKey, agentResultMeta, taskId])

  const parsedResult = useMemo(() => parseTaskResult(agentResult), [agentResult])

  async function runAction(
    key: string,
    action: () => Promise<unknown>,
    successMessage?: string,
  ) {
    if (!taskId) return
    setBusyAction(key)
    setActionError(null)
    setActionNotice(null)
    try {
      await action()
      if (successMessage) setActionNotice(successMessage)
      await load(true)
    } catch (err) {
      setActionError(friendlyError(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function toggleArtifact(kind: string) {
    if (!taskId) return
    if (expandedArtifact === kind) {
      setExpandedArtifact(null)
      setArtifactText('')
      setArtifactError(null)
      return
    }
    setExpandedArtifact(kind)
    setArtifactText('')
    setArtifactError(null)
    if (kind === 'agent_result' && agentResult) {
      setArtifactText(agentResult)
      return
    }
    setArtifactLoading(true)
    try {
      setArtifactText(await getTaskArtifact(taskId, kind))
    } catch (err) {
      setArtifactError(friendlyError(err))
    } finally {
      setArtifactLoading(false)
    }
  }

  async function copyTaskId() {
    if (!task) return
    try {
      await navigator.clipboard.writeText(task.id)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      setActionError('无法自动复制，请手动选择任务编号。')
    }
  }

  if (!taskId) {
    return (
      <div className="p-6">
        <Panel className="p-6 text-center">
          <p className="text-[13px] text-text">任务链接不完整。</p>
          <Link
            to="/tasks"
            className="mt-3 inline-flex text-[12px] text-primary hover:underline"
          >
            返回任务列表
          </Link>
        </Panel>
      </div>
    )
  }

  if (loading && !detail) {
    return (
      <div className="p-5">
        <div className="h-4 w-24 animate-pulse rounded bg-surface-hover" />
        <div className="mt-4 h-8 w-2/3 animate-pulse rounded bg-surface-hover" />
        <div className="mt-6 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="h-72 animate-pulse rounded-xl bg-surface-hover" />
          <div className="h-72 animate-pulse rounded-xl bg-surface-hover" />
        </div>
      </div>
    )
  }

  if (error && !detail) {
    return (
      <div className="p-6">
        <Panel className="px-6 py-10 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-danger/10 text-danger">
            <Icon name="alert" className="h-5 w-5" />
          </div>
          <h1 className="mt-3 text-[15px] font-semibold text-text">
            暂时打不开这个任务
          </h1>
          <p className="mx-auto mt-1.5 max-w-md text-[12px] leading-5 text-text-muted">
            {error}
          </p>
          <div className="mt-4 flex justify-center gap-2">
            <Link
              to="/tasks"
              className="inline-flex h-8 items-center rounded-md border border-border px-3 text-[12px] text-text transition hover:bg-surface-hover"
            >
              返回任务
            </Link>
            <button
              type="button"
              onClick={() => void load(false)}
              className="inline-flex h-8 items-center rounded-md bg-text px-3 text-[12px] font-medium text-white"
            >
              重试
            </button>
          </div>
        </Panel>
      </div>
    )
  }

  if (!task) return null

  const mode = modeMeta(task.mode)
  const status = taskStatusMeta(task.status)
  const waitingForWorker = ['pending', 'queued'].includes(
    task.status.toLowerCase(),
  )
  const issue = displayIssueRef(task)
  const attention = needsAttention(task)
  const recovery = detail?.recovery ?? task.recovery
  const summary = detail?.summary
  const modelName =
    summary?.cost?.model_name ||
    (summary?.model &&
    typeof summary.model === 'object' &&
    'name' in summary.model
      ? String((summary.model as { name?: string }).name || '')
      : '')
  const canCancel =
    task.status.toLowerCase() === 'pending' ||
    task.status.toLowerCase() === 'queued' ||
    (task.status.toLowerCase() === 'running' && Boolean(recovery?.recoverable))
  const canRetry = ['failed', 'dead', 'cancelled'].includes(
    task.status.toLowerCase(),
  )
  const cancelled = task.status.toLowerCase() === 'cancelled'
  const hasReadableResult = Boolean(
    parsedResult.text ||
      parsedResult.fields.length ||
      parsedResult.links.length ||
      parsedResult.files.length,
  )

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '任务', to: '/tasks' }]}
        leaf={
          <span className="max-w-[52vw] truncate">
            {issue || displayTaskTitle(task)}
          </span>
        }
        actions={
          <>
            <HeaderButton title="刷新" onClick={() => void load(true)}>
              {refreshing ? (
                <Spinner className="h-3.5 w-3.5" />
              ) : (
                <Icon name="refresh" className="h-3.5 w-3.5" />
              )}
            </HeaderButton>
            {canRetry ? (
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() =>
                  void runAction('retry', () => retryTask(task.id), '任务已重新提交。')
                }
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-text px-3 text-[12px] font-medium text-white transition hover:bg-text/90 disabled:opacity-50"
              >
                {busyAction === 'retry' ? (
                  <Spinner className="h-3.5 w-3.5" />
                ) : (
                  <Icon name="refresh" className="h-3.5 w-3.5" />
                )}
                重新尝试
              </button>
            ) : null}
            {canCancel ? (
              <HeaderButton title="取消任务" onClick={() => setCancelConfirmOpen(true)}>
                <Icon name="x-circle" className="h-3.5 w-3.5" />
              </HeaderButton>
            ) : null}
            {task.github_run_url ? (
              <a
                href={task.github_run_url}
                target="_blank"
                rel="noreferrer"
                title="打开 GitHub Actions"
                className="flex h-8 w-8 items-center justify-center rounded-md text-text-muted transition hover:bg-surface-hover hover:text-text"
              >
                <Icon name="external" className="h-3.5 w-3.5" />
              </a>
            ) : null}
          </>
        }
      />

      <div className="mx-auto grid w-full max-w-[1400px] min-w-0 lg:grid-cols-[minmax(0,1fr)_320px]">
        <main className="min-w-0 px-4 py-5 sm:px-6 lg:px-8">
          <div className="flex items-center gap-2">
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-md ${mode.tone}`}
            >
              <Icon name={mode.icon} className="h-3.5 w-3.5" />
            </span>
            <span className="text-[12px] text-text-muted">{mode.label}</span>
            <TaskStatusPill status={task.status} />
          </div>
          <h1 className="mt-3 text-[26px] font-semibold leading-tight tracking-[-0.03em] text-text">
            {displayTaskTitle(task)}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-text-faint">
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <Icon name="repo" className="h-3.5 w-3.5" />
              <span className="truncate">{task.repository || '未指定仓库'}</span>
            </span>
            {issue ? <span>{issue}</span> : null}
            <span className="inline-flex items-center gap-1.5">
              <Icon name="clock" className="h-3.5 w-3.5" />
              {formatRelativeTime(task.updated_at || task.created_at)}更新
            </span>
          </div>

          {actionError ? (
            <div className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">
              {actionError}
            </div>
          ) : null}
          {actionNotice ? (
            <div className="mt-4 rounded-lg border border-success/20 bg-success/5 px-3 py-2 text-[12px] text-success">
              {actionNotice}
            </div>
          ) : null}
          {error && detail ? (
            <div className="mt-4 rounded-lg border border-warning/20 bg-warning/5 px-3 py-2 text-[12px] text-warning">
              最新状态暂时没有更新：{error}
            </div>
          ) : null}

          {attention ? (
            <div className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3.5 py-3">
              <div className="text-[12px] font-semibold text-danger">
                {task.status.toLowerCase() === 'dead'
                  ? '任务已停止'
                  : '任务没有顺利完成'}
              </div>
              <p className="mt-1 whitespace-pre-wrap break-words text-[12px] leading-5 text-danger/80">
                {task.last_error ||
                  task.reason ||
                  'AI 没有完成这次处理，可以重新尝试，或补充更具体的错误信息。'}
              </p>
            </div>
          ) : null}

          {recovery?.recoverable ? (
            <div className="mt-4 flex flex-col gap-3 rounded-lg border border-warning/25 bg-warning/5 px-3.5 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="text-[12px] font-semibold text-text">
                  任务看起来卡住了
                </div>
                <p className="mt-0.5 text-[11px] text-text-muted">
                  可释放运行占位或重新排队，不会改动仓库内容。
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() =>
                    void runAction(
                      'release',
                      () => recoverTask(task.id, 'release'),
                      '已释放卡住的运行占位。',
                    )
                  }
                  className="inline-flex h-7 items-center rounded-md border border-border bg-surface px-2.5 text-[11px] font-medium text-text hover:bg-surface-hover"
                >
                  {busyAction === 'release' ? <Spinner className="h-3 w-3" /> : null}
                  释放
                </button>
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() =>
                    void runAction(
                      'requeue',
                      () => recoverTask(task.id, 'requeue'),
                      '任务已重新排队。',
                    )
                  }
                  className="inline-flex h-7 items-center rounded-md bg-text px-2.5 text-[11px] font-medium text-white hover:bg-text/90"
                >
                  {busyAction === 'requeue' ? <Spinner className="h-3 w-3" /> : null}
                  重新排队
                </button>
              </div>
            </div>
          ) : null}

          <Panel
            title="处理结果"
            className="mt-4"
            action={
              <span className="text-[11px] text-text-faint">{status.description}</span>
            }
          >
            <div className="px-3.5 py-3.5 sm:px-4">
              {agentResultLoading ? (
                <div className="space-y-2">
                  <div className="h-3.5 w-4/5 animate-pulse rounded bg-surface-hover" />
                  <div className="h-3.5 w-full animate-pulse rounded bg-surface-hover" />
                  <div className="h-3.5 w-3/5 animate-pulse rounded bg-surface-hover" />
                </div>
              ) : agentResultError ? (
                <p className="text-[12px] text-warning">{agentResultError}</p>
              ) : hasReadableResult ? (
                <div className="space-y-4">
                  {parsedResult.text ? (
                    <div className="whitespace-pre-wrap break-words text-[13px] leading-6 text-text">
                      {parsedResult.text}
                    </div>
                  ) : null}
                  {parsedResult.fields.length > 0 ? (
                    <dl className="grid gap-2 rounded-lg bg-surface-hover/50 p-3 sm:grid-cols-[6.5rem_1fr]">
                      {parsedResult.fields.map((field) => (
                        <div
                          key={`${field.label}-${field.value}`}
                          className="contents"
                        >
                          <dt className="text-[11px] text-text-faint">{field.label}</dt>
                          <dd className="break-words text-[12px] text-text">
                            {field.value}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  ) : null}
                  {parsedResult.files.length > 0 ? (
                    <div>
                      <div className="text-[11px] font-medium text-text-faint">
                        涉及文件
                      </div>
                      <ul className="mt-1.5 flex flex-wrap gap-1.5">
                        {parsedResult.files.map((file) => (
                          <li
                            key={file}
                            className="max-w-full rounded bg-surface-hover px-2 py-1 font-mono text-[10px] text-text-muted"
                          >
                            <span className="break-all">{file}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  {parsedResult.links.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {parsedResult.links.map((link) => (
                        <a
                          key={link.url}
                          href={link.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex h-8 items-center gap-1.5 rounded-md bg-text px-3 text-[12px] font-medium text-white hover:bg-text/90"
                        >
                          <Icon name="external" className="h-3.5 w-3.5" />
                          {link.label}
                        </a>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : active ? (
                <div className="flex flex-col items-center py-7 text-center">
                  <div
                    className={`flex h-12 w-12 items-center justify-center rounded-xl ${
                      waitingForWorker
                        ? 'bg-sky-50 text-sky-600'
                        : 'bg-primary/10 text-primary'
                    }`}
                  >
                    <Icon
                      name={waitingForWorker ? 'clock' : 'sparkles'}
                      className="h-5 w-5"
                    />
                  </div>
                  <h3 className="mt-3 text-[13px] font-semibold text-text">
                    {waitingForWorker ? '任务已进入队列' : 'AI 正在处理'}
                  </h3>
                  <p className="mt-1 max-w-md text-[12px] leading-5 text-text-muted">
                    {waitingForWorker
                      ? '等待后台开始处理。页面会自动刷新，关闭页面不会中断任务。'
                      : `${mode.description}。页面会自动刷新，关闭页面不会中断任务。`}
                  </p>
                </div>
              ) : cancelled ? (
                <div className="py-6 text-center">
                  <Icon name="x-circle" className="mx-auto h-5 w-5 text-text-faint" />
                  <p className="mt-2 text-[13px] font-medium text-text">任务已取消</p>
                  <p className="mt-1 text-[12px] text-text-muted">
                    需要继续时，可以重新尝试。
                  </p>
                </div>
              ) : canRetry ? (
                <div className="py-6 text-center">
                  <Icon name="alert" className="mx-auto h-5 w-5 text-text-faint" />
                  <p className="mt-2 text-[13px] font-medium text-text">
                    这次没有生成可用结果
                  </p>
                  <p className="mt-1 text-[12px] text-text-muted">
                    可以重新尝试，或补充更具体的信息后再次提交。
                  </p>
                </div>
              ) : (
                <div className="py-6 text-center">
                  <Icon name="check-circle" className="mx-auto h-5 w-5 text-success" />
                  <p className="mt-2 text-[13px] font-medium text-text">
                    任务已结束，没有额外结果
                  </p>
                </div>
              )}
            </div>
          </Panel>

          <Panel title="活动" className="mt-4">
            <ol className="px-3.5 py-2">
              <li className="relative flex gap-3 py-2">
                <span className="mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-surface-hover text-text-faint">
                  <Icon name="plus" className="h-3 w-3" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] font-medium text-text">任务创建</div>
                  <div className="text-[11px] text-text-faint">
                    {formatDateTime(task.created_at)} · {mode.label}
                  </div>
                </div>
              </li>
              {detail?.attempts.map((attempt) => (
                <li key={attempt.id} className="relative flex gap-3 py-2">
                  <span
                    className={`mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full ${
                      attempt.status.toLowerCase() === 'succeeded'
                        ? 'bg-success/10 text-success'
                        : attempt.status.toLowerCase() === 'failed'
                          ? 'bg-danger/10 text-danger'
                          : 'bg-surface-hover text-text-faint'
                    }`}
                  >
                    <Icon
                      name={
                        attempt.status.toLowerCase() === 'succeeded'
                          ? 'check'
                          : attempt.status.toLowerCase() === 'failed'
                            ? 'x-circle'
                            : 'refresh'
                      }
                      className="h-3 w-3"
                    />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-[12px] font-medium text-text">
                      第 {attempt.attempt_no} 次尝试 · {attempt.status}
                    </div>
                    {attempt.error ? (
                      <div className="mt-0.5 break-words text-[11px] leading-4 text-danger">
                        {attempt.error}
                      </div>
                    ) : null}
                    <div className="text-[11px] text-text-faint">
                      {formatDateTime(attempt.created_at)}
                      {attempt.finished_at
                        ? ` → ${formatDateTime(attempt.finished_at)}`
                        : ''}
                    </div>
                  </div>
                </li>
              ))}
              <li className="relative flex gap-3 py-2">
                <span className="mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-surface-hover text-text-faint">
                  <Icon name="clock" className="h-3 w-3" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] font-medium text-text">
                    最近更新 · {status.label}
                  </div>
                  <div className="text-[11px] text-text-faint">
                    {formatDateTime(task.updated_at)}
                  </div>
                </div>
              </li>
            </ol>
          </Panel>

          <Panel
            title="运行产物"
            className="mt-4"
            action={
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() =>
                  void runAction(
                    'sync',
                    () => syncTaskArtifacts(task.id),
                    '已同步最新的运行产物。',
                  )
                }
                className="inline-flex h-6 items-center gap-1 rounded px-1.5 text-[11px] text-text-faint transition hover:bg-surface-hover hover:text-text"
              >
                {busyAction === 'sync' ? (
                  <Spinner className="h-3 w-3" />
                ) : (
                  <Icon name="refresh" className="h-3 w-3" />
                )}
                同步
              </button>
            }
          >
            {detail && detail.artifacts.length > 0 ? (
              <ul className="divide-y divide-border">
                {detail.artifacts.map((artifact) => {
                  const open = expandedArtifact === artifact.kind
                  return (
                    <li key={`${artifact.kind}-${artifact.attempt_id}`}>
                      <button
                        type="button"
                        onClick={() => void toggleArtifact(artifact.kind)}
                        className="flex w-full items-center gap-3 px-3.5 py-2.5 text-left transition hover:bg-surface-hover"
                      >
                        <Icon
                          name="terminal"
                          className="h-3.5 w-3.5 shrink-0 text-text-faint"
                        />
                        <span className="min-w-0 flex-1">
                          <span className="block text-[12px] font-medium text-text">
                            {artifactLabel(artifact.kind)}
                          </span>
                          <span className="block text-[10px] text-text-faint">
                            {artifact.content_type} · {artifact.bytes} bytes · 尝试{' '}
                            {artifact.attempt_id}
                          </span>
                        </span>
                        <span className="shrink-0 text-[11px] text-text-muted">
                          {open ? '收起' : '查看'}
                        </span>
                      </button>
                      {open ? (
                        <div className="border-t border-border bg-surface-hover/30 px-3.5 py-3">
                          {artifactError ? (
                            <p className="text-[11px] text-danger">{artifactError}</p>
                          ) : artifactLoading ? (
                            <div className="flex items-center gap-2 text-[11px] text-text-faint">
                              <Spinner className="h-3 w-3" />
                              正在读取…
                            </div>
                          ) : (
                            <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all rounded bg-surface p-2.5 font-mono text-[10px] leading-4 text-text">
                              {artifactText || '（空）'}
                            </pre>
                          )}
                        </div>
                      ) : null}
                    </li>
                  )
                })}
              </ul>
            ) : (
              <div className="px-3.5 py-5 text-center text-[11px] text-text-faint">
                尚未索引运行产物。
              </div>
            )}
          </Panel>

          <details className="mt-4 rounded-xl border border-border bg-surface">
            <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-3 text-[12px] font-medium text-text">
              <span className="flex items-center gap-2">
                <Icon name="terminal" className="h-3.5 w-3.5 text-text-faint" />
                技术详情
              </span>
              <Icon name="chevron-down" className="h-3.5 w-3.5 text-text-faint" />
            </summary>
            <div className="border-t border-border px-3.5 py-3 text-[11px]">
              <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[8rem_1fr]">
                <dt className="text-text-faint">队列任务</dt>
                <dd className="break-all font-mono text-text">{task.queue_job_id || '—'}</dd>
                <dt className="text-text-faint">交付记录</dt>
                <dd className="break-all font-mono text-text">{task.delivery_id || '—'}</dd>
                <dt className="text-text-faint">内部说明</dt>
                <dd className="break-words text-text">{task.reason || '—'}</dd>
                <dt className="text-text-faint">Worker</dt>
                <dd className="break-all font-mono text-text">
                  {recovery?.worker_id || '—'}
                </dd>
                <dt className="text-text-faint">租约到期</dt>
                <dd className="text-text">
                  {recovery?.lease_expires_at
                    ? formatDateTime(recovery.lease_expires_at)
                    : '—'}
                </dd>
                <dt className="text-text-faint">最后心跳</dt>
                <dd className="text-text">
                  {recovery?.last_heartbeat_at
                    ? formatDateTime(recovery.last_heartbeat_at)
                    : '—'}
                </dd>
              </dl>
              {parsedResult.raw ? (
                <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-all rounded bg-surface-hover p-2.5 font-mono text-[10px] leading-4 text-text-muted">
                  {parsedResult.raw}
                </pre>
              ) : null}
            </div>
          </details>
        </main>

        <aside className="border-t border-border bg-sidebar/50 px-4 py-4 lg:border-l lg:border-t-0">
          <div className="flex items-center justify-between">
            <h2 className="text-[12px] font-semibold text-text">属性</h2>
            <HeaderButton title="刷新" onClick={() => void load(true)}>
              {refreshing ? (
                <Spinner className="h-3 w-3" />
              ) : (
                <Icon name="refresh" className="h-3 w-3" />
              )}
            </HeaderButton>
          </div>
          <div className="mt-2 divide-y divide-border/70">
            <PropRow label="状态">
              <StatusDot status={task.status} />
            </PropRow>
            <PropRow label="仓库">
              <span className="inline-flex min-w-0 items-center gap-1.5">
                <Icon name="repo" className="h-3.5 w-3.5 shrink-0 text-text-faint" />
                <span className="truncate">{task.repository || '—'}</span>
              </span>
            </PropRow>
            <PropRow label="模式">
              <span className="inline-flex items-center gap-1.5">
                <Icon name={mode.icon} className="h-3.5 w-3.5 text-text-faint" />
                {mode.label}
              </span>
            </PropRow>
            <PropRow label="Issue">
              {issue || (task.issue_title ? task.issue_title : '—')}
            </PropRow>
            <PropRow label="尝试">
              {task.attempts} / {task.max_attempts}
            </PropRow>
            <PropRow label="成本">
              {formatMoney(summary?.cost?.cost_usd)}
            </PropRow>
            <PropRow label="模型">{modelName || '—'}</PropRow>
            <PropRow label="后端">{backendLabel(summary?.backend)}</PropRow>
            <PropRow label="测试">{summary?.test?.status || '—'}</PropRow>
            <PropRow label="Agent">
              {summary?.agent_status || '—'}
              {summary?.exit_status ? ` (${summary.exit_status})` : ''}
            </PropRow>
            <PropRow label="创建">{formatDateTime(task.created_at)}</PropRow>
            <PropRow label="更新">{formatDateTime(task.updated_at)}</PropRow>
            <PropRow label="任务 ID">
              <span className="flex min-w-0 items-center gap-1">
                <code className="break-all text-[10px]">{task.id}</code>
                <button
                  type="button"
                  aria-label="复制任务编号"
                  onClick={() => void copyTaskId()}
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded text-text-faint hover:bg-surface-hover hover:text-text"
                >
                  <Icon name={copied ? 'check' : 'copy'} className="h-3 w-3" />
                </button>
              </span>
            </PropRow>
            {task.github_run_url ? (
              <PropRow label="Actions">
                <a
                  href={task.github_run_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  <Icon name="external" className="h-3 w-3" />
                  打开运行
                </a>
              </PropRow>
            ) : null}
            {task.delivery_id ? (
              <PropRow label="交付">
                <span className="break-all font-mono text-[10px]">
                  {task.delivery_id}
                </span>
              </PropRow>
            ) : null}
          </div>
        </aside>
      </div>

      <ConfirmDialog
        open={cancelConfirmOpen}
        title="取消任务"
        confirmLabel="确认取消"
        cancelLabel="继续处理"
        busy={busyAction === 'cancel'}
        onCancel={() => {
          if (busyAction !== 'cancel') setCancelConfirmOpen(false)
        }}
        onConfirm={() => {
          setCancelConfirmOpen(false)
          void runAction('cancel', () => cancelTask(task.id), '任务已取消。')
        }}
      >
        确定取消这个任务吗？取消后可以再重新提交，已经生成的结果不会丢失。
      </ConfirmDialog>
    </div>
  )
}
