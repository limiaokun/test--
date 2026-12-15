import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { LoadingState } from '../../components/common/LoadingState'
import { StatCard } from '../../components/common/StatCard'
import { Header } from '../../components/layout/Header'
import { PageContainer } from '../../components/layout/PageContainer'
import { TestStatusBadge } from '../../components/validation/TestStatusBadge'
import { formatDateTime, shortId } from '../../lib/format'
import { loginUrl } from '../../lib/platformApi'
import {
  fetchValidationOverview,
  fetchValidationSuites,
  runValidationSuite,
} from '../../lib/platformApi'
import {
  formatRecentWindow,
  formatRunType,
  friendlyApiError,
} from '../../lib/validationLabels'
import type { ValidationOverview as Overview, ValidationSuite } from '../../types/platform'

export function ValidationOverviewPage() {
  const navigate = useNavigate()
  const [overview, setOverview] = useState<Overview | null>(null)
  const [suites, setSuites] = useState<ValidationSuite[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [ov, suiteList] = await Promise.all([
        fetchValidationOverview(),
        fetchValidationSuites(),
      ])
      setOverview(ov)
      setSuites(suiteList)
    } catch (err) {
      setError(friendlyApiError(err))
      setOverview(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const runAll = async () => {
    const smoke = suites.find((s) => s.key === 'smoke') || suites[0]
    if (!smoke) return
    setBusy(true)
    setError(null)
    try {
      const run = await runValidationSuite(smoke.id, { sync: false })
      navigate(`/validation/runs/${run.id}`)
    } catch (err) {
      setError(friendlyApiError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Header
        title="验证中心"
        subtitle="集中查看系统自检结果，确认各模块是否健康"
        onRefresh={() => void load()}
      />
      <PageContainer>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-text-muted">
            这里展示的是真实测试结果。没跑过的不会显示成「已通过」。
          </div>
          <button
            type="button"
            disabled={busy || !suites.length}
            onClick={() => void runAll()}
            className="rounded-md bg-primary px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? '正在运行…' : '一键运行冒烟测试'}
          </button>
        </div>

        {error ? (
          <div className="mb-4">
            <ErrorState title="加载失败" detail={error} />
            {/登录|尚未登录/i.test(error) ? (
              <p className="mt-2 text-sm">
                <a className="text-primary hover:underline" href={loginUrl('/validation')}>
                  去登录
                </a>
                ，登录后会自动准备好内置冒烟测试。
              </p>
            ) : null}
          </div>
        ) : null}

        {loading && !overview ? (
          <LoadingState />
        ) : !overview ? (
          <EmptyState title="还没有验证数据" detail="登录后会自动准备好基础测试套件。" />
        ) : (
          <>
            <div className="mb-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <StatCard label="测试用例" value={overview.total_cases} />
              <StatCard
                label="最近通过率"
                value={
                  overview.recent_pass_rate == null
                    ? '暂无'
                    : `${overview.recent_pass_rate}%`
                }
                hint={formatRecentWindow(overview.recent_window)}
                tone={
                  overview.recent_pass_rate == null
                    ? 'default'
                    : overview.recent_pass_rate >= 90
                      ? 'success'
                      : 'warning'
                }
              />
              <StatCard
                label="正在运行"
                value={overview.running_runs}
                tone={overview.running_runs ? 'primary' : 'default'}
              />
              <StatCard
                label="最近失败"
                value={overview.recent_failed_runs}
                tone={overview.recent_failed_runs ? 'danger' : 'success'}
              />
            </div>

            <section className="mb-6 rounded-lg border border-border bg-surface p-4">
              <h2 className="mb-3 text-sm font-semibold">模块健康情况</h2>
              <div className="space-y-2">
                {overview.modules.map((mod) => (
                  <div
                    key={mod.suite_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border px-3 py-2"
                  >
                    <div>
                      <div className="font-medium">{mod.name}</div>
                      <div className="text-xs text-text-muted">
                        共 {mod.total} 个用例 · 通过 {mod.passed} · 失败 {mod.failed} · 阻塞{' '}
                        {mod.blocked}
                        {mod.last_run_at ? ` · 上次 ${formatDateTime(mod.last_run_at)}` : ' · 还没跑过'}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <TestStatusBadge status={mod.status} />
                      <Link
                        to={`/validation/suites/${mod.suite_id}`}
                        className="text-sm text-primary hover:underline"
                      >
                        查看详情
                      </Link>
                    </div>
                  </div>
                ))}
                {!overview.modules.length ? (
                  <div className="text-sm text-text-muted">暂时还没有测试套件</div>
                ) : null}
              </div>
            </section>

            <section className="rounded-lg border border-border bg-surface p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold">最近运行记录</h2>
                <Link to="/validation/runs" className="text-sm text-primary hover:underline">
                  查看全部
                </Link>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-text-muted">
                    <tr>
                      <th className="py-2 pr-3">编号</th>
                      <th className="py-2 pr-3">类型</th>
                      <th className="py-2 pr-3">结果</th>
                      <th className="py-2 pr-3">时间</th>
                      <th className="py-2">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.recent_runs.map((run) => (
                      <tr key={run.id} className="border-t border-border">
                        <td className="py-2 pr-3 text-xs text-text-muted">{shortId(run.id)}</td>
                        <td className="py-2 pr-3">{formatRunType(run.run_type)}</td>
                        <td className="py-2 pr-3">
                          <TestStatusBadge status={run.status} />
                        </td>
                        <td className="py-2 pr-3">{formatDateTime(run.created_at)}</td>
                        <td className="py-2">
                          <Link
                            to={`/validation/runs/${run.id}`}
                            className="text-primary hover:underline"
                          >
                            查看
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!overview.recent_runs.length ? (
                  <div className="py-4 text-sm text-text-muted">
                    还没有运行记录。可以先点右上角「一键运行冒烟测试」。
                  </div>
                ) : null}
              </div>
            </section>
          </>
        )}
      </PageContainer>
    </>
  )
}
