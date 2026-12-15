import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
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
import {
  buttonClass,
  cardClass,
  Notice,
  Skeleton,
  Spinner,
} from '../components/common/ui'
import { TaskStatusPill } from '../components/tasks/TaskStatusPill'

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
  return `$${number.toFixed(number < 0.01 ? 6 : 4)}`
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

  const agentResultMeta = detail?.artifacts.find((artifact) => artifact.kind === 'agent_result')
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
      <div className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6 lg:px-8">
        <Notice tone="danger" title="找不到这个任务">
          任务链接不完整，请返回任务列表重新选择。
        </Notice>
        <Link to="/tasks" className={buttonClass('secondary', 'md', 'mt-4')}>
          <Icon name="arrow-left" className="h-4 w-4" />
          返回任务列表
        </Link>
      </div>
    )
  }

  if (loading && !detail) {
    return <TaskDetailSkeleton />
  }

  if (error && !detail) {
    return (
      <div className="mx-auto w-full max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
        <div className={`${cardClass} px-6 py-10 text-center`}>
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-danger/10 text-danger">
            <Icon name="alert" className="h-6 w-6" />
          </div>
          <h1 className="mt-4 text-lg font-semibold text-text">暂时打不开这个任务</h1>
          <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-text-muted">{error}</p>
          <div className="mt-5 flex flex-col-reverse justify-center gap-2 sm:flex-row">
            <Link to="/tasks" className={buttonClass('secondary')}>
              <Icon name="arrow-left" className="h-4 w-4" />
              返回任务列表
            </Link>
            <button
              type="button"
              className={buttonClass('primary')}
              onClick={() => void load(false)}
            >
              <Icon name="refresh" className="h-4 w-4" />
              重试
            </button>
          </div>
        </div>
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
  const canRetry = ['failed', 'dead', 'cancelled'].includes(task.status.toLowerCase())
  const cancelled = task.status.toLowerCase() === 'cancelled'
  const hasReadableResult = Boolean(
    parsedResult.text ||
      parsedResult.fields.length ||
      parsedResult.links.length ||
      parsedResult.files.length,
  )

  return (
    <div className="mx-auto w-full max-w-[1040px] px-4 pb-28 pt-5 sm:px-6 sm:pt-7 lg:px-8 lg:pb-12">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/tasks"
          className="inline-flex items-center gap-2 text-sm font-medium text-text-muted transition hover:text-text"
        >
          <Icon name="arrow-left" className="h-4 w-4" />
          返回任务
        </Link>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void load(true)}
          className={buttonClass('ghost', 'sm')}
        >
          {refreshing ? <Spinner /> : <Icon name="refresh" className="h-4 w-4" />}
          {refreshing ? '刷新中…' : '刷新'}
        </button>
      </div>

      <div className="mt-4 flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`inline-flex items-center gap-1.5 text-xs font-medium text-text-muted`}>
              <span className={`flex h-7 w-7 items-center justify-center rounded-lg ${mode.tone}`}>
                <Icon name={mode.icon} className="h-4 w-4" />
              </span>
              {mode.label}
            </span>
            <TaskStatusPill status={task.status} />
          </div>
          <h1 className="mt-3 text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            {displayTaskTitle(task)}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-text-muted">
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <Icon name="repo" className="h-4 w-4 shrink-0" />
              <span className="truncate">{task.repository || '未指定仓库'}</span>
            </span>
            {issue ? <span>{issue}</span> : null}
            <span className="inline-flex items-center gap-1.5">
              <Icon name="clock" className="h-4 w-4" />
              {formatRelativeTime(task.updated_at || task.created_at)}更新
            </span>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {canRetry ? (
            <button
              type="button"
              disabled={Boolean(busyAction)}
              className={buttonClass('primary')}
              onClick={() =>
                void runAction('retry', () => retryTask(task.id), '任务已重新提交。')
              }
            >
              {busyAction === 'retry' ? <Spinner /> : <Icon name="refresh" className="h-4 w-4" />}
              {busyAction === 'retry' ? '提交中…' : '重新尝试'}
            </button>
          ) : null}
          {canCancel ? (
            <button
              type="button"
              disabled={Boolean(busyAction)}
              className={buttonClass('secondary')}
              onClick={() => setCancelConfirmOpen(true)}
            >
              {busyAction === 'cancel' ? <Spinner /> : <Icon name="x-circle" className="h-4 w-4" />}
              {busyAction === 'cancel' ? '取消中…' : '取消任务'}
            </button>
          ) : null}
          {task.github_run_url ? (
            <a
              href={task.github_run_url}
              target="_blank"
              rel="noreferrer"
              className={buttonClass('secondary')}
            >
              <Icon name="external" className="h-4 w-4" />
              运行记录
            </a>
          ) : null}
        </div>
      </div>

      {actionError ? (
        <div className="mt-5">
          <Notice tone="danger" title="操作没有完成">
            {actionError}
          </Notice>
        </div>
      ) : null}
      {actionNotice ? (
        <div className="mt-5">
          <Notice tone="success">{actionNotice}</Notice>
        </div>
      ) : null}
      {error && detail ? (
        <div className="mt-5">
          <Notice
            tone="warning"
            title="最新状态暂时没有更新"
            action={
              <button
                type="button"
                className={buttonClass('secondary', 'sm')}
                onClick={() => void load(true)}
              >
                重试
              </button>
            }
          >
            {error}
          </Notice>
        </div>
      ) : null}

      {attention ? (
        <div className="mt-5">
          <Notice
            tone={task.status.toLowerCase() === 'dead' ? 'warning' : 'danger'}
            title={task.status.toLowerCase() === 'dead' ? '任务已停止' : '任务没有顺利完成'}
          >
            <div className="space-y-2">
              <p>
                {task.last_error ||
                  task.reason ||
                  'AI 没有完成这次处理，可以重新尝试，或把更具体的错误信息补充到任务里。'}
              </p>
              <p className="text-xs">
                {canRetry
                  ? '可以直接重新尝试；如果仍然失败，建议缩小任务范围后再提交。'
                  : '任务仍在处理中，稍后会自动刷新。'}
              </p>
            </div>
          </Notice>
        </div>
      ) : null}

      {recovery?.recoverable ? (
        <div className="mt-5 rounded-2xl border border-warning/25 bg-warning/5 p-4 sm:p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="text-sm font-semibold text-text">任务看起来卡住了</div>
              <p className="mt-1 text-sm leading-6 text-text-muted">
                可以释放当前运行占位，或重新排队继续处理。不会改动仓库内容。
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={Boolean(busyAction)}
                className={buttonClass('secondary', 'sm')}
                onClick={() =>
                  void runAction(
                    'release',
                    () => recoverTask(task.id, 'release'),
                    '已释放卡住的运行占位。',
                  )
                }
              >
                {busyAction === 'release' ? <Spinner /> : null}
                释放卡住任务
              </button>
              <button
                type="button"
                disabled={Boolean(busyAction)}
                className={buttonClass('primary', 'sm')}
                onClick={() =>
                  void runAction(
                    'requeue',
                    () => recoverTask(task.id, 'requeue'),
                    '任务已重新排队。',
                  )
                }
              >
                {busyAction === 'requeue' ? <Spinner /> : <Icon name="refresh" className="h-4 w-4" />}
                重新排队
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <section className={`${cardClass} mt-6 overflow-hidden`}>
        <div className="border-b border-border px-5 py-4 sm:px-6">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Icon name="sparkles" className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-base font-semibold text-text">处理结果</h2>
              <p className="text-xs text-text-muted">{status.description}</p>
            </div>
          </div>
        </div>

        <div className="px-5 py-5 sm:px-6 sm:py-6">
          {agentResultLoading ? (
            <div className="space-y-3">
              <Skeleton className="h-4 w-4/5" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-3/5" />
            </div>
          ) : agentResultError ? (
            <Notice tone="warning" title="结果暂时无法读取">
              {agentResultError}
            </Notice>
          ) : hasReadableResult ? (
            <div className="space-y-5">
              {parsedResult.text ? (
                <div className="whitespace-pre-wrap break-words text-[15px] leading-7 text-text">
                  {parsedResult.text}
                </div>
              ) : null}

              {parsedResult.fields.length > 0 ? (
                <dl className="grid gap-3 rounded-xl bg-bg/70 p-4 sm:grid-cols-[7rem_1fr]">
                  {parsedResult.fields.map((field) => (
                    <div key={`${field.label}-${field.value}`} className="contents">
                      <dt className="text-sm text-text-muted">{field.label}</dt>
                      <dd className="break-words text-sm text-text">{field.value}</dd>
                    </div>
                  ))}
                </dl>
              ) : null}

              {parsedResult.files.length > 0 ? (
                <div>
                  <h3 className="text-sm font-medium text-text">涉及文件</h3>
                  <ul className="mt-2 flex flex-wrap gap-2">
                    {parsedResult.files.map((file) => (
                      <li
                        key={file}
                        className="max-w-full rounded-lg bg-surface-hover px-2.5 py-1.5 font-mono text-xs text-text-muted"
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
                      className={buttonClass('primary')}
                    >
                      <Icon name="external" className="h-4 w-4" />
                      {link.label}
                    </a>
                  ))}
                </div>
              ) : null}
            </div>
          ) : active ? (
            <div className="flex flex-col items-center py-7 text-center">
              <div
                className={`relative flex h-14 w-14 items-center justify-center rounded-2xl ${
                  waitingForWorker
                    ? 'bg-sky-50 text-sky-600'
                    : 'bg-primary/10 text-primary'
                }`}
              >
                <Icon
                  name={waitingForWorker ? 'clock' : 'sparkles'}
                  className="h-6 w-6"
                />
                {waitingForWorker ? null : (
                  <span className="absolute -right-1 -top-1 flex h-4 w-4">
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-primary/30" />
                    <span className="relative inline-flex h-4 w-4 rounded-full bg-primary" />
                  </span>
                )}
              </div>
              <h3 className="mt-4 text-base font-semibold text-text">
                {waitingForWorker ? '任务已进入队列' : 'AI 正在处理'}
              </h3>
              <p className="mt-1 max-w-md text-sm leading-6 text-text-muted">
                {waitingForWorker
                  ? '正在等待后台开始处理。页面会自动刷新，关闭页面不会中断任务。'
                  : `${mode.description}。页面会自动刷新，关闭页面不会中断任务。`}
              </p>
            </div>
          ) : cancelled ? (
            <div className="rounded-xl border border-dashed border-border px-5 py-7 text-center">
              <Icon name="x-circle" className="mx-auto h-6 w-6 text-text-muted" />
              <h3 className="mt-3 text-sm font-semibold text-text">任务已取消</h3>
              <p className="mt-1 text-sm leading-6 text-text-muted">
                任务在完成前被取消。需要继续时，可以重新尝试。
              </p>
            </div>
          ) : canRetry ? (
            <div className="rounded-xl border border-dashed border-border px-5 py-7 text-center">
              <Icon name="alert" className="mx-auto h-6 w-6 text-text-muted" />
              <h3 className="mt-3 text-sm font-semibold text-text">这次没有生成可用结果</h3>
              <p className="mt-1 text-sm text-text-muted">可以重新尝试，或补充更具体的信息后再次提交。</p>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-border px-5 py-7 text-center">
              <Icon name="check-circle" className="mx-auto h-6 w-6 text-success" />
              <h3 className="mt-3 text-sm font-semibold text-text">任务已结束，没有额外结果</h3>
              <p className="mt-1 text-sm text-text-muted">
                如果这部分信息对你很重要，可以到下方技术详情同步运行产物。
              </p>
            </div>
          )}
        </div>
      </section>

      <details className={`${cardClass} group mt-5`}>
        <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-4 sm:px-6">
          <span className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-surface-hover text-text-muted">
              <Icon name="terminal" className="h-4 w-4" />
            </span>
            <span>
              <span className="block text-sm font-semibold text-text">技术详情</span>
              <span className="block text-xs text-text-muted">日志、产物、执行记录与运行环境</span>
            </span>
          </span>
          <Icon
            name="chevron-down"
            className="h-4 w-4 text-text-muted transition group-open:rotate-180"
          />
        </summary>

        <div className="space-y-6 border-t border-border px-5 py-5 sm:px-6 sm:py-6">
          <section>
            <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
              任务信息
            </h3>
            <dl className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[9rem_1fr]">
              <dt className="text-text-muted">任务编号</dt>
              <dd className="flex min-w-0 items-center gap-2">
                <code className="break-all text-xs text-text">{task.id}</code>
                <button
                  type="button"
                  aria-label="复制任务编号"
                  onClick={() => void copyTaskId()}
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-text-muted hover:bg-surface-hover hover:text-text"
                >
                  <Icon name={copied ? 'check' : 'copy'} className="h-3.5 w-3.5" />
                </button>
              </dd>
              <dt className="text-text-muted">执行次数</dt>
              <dd>
                {task.attempts} / {task.max_attempts}
              </dd>
              <dt className="text-text-muted">创建时间</dt>
              <dd>{formatDateTime(task.created_at)}</dd>
              <dt className="text-text-muted">更新时间</dt>
              <dd>{formatDateTime(task.updated_at)}</dd>
              <dt className="text-text-muted">队列任务</dt>
              <dd className="break-all font-mono text-xs">{task.queue_job_id || '—'}</dd>
              <dt className="text-text-muted">交付记录</dt>
              <dd className="break-all font-mono text-xs">{task.delivery_id || '—'}</dd>
              <dt className="text-text-muted">内部说明</dt>
              <dd className="break-words">{task.last_error || task.reason || '—'}</dd>
            </dl>
          </section>

          <section>
            <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
              执行记录
            </h3>
            {detail && detail.attempts.length > 0 ? (
              <ul className="mt-3 space-y-2">
                {detail.attempts.map((attempt) => (
                  <li
                    key={attempt.id}
                    className="rounded-xl border border-border px-3.5 py-3 text-sm"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium text-text">第 {attempt.attempt_no} 次</span>
                      <span className="text-xs text-text-muted">{attempt.status}</span>
                    </div>
                    {attempt.error ? (
                      <p className="mt-1.5 break-words text-xs leading-5 text-danger">
                        {attempt.error}
                      </p>
                    ) : null}
                    <p className="mt-1.5 text-xs text-text-muted">
                      {formatDateTime(attempt.created_at)}
                      {attempt.finished_at ? ` → ${formatDateTime(attempt.finished_at)}` : ''}
                    </p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-text-muted">暂无执行记录。</p>
            )}
          </section>

          <section>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
                运行产物
              </h3>
              <button
                type="button"
                disabled={Boolean(busyAction)}
                className={buttonClass('secondary', 'sm')}
                onClick={() =>
                  void runAction(
                    'sync',
                    () => syncTaskArtifacts(task.id),
                    '已同步最新的运行产物。',
                  )
                }
              >
                {busyAction === 'sync' ? <Spinner /> : <Icon name="refresh" className="h-4 w-4" />}
                {busyAction === 'sync' ? '同步中…' : '同步运行产物'}
              </button>
            </div>
            {detail && detail.artifacts.length > 0 ? (
              <ul className="mt-3 space-y-2">
                {detail.artifacts.map((artifact) => {
                  const open = expandedArtifact === artifact.kind
                  return (
                    <li key={`${artifact.kind}-${artifact.attempt_id}`} className="rounded-xl border border-border">
                      <button
                        type="button"
                        onClick={() => void toggleArtifact(artifact.kind)}
                        className="flex w-full items-center justify-between gap-3 px-3.5 py-3 text-left text-sm hover:bg-surface-hover/60"
                      >
                        <span className="min-w-0">
                          <span className="block font-medium text-text">{artifactLabel(artifact.kind)}</span>
                          <span className="block text-xs text-text-muted">
                            {artifact.content_type} · {artifact.bytes} bytes · 第 {artifact.attempt_id} 次尝试
                          </span>
                        </span>
                        <span className="shrink-0 text-xs text-primary">{open ? '收起' : '查看'}</span>
                      </button>
                      {open ? (
                        <div className="border-t border-border bg-bg/70 p-3.5">
                          {artifactError ? (
                            <Notice tone="danger">{artifactError}</Notice>
                          ) : artifactLoading ? (
                            <div className="flex items-center gap-2 text-sm text-text-muted">
                              <Spinner />
                              正在读取…
                            </div>
                          ) : (
                            <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-surface p-3 font-mono text-xs leading-5 text-text">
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
              <p className="mt-3 text-sm text-text-muted">尚未索引运行产物。</p>
            )}
          </section>

          <section>
            <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
              运行摘要
            </h3>
            {summary ? (
              <dl className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[9rem_1fr]">
                <dt className="text-text-muted">Agent 状态</dt>
                <dd>
                  {summary.agent_status || '—'}
                  {summary.exit_status ? ` (${summary.exit_status})` : ''}
                </dd>
                <dt className="text-text-muted">模型</dt>
                <dd>{modelName || '—'}</dd>
                <dt className="text-text-muted">模型成本</dt>
                <dd>
                  {formatMoney(summary.cost?.cost_usd)}
                  {summary.cost?.api_calls != null ? ` · ${summary.cost.api_calls} 次调用` : ''}
                </dd>
                <dt className="text-text-muted">测试结果</dt>
                <dd>{summary.test?.status || '—'}</dd>
              </dl>
            ) : (
              <p className="mt-3 text-sm text-text-muted">暂无运行摘要。</p>
            )}
          </section>

          <section>
            <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
              运行环境
            </h3>
            <dl className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[9rem_1fr]">
              <dt className="text-text-muted">Worker</dt>
              <dd className="break-all font-mono text-xs">{recovery?.worker_id || '—'}</dd>
              <dt className="text-text-muted">队列状态</dt>
              <dd>{recovery?.queue_status || '—'}</dd>
              <dt className="text-text-muted">租约到期</dt>
              <dd>{recovery?.lease_expires_at ? formatDateTime(recovery.lease_expires_at) : '—'}</dd>
              <dt className="text-text-muted">最后心跳</dt>
              <dd>{recovery?.last_heartbeat_at ? formatDateTime(recovery.last_heartbeat_at) : '—'}</dd>
              <dt className="text-text-muted">开始时间</dt>
              <dd>{recovery?.started_at ? formatDateTime(recovery.started_at) : '—'}</dd>
              <dt className="text-text-muted">异常标记</dt>
              <dd>
                {recovery?.stale_lease ? '租约过期' : ''}
                {recovery?.stale_lease && recovery?.orphan_running ? ' · ' : ''}
                {recovery?.orphan_running ? '运行中但无心跳' : ''}
                {!recovery?.stale_lease && !recovery?.orphan_running ? '—' : ''}
              </dd>
              <dt className="text-text-muted">Actions 运行</dt>
              <dd className="break-all">
                {task.github_run_id ? `#${task.github_run_id} · ` : ''}
                {task.github_run_url ? (
                  <a
                    href={task.github_run_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-primary hover:underline"
                  >
                    打开 GitHub Actions
                  </a>
                ) : (
                  '—'
                )}
              </dd>
            </dl>
          </section>

          {parsedResult.raw ? (
            <section>
              <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
                原始 AI 结果
              </h3>
              <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-bg p-3.5 font-mono text-xs leading-5 text-text-muted">
                {parsedResult.raw}
              </pre>
            </section>
          ) : null}
        </div>
      </details>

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

function TaskDetailSkeleton() {
  return (
    <div className="mx-auto w-full max-w-[1040px] px-4 pb-28 pt-5 sm:px-6 sm:pt-7 lg:px-8 lg:pb-12">
      <Skeleton className="h-5 w-24" />
      <div className="mt-5 space-y-3">
        <Skeleton className="h-6 w-36" />
        <Skeleton className="h-9 w-3/4 max-w-lg" />
        <Skeleton className="h-5 w-64" />
      </div>
      <div className={`${cardClass} mt-7 p-6`}>
        <Skeleton className="h-5 w-28" />
        <div className="mt-5 space-y-3">
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-11/12" />
          <Skeleton className="h-4 w-3/4" />
        </div>
      </div>

    </div>
  )
}
