import { useCallback, useEffect, useMemo, useState } from 'react'
import { Icon } from '../components/common/Icon'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { useWorkspace } from '../components/shell/WorkspaceContext'
import { friendlyError } from '../lib/errors'
import { formatRelativeTime } from '../lib/taskCopy'
import { fetchCostReport } from '../lib/platformApi'
import type { CostReport } from '../lib/platformApi'

function money(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '$0'
  if (value === 0) return '$0'
  return `$${value.toFixed(value < 0.01 ? 4 : 2)}`
}

function Kpi({
  label,
  value,
  hint,
  icon,
}: {
  label: string
  value: string
  hint: string
  icon: 'dollar' | 'calendar' | 'chart' | 'zap'
}) {
  return (
    <div className="rounded-xl border border-border bg-surface p-3.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium text-text-muted">{label}</span>
        <Icon name={icon} className="h-4 w-4 text-text-faint" />
      </div>
      <div className="mt-2 text-[22px] font-semibold leading-none tracking-tight text-text">
        {value}
      </div>
      <div className="mt-1.5 truncate text-[10px] text-text-faint">{hint}</div>
    </div>
  )
}

function BarList({
  rows,
  empty,
}: {
  rows: Array<{ label: string; value: number }>
  empty: string
}) {
  const max = Math.max(...rows.map((row) => row.value), 0)
  if (rows.length === 0) {
    return (
      <div className="px-3.5 py-8 text-center text-[11px] text-text-faint">
        {empty}
      </div>
    )
  }
  return (
    <div className="space-y-2.5 px-3.5 py-3">
      {rows.map((row) => (
        <div key={row.label}>
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="min-w-0 truncate text-text-muted">{row.label}</span>
            <span className="shrink-0 tabular-nums text-text">
              {money(row.value)}
            </span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-hover">
            <div
              className="h-full rounded-full bg-primary/70"
              style={{ width: `${max > 0 ? Math.max(2, (row.value / max) * 100) : 0}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

export function UsagePage() {
  const { overview, refresh: refreshWorkspace } = useWorkspace()
  const [report, setReport] = useState<CostReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async (silent = false) => {
    if (silent) setRefreshing(true)
    else setLoading(true)
    setError(null)
    try {
      setReport(await fetchCostReport())
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function refresh() {
    await Promise.all([load(true), refreshWorkspace(true)])
  }

  const dailyLimit = report?.daily_cost_limit ?? overview?.costs.daily_cost_limit ?? null
  const today = report?.today_usd ?? overview?.costs.today_usd ?? 0
  const budgetPercent =
    dailyLimit && dailyLimit > 0 ? Math.min(100, (today / dailyLimit) * 100) : 0

  const byModel = useMemo(
    () =>
      [...(report?.by_model || [])]
        .sort((a, b) => b.cost_usd - a.cost_usd)
        .slice(0, 8)
        .map((row) => ({ label: row.model || '未知模型', value: row.cost_usd })),
    [report],
  )
  const byMode = useMemo(
    () =>
      [...(report?.by_mode || [])]
        .sort((a, b) => b.cost_usd - a.cost_usd)
        .map((row) => ({ label: row.mode || '未知模式', value: row.cost_usd })),
    [report],
  )
  const byRepository = useMemo(
    () =>
      [...(report?.by_repository || [])]
        .sort((a, b) => b.total_usd - a.total_usd)
        .slice(0, 8),
    [report],
  )

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf="用量"
        actions={
          <HeaderButton title="刷新" onClick={() => void refresh()}>
            {refreshing ? (
              <Icon name="loader" className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Icon name="refresh" className="h-3.5 w-3.5" />
            )}
          </HeaderButton>
        }
      />

      <div className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-text">
            用量
          </h1>
          <p className="text-[12px] text-text-muted">
            模型调用、任务成本与仓库分布。预算触顶后平台会硬停新的 Agent 运行。
          </p>
        </div>

        {error ? (
          <div className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">
            {error}
          </div>
        ) : null}

        <div className="mt-4 grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <Kpi
            label="今日"
            value={money(today)}
            hint={
              overview?.costs.task_count_with_cost
                ? `${overview.costs.task_count_with_cost} 个任务含成本`
                : '按任务记录汇总'
            }
            icon="dollar"
          />
          <Kpi
            label="本周"
            value={money(report?.week_usd ?? overview?.costs.week_usd ?? 0)}
            hint="最近 7 天"
            icon="calendar"
          />
          <Kpi
            label="本月"
            value={money(report?.month_usd ?? overview?.costs.month_usd ?? 0)}
            hint="自然月累计"
            icon="chart"
          />
          <Kpi
            label="预算剩余"
            value={
              report?.remaining_usd != null
                ? money(report.remaining_usd)
                : dailyLimit
                  ? money(Math.max(0, dailyLimit - today))
                  : '未设置'
            }
            hint={
              dailyLimit
                ? `每日上限 ${money(dailyLimit)}`
                : '在设置中配置每日预算'
            }
            icon="zap"
          />
        </div>

        <section className="mt-4 rounded-xl border border-border bg-surface px-3.5 py-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[12px] font-medium text-text">每日预算</div>
            <div className="text-[11px] text-text-faint">
              {dailyLimit
                ? `${money(today)} / ${money(dailyLimit)}`
                : '未设置每日上限'}
            </div>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-surface-hover">
            <div
              className={`h-full rounded-full ${
                budgetPercent >= 100
                  ? 'bg-danger'
                  : budgetPercent >= 80
                    ? 'bg-warning'
                    : 'bg-primary'
              }`}
              style={{ width: `${budgetPercent}%` }}
            />
          </div>
          {report?.hard_stop || report?.over_daily_limit ? (
            <div className="mt-2 text-[11px] text-danger">
              {report?.budget_reason || '预算已触顶，新的运行会被暂停。'}
            </div>
          ) : null}
        </section>

        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <section className="rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
              <h2 className="text-[12px] font-semibold text-text">按模型</h2>
              <span className="text-[10px] text-text-faint">
                {byModel.length} 个
              </span>
            </div>
            {loading && !report ? (
              <div className="space-y-2 p-3.5">
                {Array.from({ length: 4 }).map((_, index) => (
                  <div
                    key={index}
                    className="h-6 animate-pulse rounded bg-surface-hover"
                  />
                ))}
              </div>
            ) : (
              <BarList rows={byModel} empty="还没有模型成本记录。" />
            )}
          </section>

          <section className="rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
              <h2 className="text-[12px] font-semibold text-text">按模式</h2>
              <span className="text-[10px] text-text-faint">
                {byMode.length} 个
              </span>
            </div>
            {loading && !report ? (
              <div className="space-y-2 p-3.5">
                {Array.from({ length: 3 }).map((_, index) => (
                  <div
                    key={index}
                    className="h-6 animate-pulse rounded bg-surface-hover"
                  />
                ))}
              </div>
            ) : (
              <BarList rows={byMode} empty="还没有模式成本记录。" />
            )}
          </section>
        </div>

        <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <section className="rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
              <h2 className="text-[12px] font-semibold text-text">按仓库</h2>
              <span className="text-[10px] text-text-faint">
                {byRepository.length} 个
              </span>
            </div>
            {byRepository.length > 0 ? (
              <div className="divide-y divide-border">
                {byRepository.map((row) => (
                  <div
                    key={row.repository}
                    className="flex items-center gap-2 px-3.5 py-2.5"
                  >
                    <Icon
                      name="repo"
                      className="h-3.5 w-3.5 shrink-0 text-text-faint"
                    />
                    <span className="min-w-0 flex-1 truncate text-[12px] text-text">
                      {row.repository}
                    </span>
                    <span className="text-[11px] tabular-nums text-text-muted">
                      {money(row.total_usd)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="px-3.5 py-8 text-center text-[11px] text-text-faint">
                还没有仓库成本记录。
              </div>
            )}
          </section>

          <section className="rounded-xl border border-border bg-surface">
            <div className="flex h-10 items-center justify-between border-b border-border px-3.5">
              <h2 className="text-[12px] font-semibold text-text">最近记录</h2>
              <span className="text-[10px] text-text-faint">
                {report?.recent.length || 0}
              </span>
            </div>
            {report && report.recent.length > 0 ? (
              <div className="divide-y divide-border">
                {report.recent.slice(0, 8).map((row) => (
                  <div
                    key={row.id}
                    className="flex items-center gap-2 px-3.5 py-2.5"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[11px] text-text">
                        {row.repository || '—'} · {row.mode || '任务'}
                      </span>
                      <span className="block truncate text-[10px] text-text-faint">
                        {row.model_name || '—'} · {formatRelativeTime(row.recorded_at)}
                      </span>
                    </span>
                    <span className="text-[11px] tabular-nums text-text">
                      {money(row.cost_usd)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="px-3.5 py-8 text-center text-[11px] text-text-faint">
                还没有成本记录。
              </div>
            )}
          </section>
        </div>

        {report?.note ? (
          <p className="mt-3 text-[10px] text-text-faint">{report.note}</p>
        ) : null}
      </div>
    </div>
  )
}
