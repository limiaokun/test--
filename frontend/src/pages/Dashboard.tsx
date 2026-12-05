import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatCard } from '../components/common/StatCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { useStatus } from '../hooks/StatusContext'
import { fetchHealth } from '../lib/api'
import { formatDateTime, formatMode, formatMoney, shortId } from '../lib/format'
import { fetchOverview } from '../lib/platformApi'
import type { PlatformOverview } from '../types/platform'

export function DashboardPage() {
  const { data: status, stale, refresh: refreshStatus } = useStatus()
  const [overview, setOverview] = useState<PlatformOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [apiOk, setApiOk] = useState<boolean | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchOverview()
      setOverview(data)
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

  const refresh = () => {
    void load()
    void refreshStatus()
  }

  if (loading && !overview) {
    return (
      <>
        <Header title="仪表盘" />
        <PageContainer>
          <LoadingState />
        </PageContainer>
      </>
    )
  }

  const tasks = overview?.tasks
  const costs = overview?.costs
  const q = status?.queue

  return (
    <>
      <Header
        title="仪表盘"
        subtitle="平台任务与绑仓概况"
        generatedAt={overview?.generated_at ?? status?.generated_at}
        operator={status?.operator}
        stale={stale}
        onRefresh={refresh}
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="概览拉取失败" detail={error} />
            {error.includes('登录') ? (
              <p className="mt-2 text-sm">
                <Link to="/login" className="text-primary hover:underline">
                  去登录
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}

        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          <StatCard label="排队中" value={tasks?.pending ?? '—'} tone="primary" />
          <StatCard label="进行中" value={tasks?.running ?? '—'} tone="warning" />
          <StatCard
            label="失败 / 放弃"
            value={tasks?.failed ?? '—'}
            tone={(tasks?.failed ?? 0) > 0 ? 'danger' : 'default'}
          />
          <StatCard
            label="今日成本"
            value={costs ? formatMoney(costs.today_usd) : '—'}
            hint={costs?.note}
            tone={costs?.over_daily_limit ? 'danger' : 'default'}
          />
        </div>

        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <section className="rounded-lg border border-border bg-surface p-4">
            <h2 className="mb-3 text-sm font-semibold">服务健康</h2>
            <ul className="space-y-2 text-sm">
              <li className="flex justify-between">
                <span className="text-text-muted">API</span>
                <span>{apiOk == null ? '检测中' : apiOk ? '正常' : '异常'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">平台库</span>
                <span>{overview?.health.platform_db ? '正常' : error ? '不可用' : '—'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">已启用绑仓</span>
                <span>
                  {overview
                    ? `${overview.repositories.enabled} / ${overview.repositories.bound}`
                    : '—'}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">队列</span>
                <span>{q?.enabled ? `已启用 · ${q.backend}` : q ? '未启用' : '—'}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-text-muted">Worker</span>
                <span
                  className={
                    (overview?.health.worker?.alive || status?.worker?.alive)
                      ? 'text-success'
                      : 'text-text-muted'
                  }
                >
                  {(() => {
                    const w = overview?.health.worker ?? status?.worker
                    if (!w) return '—'
                    if (w.alive) return '在线'
                    if (w.status === 'missing') return '无心跳'
                    if (w.status === 'stale') return '心跳过期'
                    return w.status
                  })()}
                </span>
              </li>
            </ul>
          </section>

          <section className="rounded-lg border border-border bg-surface p-4">
            <h2 className="mb-3 text-sm font-semibold">任务概况</h2>
            {tasks ? (
              <dl className="grid grid-cols-[6.5rem_1fr] gap-y-2 text-sm">
                <dt className="text-text-muted">总计</dt>
                <dd>{tasks.total}</dd>
                <dt className="text-text-muted">成功</dt>
                <dd>{tasks.succeeded}</dd>
                <dt className="text-text-muted">取消</dt>
                <dd>{tasks.cancelled}</dd>
                <dt className="text-text-muted">活跃</dt>
                <dd>{overview?.health.active_tasks ?? 0}</dd>
              </dl>
            ) : (
              <EmptyState title="暂无平台任务数据" detail="登录后可查看租户任务汇总。" />
            )}
          </section>
        </div>

        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <section className="rounded-lg border border-border bg-surface p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold">最近任务</h2>
              <Link to="/tasks" className="text-xs text-primary hover:underline">
                全部
              </Link>
            </div>
            {!tasks || tasks.recent.length === 0 ? (
              <EmptyState title="暂无任务" detail="还没有平台任务记录。" />
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-text-muted">
                  <tr>
                    <th className="py-2 font-medium">任务</th>
                    <th className="py-2 font-medium">模式</th>
                    <th className="py-2 font-medium">状态</th>
                    <th className="py-2 font-medium">更新</th>
                  </tr>
                </thead>
                <tbody>
                  {tasks.recent.map((job) => (
                    <tr key={job.id} className="border-t border-border">
                      <td className="py-3 font-mono text-xs">
                        <Link to="/tasks" className="hover:underline">
                          {shortId(job.id)}
                        </Link>
                      </td>
                      <td className="py-3">{formatMode(job.mode)}</td>
                      <td className="py-3">
                        <StatusBadge status={job.status} />
                      </td>
                      <td className="py-3 text-text-muted">{formatDateTime(job.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="rounded-lg border border-border bg-surface p-4">
            <h2 className="mb-3 text-sm font-semibold">最近异常</h2>
            {!tasks || tasks.recent_errors.length === 0 ? (
              <EmptyState title="暂无异常任务" />
            ) : (
              <ul className="space-y-3 text-sm">
                {tasks.recent_errors.map((job) => (
                  <li key={job.id} className="rounded border border-border px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs">{shortId(job.id)}</span>
                      <StatusBadge status={job.status} />
                    </div>
                    <div className="mt-1 text-text-muted">{job.repository}</div>
                    <div className="mt-1 break-all text-xs text-danger">
                      {job.last_error || job.reason || '无错误信息'}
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
