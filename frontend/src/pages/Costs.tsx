import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatCard } from '../components/common/StatCard'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import { formatDateTime, formatMode, formatMoney } from '../lib/format'
import { fetchCostReport, type CostReport } from '../lib/platformApi'

export function CostsPage() {
  const { data: status, stale, refresh: refreshStatus } = useStatus()
  const [report, setReport] = useState<CostReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setReport(await fetchCostReport())
    } catch (err) {
      setReport(null)
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  if (loading && !report) {
    return (
      <>
        <Header title="成本" />
        <PageContainer>
          <LoadingState />
        </PageContainer>
      </>
    )
  }

  return (
    <>
      <Header
        title="成本"
        subtitle="用量台账、归集与日预算硬限额"
        generatedAt={report?.generated_at ?? status?.generated_at}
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
            <ErrorState title="成本拉取失败" detail={error} />
            {error.includes('登录') ? (
              <p className="mt-2 text-sm">
                <Link to="/login" className="text-primary hover:underline">
                  去登录
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}

        {report ? (
          <>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <StatCard label="今日" value={formatMoney(report.today_usd)} />
              <StatCard label="本周" value={formatMoney(report.week_usd)} />
              <StatCard label="本月" value={formatMoney(report.month_usd)} />
              <StatCard
                label="日限额"
                value={
                  report.daily_cost_limit == null
                    ? '未设置'
                    : formatMoney(report.daily_cost_limit)
                }
                tone={report.over_daily_limit ? 'danger' : 'default'}
                hint={
                  report.over_daily_limit
                    ? '已硬停止新 Agent Execution'
                    : report.remaining_usd == null
                      ? '无硬限额'
                      : `剩余 ${formatMoney(report.remaining_usd)}`
                }
              />
            </div>

            <p className="mt-4 text-xs text-text-muted">{report.note}</p>
            {report.hard_stop ? (
              <p className="mt-2 text-sm text-danger">
                预算闸已触发（{report.budget_reason}）。请提高日限额或等待次日重置。
              </p>
            ) : null}

            <section className="mt-6 rounded-lg border border-border bg-surface p-4">
              <h2 className="mb-3 font-semibold">最近用量记录</h2>
              {report.recent.length === 0 ? (
                <EmptyState title="暂无台账" detail="执行 Agent 并收集产物后会出现在这里。" />
              ) : (
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-text-muted">
                    <tr>
                      <th className="py-2 font-medium">时间</th>
                      <th className="py-2 font-medium">仓库</th>
                      <th className="py-2 font-medium">模式</th>
                      <th className="py-2 font-medium">模型</th>
                      <th className="py-2 font-medium">成本</th>
                      <th className="py-2 font-medium">调用</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.recent.map((row) => (
                      <tr key={row.id} className="border-t border-border">
                        <td className="py-3 text-text-muted">
                          {formatDateTime(row.recorded_at)}
                        </td>
                        <td className="py-3">{row.repository || '—'}</td>
                        <td className="py-3">{formatMode(row.mode || '')}</td>
                        <td className="py-3 font-mono text-xs">{row.model_name || '—'}</td>
                        <td className="py-3">{formatMoney(row.cost_usd)}</td>
                        <td className="py-3">{row.api_calls ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            <div className="mt-6 grid gap-4 xl:grid-cols-2">
              <section className="rounded-lg border border-border bg-surface p-4">
                <h2 className="mb-3 font-semibold">按模式</h2>
                {report.by_mode.length === 0 ? (
                  <EmptyState title="暂无数据" />
                ) : (
                  <table className="w-full text-left text-sm">
                    <thead className="text-xs text-text-muted">
                      <tr>
                        <th className="py-2 font-medium">模式</th>
                        <th className="py-2 font-medium">成本</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.by_mode.map((row) => (
                        <tr key={row.mode} className="border-t border-border">
                          <td className="py-3">{formatMode(row.mode)}</td>
                          <td className="py-3">{formatMoney(row.cost_usd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </section>
              <section className="rounded-lg border border-border bg-surface p-4">
                <h2 className="mb-3 font-semibold">按模型</h2>
                {report.by_model.length === 0 ? (
                  <EmptyState title="暂无数据" />
                ) : (
                  <table className="w-full text-left text-sm">
                    <thead className="text-xs text-text-muted">
                      <tr>
                        <th className="py-2 font-medium">模型</th>
                        <th className="py-2 font-medium">成本</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.by_model.map((row) => (
                        <tr key={row.model} className="border-t border-border">
                          <td className="py-3 font-mono text-xs">{row.model}</td>
                          <td className="py-3">{formatMoney(row.cost_usd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </section>
            </div>
          </>
        ) : !error ? (
          <EmptyState title="暂无成本数据" />
        ) : null}
      </PageContainer>
    </>
  )
}
