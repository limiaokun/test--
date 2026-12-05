import { useEffect, useState } from 'react'
import { formatDateTime, formatMode, shortId } from '../../lib/format'
import {
  cancelTask,
  getTask,
  getTaskArtifact,
  recoverTask,
  retryTask,
  syncTaskArtifacts,
} from '../../lib/platformApi'
import type { PlatformTaskDetail } from '../../types/platform'
import { StatusBadge } from '../common/StatusBadge'

const KIND_LABEL: Record<string, string> = {
  agent_result: 'Agent 结果',
  patch: 'Patch',
  agent_log: 'Agent 日志',
  cost_report: '成本报告',
  model_report: '模型报告',
  sandbox_report: '沙箱报告',
  test_output: '测试输出',
}

export function TaskDrawer({
  taskId,
  onClose,
  onChanged,
}: {
  taskId: string | null
  onClose: () => void
  onChanged?: () => void
}) {
  const [detail, setDetail] = useState<PlatformTaskDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [artifactText, setArtifactText] = useState<string>('')
  const [artifactLoading, setArtifactLoading] = useState(false)
  const [actionBusy, setActionBusy] = useState(false)

  useEffect(() => {
    if (!taskId) {
      setDetail(null)
      setError(null)
      setExpanded(null)
      setArtifactText('')
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    void getTask(taskId)
      .then((data) => {
        if (!cancelled) setDetail(data)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [taskId])

  if (!taskId) return null

  const task = detail?.task
  const kinds = detail?.artifacts.map((a) => a.kind) ?? []

  async function toggleArtifact(kind: string) {
    if (expanded === kind) {
      setExpanded(null)
      setArtifactText('')
      return
    }
    setExpanded(kind)
    setArtifactLoading(true)
    setArtifactText('')
    try {
      const text = await getTaskArtifact(taskId!, kind)
      setArtifactText(text)
    } catch (err) {
      setArtifactText(err instanceof Error ? err.message : String(err))
    } finally {
      setArtifactLoading(false)
    }
  }

  async function onRetry() {
    if (!task) return
    setActionBusy(true)
    try {
      await retryTask(task.id)
      onChanged?.()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function onCancel() {
    if (!task) return
    setActionBusy(true)
    try {
      await cancelTask(task.id)
      onChanged?.()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function onRecover(action: 'release' | 'requeue') {
    if (!task) return
    setActionBusy(true)
    setError(null)
    try {
      await recoverTask(task.id, action)
      onChanged?.()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function onSyncArtifacts() {
    if (!task) return
    setActionBusy(true)
    setError(null)
    try {
      const synced = await syncTaskArtifacts(task.id)
      setDetail({
        task: synced.task,
        recovery: synced.recovery ?? synced.task.recovery ?? detail?.recovery,
        attempts: synced.attempts || detail?.attempts || [],
        artifacts: synced.artifacts || [],
        summary: synced.summary || detail?.summary || {
          cost: null,
          model: null,
          test: null,
          exit_status: null,
          agent_status: null,
        },
      })
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setActionBusy(false)
    }
  }

  const summary = detail?.summary
  const recovery = detail?.recovery ?? task?.recovery
  const modelName =
    summary?.model && typeof summary.model === 'object' && 'name' in summary.model
      ? String((summary.model as { name?: string }).name || '—')
      : '—'

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50">
      <button type="button" className="h-full flex-1 cursor-default" aria-label="关闭" onClick={onClose} />
      <aside className="flex h-full w-full max-w-[600px] flex-col border-l border-border bg-surface">
        <div className="flex items-center justify-between border-b border-border px-5 py-4">
          <div>
            <div className="text-base font-semibold">任务详情</div>
            <div className="font-mono text-xs text-text-muted">{shortId(taskId)}</div>
          </div>
          <button
            type="button"
            className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover"
            onClick={onClose}
          >
            关闭
          </button>
        </div>
        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5 text-sm">
          {loading ? <p className="text-text-muted">加载中…</p> : null}
          {error ? <p className="text-danger">{error}</p> : null}
          {task ? (
            <>
              <section>
                <h3 className="mb-3 text-xs font-medium uppercase tracking-wider text-text-muted">概览</h3>
                <dl className="grid grid-cols-[7rem_1fr] gap-y-2">
                  <dt className="text-text-muted">仓库</dt>
                  <dd>{task.repository || '—'}</dd>
                  <dt className="text-text-muted">Issue</dt>
                  <dd>
                    {task.issue_number != null ? `#${task.issue_number}` : '—'}
                    {task.issue_title ? ` · ${task.issue_title}` : ''}
                  </dd>
                  <dt className="text-text-muted">模式</dt>
                  <dd>{formatMode(task.mode)}</dd>
                  <dt className="text-text-muted">状态</dt>
                  <dd>
                    <StatusBadge status={task.status} />
                  </dd>
                  <dt className="text-text-muted">重试</dt>
                  <dd>
                    {task.attempts}/{task.max_attempts}
                  </dd>
                  <dt className="text-text-muted">创建</dt>
                  <dd>{formatDateTime(task.created_at)}</dd>
                  <dt className="text-text-muted">更新</dt>
                  <dd>{formatDateTime(task.updated_at)}</dd>
                  <dt className="text-text-muted">Worker</dt>
                  <dd className="break-all">{recovery?.worker_id || '—'}</dd>
                  <dt className="text-text-muted">租约到期</dt>
                  <dd>
                    {recovery?.lease_expires_at
                      ? formatDateTime(recovery.lease_expires_at)
                      : '—'}
                    {recovery?.stale_lease || recovery?.orphan_running ? (
                      <span className="ml-2 text-warning">可恢复</span>
                    ) : null}
                  </dd>
                  <dt className="text-text-muted">备注</dt>
                  <dd className="break-all">{task.last_error || task.reason || '—'}</dd>
                  <dt className="text-text-muted">GHA</dt>
                  <dd>
                    {task.github_run_url ? (
                      <a
                        href={task.github_run_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-primary hover:underline"
                      >
                        打开 Actions 运行
                      </a>
                    ) : (
                      '—'
                    )}
                  </dd>
                </dl>
              </section>

              <section className="flex flex-wrap gap-2">
                {task.status === 'pending' ||
                (task.status === 'running' && recovery?.recoverable) ? (
                  <button
                    type="button"
                    disabled={actionBusy}
                    className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover disabled:opacity-50"
                    onClick={() => void onCancel()}
                  >
                    取消任务
                  </button>
                ) : null}
                {recovery?.recoverable ? (
                  <>
                    <button
                      type="button"
                      disabled={actionBusy}
                      className="h-9 rounded border border-warning px-3 text-sm text-warning hover:bg-surface-hover disabled:opacity-50"
                      onClick={() => void onRecover('release')}
                    >
                      释放卡住任务
                    </button>
                    <button
                      type="button"
                      disabled={actionBusy}
                      className="h-9 rounded border border-primary bg-primary/15 px-3 text-sm hover:bg-primary/25 disabled:opacity-50"
                      onClick={() => void onRecover('requeue')}
                    >
                      回收并重新入队
                    </button>
                  </>
                ) : null}
                {task.status === 'failed' || task.status === 'dead' ? (
                  <button
                    type="button"
                    disabled={actionBusy}
                    className="h-9 rounded border border-primary bg-primary/15 px-3 text-sm hover:bg-primary/25 disabled:opacity-50"
                    onClick={() => void onRetry()}
                  >
                    重新入队
                  </button>
                ) : null}
                <button
                  type="button"
                  disabled={actionBusy}
                  className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover disabled:opacity-50"
                  onClick={() => void onSyncArtifacts()}
                >
                  {actionBusy ? '同步中…' : '同步 GHA 产物'}
                </button>
              </section>

              <section>
                <h3 className="mb-3 text-xs font-medium uppercase tracking-wider text-text-muted">运行摘要</h3>
                {summary && (summary.agent_status || summary.cost || summary.test) ? (
                  <dl className="grid grid-cols-[7rem_1fr] gap-y-2">
                    <dt className="text-text-muted">Agent</dt>
                    <dd>{summary.agent_status || '—'}{summary.exit_status ? ` (${summary.exit_status})` : ''}</dd>
                    <dt className="text-text-muted">模型</dt>
                    <dd>{summary.cost?.model_name || modelName}</dd>
                    <dt className="text-text-muted">成本</dt>
                    <dd>
                      {summary.cost?.cost_usd != null ? `$${Number(summary.cost.cost_usd).toFixed(4)}` : '—'}
                      {summary.cost?.api_calls != null ? ` · ${summary.cost.api_calls} calls` : ''}
                    </dd>
                    <dt className="text-text-muted">测试</dt>
                    <dd>{summary.test?.status || '—'}</dd>
                  </dl>
                ) : (
                  <p className="rounded border border-dashed border-border px-3 py-3 text-text-muted">
                    尚无运行摘要（产物未索引时为空）。
                  </p>
                )}
              </section>

              <section>
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-text-muted">运行产物</h3>
                {kinds.length === 0 ? (
                  <p className="rounded border border-dashed border-border px-3 py-3 text-text-muted">
                    尚未索引产物。可点击「同步 GHA 产物」从 Actions 拉取，或等待本地
                    Agent/publish/reply 写入。
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {kinds.map((kind) => (
                      <li key={kind} className="rounded border border-border">
                        <button
                          type="button"
                          className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-surface-hover"
                          onClick={() => void toggleArtifact(kind)}
                        >
                          <span>{KIND_LABEL[kind] || kind}</span>
                          <span className="text-xs text-text-muted">{expanded === kind ? '收起' : '查看'}</span>
                        </button>
                        {expanded === kind ? (
                          <pre className="max-h-80 overflow-auto border-t border-border bg-bg px-3 py-2 font-mono text-xs whitespace-pre-wrap">
                            {artifactLoading ? '加载中…' : artifactText || '（空）'}
                          </pre>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              {detail && detail.attempts.length > 0 ? (
                <section>
                  <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-text-muted">执行记录</h3>
                  <ul className="space-y-1 text-text-muted">
                    {detail.attempts.map((a) => (
                      <li key={a.id}>
                        #{a.attempt_no} · {a.status}
                        {a.error ? ` · ${a.error}` : ''}
                        <span className="ml-2">{formatDateTime(a.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
            </>
          ) : null}
        </div>
      </aside>
    </div>
  )
}
