import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatusBadge } from '../components/common/StatusBadge'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import { fetchHealth, reclaimStaleLeases } from '../lib/api'
import { formatDateTime, shortId } from '../lib/format'
import { fetchOverview, recoverStaleTasks } from '../lib/platformApi'
import type { PlatformOverview } from '../types/platform'

export function MonitoringPage() {
  const { data: status, error: statusError, stale, refresh: refreshStatus } = useStatus()
  const [overview, setOverview] = useState<PlatformOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [apiOk, setApiOk] = useState<boolean | null>(null)
  const [reclaiming, setReclaiming] = useState(false)
  const [reclaimMsg, setReclaimMsg] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setOverview(await fetchOverview())
    } catch (err) {
      setOverview(null)
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    void fetchHealth().then(setApiOk)
  }, [overview?.generated_at, status?.generated_at])

  const onReclaim = useCallback(async () => {
    setReclaiming(true)
    setReclaimMsg(null)
    try {
      const [queueResult, taskResult] = await Promise.all([
        reclaimStaleLeases(),
        recoverStaleTasks('release').catch((err) => ({
          ok: false as const,
          error: err instanceof Error ? err.message : String(err),
        })),
      ])
      if (!queueResult.ok && !taskResult.ok) {
        setReclaimMsg(
          `失败：${queueResult.error || taskResult.error || '回收失败'}`,
        )
        return
      }
      const recovered =
        taskResult.ok === true ? (taskResult.recovered_count ?? 0) : 0
      const reclaimedJobs =
        queueResult.ok === true ? (queueResult.reclaimed_jobs ?? 0) : 0
      const reclaimedSandboxes =
        queueResult.ok === true ? (queueResult.reclaimed_sandboxes ?? 0) : 0
      const synced =
        queueResult.ok === true ? (queueResult.synced_task_ids?.length ?? 0) : 0
      setReclaimMsg(
        `队列 ${reclaimedJobs} · 沙箱 ${reclaimedSandboxes}` +
          ` · 任务 ${recovered}` +
          (synced ? ` · 已同步 ${synced}` : ''),
      )
      void load()
      void refreshStatus()
    } finally {
      setReclaiming(false)
    }
  }, [load, refreshStatus])

  if (loading && !overview) {
    return (
      <>
        <Header title="监控" />
        <PageContainer>
          <LoadingState />
        </PageContainer>
      </>
    )
  }

  const recentErrors = overview?.tasks.recent_errors ?? []
  const q = status?.queue

  return (
    <>
      <Header
        title="监控"
        subtitle="平台健康与任务异常"
        generatedAt={overview?.generated_at ?? status?.generated_at}
        operator={status?.operator}
        stale={stale}
        onRefresh={() => {
          void load()
          void refreshStatus()
        }}
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="平台监控拉取失败" detail={error} />
            {error.includes('登录') ? (
              <p className="mt-2 text-sm">
                <Link to="/login" className="text-primary hover:underline">
                  去登录
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}
        {statusError ? (
          <div className="mb-4">
            <ErrorState title="队列状态拉取失败" detail={statusError} />
          </div>
        ) : null}

        <div className="grid gap-4 md:grid-cols-2">
          <section className="rounded-lg border border-border bg-surface p-4 text-sm">
            <h2 className="mb-3 font-semibold">服务状态</h2>
            <ul className="space-y-2">
              <li className="flex justify-between">
                <span className="text-text-muted">API Health</span>
                <span>{apiOk == null ? '检测中' : apiOk ? '正常' : '异常'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">平台库</span>
                <span>{overview?.health.platform_db ? '正常' : error ? '不可用' : '—'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">启用绑仓</span>
                <span>
                  {overview
                    ? overview.health.has_enabled_repos
                      ? `${overview.repositories.enabled} 个`
                      : '无'
                    : '—'}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">活跃任务</span>
                <span>{overview?.health.active_tasks ?? '—'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">队列</span>
                <span>
                  {q ? (q.enabled ? `已启用 · ${q.backend}` : '未启用') : '—'}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">Webhook</span>
                <span
                  className={
                    (overview?.health.webhook?.alive || status?.webhook?.alive)
                      ? 'text-success'
                      : 'text-warning'
                  }
                >
                  {(() => {
                    const w = overview?.health.webhook ?? status?.webhook
                    if (!w) return '—'
                    if (w.alive) return `在线${w.source ? ` · ${w.source}` : ''}`
                    if (w.status === 'missing') return '无探活'
                    if (w.status === 'stale') return '探活过期'
                    return w.status || '—'
                  })()}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">Webhook 最近投递</span>
                <span>
                  {(() => {
                    const w = overview?.health.webhook ?? status?.webhook
                    if (!w?.last_delivery_at) return '尚未收到'
                    const event = w.last_event ? ` · ${w.last_event}` : ''
                    return `${formatDateTime(w.last_delivery_at)}${event}`
                  })()}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">Worker</span>
                <span
                  className={
                    (overview?.health.worker?.alive || status?.worker?.alive)
                      ? 'text-success'
                      : 'text-warning'
                  }
                >
                  {(() => {
                    const w = overview?.health.worker ?? status?.worker
                    if (!w) return '—'
                    if (w.alive) return `在线${w.source ? ` · ${w.source}` : ''}`
                    if (w.status === 'missing') return '无心跳'
                    if (w.status === 'stale') return '心跳过期'
                    return w.status
                  })()}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">Worker 心跳</span>
                <span>
                  {formatDateTime(
                    overview?.health.worker?.updated_at ?? status?.worker?.updated_at,
                  )}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">沙箱 Docker</span>
                <span>
                  {(() => {
                    const s = overview?.health.sandbox ?? status?.sandbox
                    if (!s) return '—'
                    if (s.error) return '检测失败'
                    return s.docker_available ? '可用' : '不可用'
                  })()}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">沙箱租约</span>
                <span>
                  {(() => {
                    const s = overview?.health.sandbox ?? status?.sandbox
                    if (!s) return '—'
                    return `${s.active_leases ?? 0} 个活跃`
                  })()}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">队列租约</span>
                <span>
                  {q?.lease_seconds != null ? `${q.lease_seconds}s` : '—'}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">最后更新</span>
                <span>{formatDateTime(overview?.generated_at ?? status?.generated_at)}</span>
              </li>
            </ul>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="rounded border border-border px-3 py-1.5 text-xs hover:bg-surface-hover disabled:opacity-50"
                disabled={reclaiming}
                onClick={() => void onReclaim()}
              >
                {reclaiming ? '回收中…' : '回收过期租约'}
              </button>
              {reclaimMsg ? (
                <span
                  className={
                    reclaimMsg.startsWith('失败') ? 'text-xs text-danger' : 'text-xs text-success'
                  }
                >
                  {reclaimMsg}
                </span>
              ) : null}
            </div>
          </section>

          <section className="rounded-lg border border-border bg-surface p-4 text-sm">
            <h2 className="mb-3 font-semibold">最近错误（平台任务）</h2>
            {recentErrors.length === 0 ? (
              <EmptyState title="暂无失败 / 放弃任务" />
            ) : (
              <ul className="space-y-3">
                {recentErrors.map((job) => (
                  <li key={job.id} className="rounded border border-border px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs">
                        {shortId(job.id)} · {job.repository}
                      </span>
                      <StatusBadge status={job.status} />
                    </div>
                    <div className="mt-1 break-all text-xs text-danger">
                      {job.last_error || job.reason || '无详情'}
                    </div>
                    <div className="mt-1 text-xs text-text-muted">
                      {formatDateTime(job.updated_at)}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </PageContainer>
    </>
  )
}
