import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatCard } from '../components/common/StatCard'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import { formatMoney } from '../lib/format'

export function FleetPage() {
  const { data, error, loading, stale, refresh } = useStatus()
  const fleet = data?.fleet

  return (
    <>
      <Header
        title="Fleet 策略"
        subtitle="多仓库策略与覆盖（只读）"
        generatedAt={data?.generated_at}
        operator={data?.operator}
        stale={stale}
        onRefresh={() => void refresh()}
      />
      <PageContainer>
        {error ? <div className="mb-4"><ErrorState title="状态拉取失败" detail={error} /></div> : null}
        {loading && !data ? <LoadingState /> : null}
        {data?.fleet_error ? (
          <ErrorState title="Fleet 不可用" detail={data.fleet_error} />
        ) : null}
        {!data?.fleet_error && !fleet ? (
          <EmptyState title="暂无 Fleet 数据" />
        ) : null}
        {fleet ? (
          <>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <StatCard label="已接入" value={fleet.enabled_count + fleet.disabled_count} />
              <StatCard label="已启用" value={fleet.enabled_count} tone="success" />
              <StatCard label="已停用" value={fleet.disabled_count} />
              <StatCard
                label="Fleet 今日成本"
                value={formatMoney(fleet.fleet_daily_cost_usd)}
                hint={
                  fleet.fleet_daily_cost_limit != null
                    ? `限额 ${formatMoney(fleet.fleet_daily_cost_limit)}${fleet.fleet_daily_cost_over ? ' · 已超限' : ''}`
                    : undefined
                }
                tone={fleet.fleet_daily_cost_over ? 'danger' : 'default'}
              />
            </div>
            <section className="mt-6 rounded-lg border border-border bg-surface p-4 text-sm">
              <h2 className="mb-3 font-semibold">配置来源说明</h2>
              <p className="text-text-muted">
                实际合并顺序：BotConfig 默认 → Fleet defaults → 仓库 `.github/issue-fix-bot.yml` →
                repositories.&lt;owner/name&gt;.settings。本页只读展示快照，不提供在线改 YAML / 启停。
              </p>
              <dl className="mt-4 grid grid-cols-[7rem_1fr] gap-y-2">
                <dt className="text-text-muted">配置路径</dt>
                <dd className="font-mono text-xs">{fleet.fleet_path || '（无）'}</dd>
                <dt className="text-text-muted">平台闸门</dt>
                <dd>
                  {fleet.platform_allowlist_active
                    ? '已激活（仅已绑定且启用的仓库可调度）'
                    : '未激活（无绑仓时回退 Fleet YAML）'}
                </dd>
              </dl>
            </section>
            <section className="mt-6 rounded-lg border border-border bg-surface p-4">
              <h2 className="mb-3 font-semibold">仓库覆盖一览</h2>
              {(fleet.repositories ?? []).length === 0 ? (
                <EmptyState title="无仓库覆盖行" />
              ) : (
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-text-muted">
                    <tr>
                      <th className="py-2 font-medium">仓库</th>
                      <th className="py-2 font-medium">来源</th>
                      <th className="py-2 font-medium">状态</th>
                      <th className="py-2 font-medium">今日</th>
                      <th className="py-2 font-medium">限额</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fleet.repositories.map((row) => (
                      <tr key={row.repository} className="border-t border-border">
                        <td className="py-3">
                          {row.repository}
                          {row.bound ? (
                            <span className="ml-2 text-xs text-primary">已绑仓</span>
                          ) : null}
                        </td>
                        <td className="py-3 text-text-muted">
                          {row.source === 'platform' ? '平台' : 'Fleet'}
                        </td>
                        <td className={`py-3 ${row.enabled ? 'text-success' : 'text-danger'}`}>
                          {row.enabled ? '可调度' : '不可调度'}
                        </td>
                        <td className="py-3">{row.cost_error ? '错误' : formatMoney(row.daily_cost_usd)}</td>
                        <td className="py-3">{formatMoney(row.daily_cost_limit)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </>
        ) : null}
      </PageContainer>
    </>
  )
}
