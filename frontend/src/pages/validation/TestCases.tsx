import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { LoadingState } from '../../components/common/LoadingState'
import { Header } from '../../components/layout/Header'
import { PageContainer } from '../../components/layout/PageContainer'
import { TestStatusBadge } from '../../components/validation/TestStatusBadge'
import { formatDateTime } from '../../lib/format'
import {
  fetchValidationCase,
  fetchValidationCaseHistory,
  fetchValidationCases,
  runValidationCase,
} from '../../lib/platformApi'
import {
  formatPriority,
  formatTestType,
  friendlyApiError,
} from '../../lib/validationLabels'
import type {
  ValidationCase,
  ValidationCaseRun,
  ValidationSuite,
} from '../../types/platform'

export function TestCasesPage() {
  const { caseId } = useParams()
  const navigate = useNavigate()
  const [cases, setCases] = useState<ValidationCase[]>([])
  const [selected, setSelected] = useState<ValidationCase | null>(null)
  const [suite, setSuite] = useState<ValidationSuite | null>(null)
  const [history, setHistory] = useState<ValidationCaseRun[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await fetchValidationCases()
      setCases(list)
      const id = caseId || list[0]?.id
      if (!id) {
        setSelected(null)
        setSuite(null)
        setHistory([])
        return
      }
      const [detail, hist] = await Promise.all([
        fetchValidationCase(id),
        fetchValidationCaseHistory(id),
      ])
      setSelected(detail.case)
      setSuite(detail.suite)
      setHistory(hist.history)
    } catch (err) {
      setError(friendlyApiError(err))
    } finally {
      setLoading(false)
    }
  }, [caseId])

  useEffect(() => {
    void load()
  }, [load])

  const runCase = async () => {
    if (!selected) return
    setBusy(true)
    try {
      const run = await runValidationCase(selected.id, { sync: false })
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
        title="测试用例"
        subtitle="每个用例对应一个具体检查场景"
        onRefresh={() => void load()}
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="加载失败" detail={error} />
          </div>
        ) : null}
        {loading ? (
          <LoadingState />
        ) : !cases.length ? (
          <EmptyState title="还没有测试用例" />
        ) : (
          <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
            <aside className="max-h-[70vh] space-y-1 overflow-auto">
              {cases.map((item) => (
                <Link
                  key={item.id}
                  to={`/validation/cases/${item.id}`}
                  className={`block rounded-md border px-3 py-2 text-sm ${
                    selected?.id === item.id
                      ? 'border-primary bg-primary/10'
                      : 'border-border hover:bg-surface-hover'
                  }`}
                >
                  <div className="font-medium">{item.name}</div>
                  <div className="text-xs text-text-muted">
                    {formatPriority(item.priority)} · {formatTestType(item.test_type)}
                  </div>
                </Link>
              ))}
            </aside>
            {selected ? (
              <section className="space-y-4">
                <div className="rounded-lg border border-border bg-surface p-4">
                  <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.name}</h2>
                      <p className="mt-2 text-sm text-text-muted">
                        {selected.description || '暂无说明'}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void runCase()}
                      className="rounded-md bg-primary px-3 py-2 text-sm text-white disabled:opacity-50"
                    >
                      {busy ? '正在运行…' : '运行这个用例'}
                    </button>
                  </div>
                  <dl className="grid gap-3 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="text-text-muted">所属套件</dt>
                      <dd>{suite?.name || '未知套件'}</dd>
                    </div>
                    <div>
                      <dt className="text-text-muted">优先级</dt>
                      <dd>{formatPriority(selected.priority)}</dd>
                    </div>
                    <div>
                      <dt className="text-text-muted">测试类型</dt>
                      <dd>{formatTestType(selected.test_type)}</dd>
                    </div>
                    <div>
                      <dt className="text-text-muted">是否必要</dt>
                      <dd>{selected.required ? '是，发布前必须通过' : '否，可选'}</dd>
                    </div>
                  </dl>
                </div>

                <div className="rounded-lg border border-border bg-surface p-4">
                  <h3 className="mb-2 text-sm font-semibold">怎么判定通过？</h3>
                  <p className="text-sm text-text-muted">
                    系统会按预先写好的检查规则自动判断，不会让被测流程自己说「我通过了」。
                    你只要看运行结果和证据即可。
                  </p>
                </div>

                <div className="rounded-lg border border-border bg-surface p-4">
                  <h3 className="mb-3 text-sm font-semibold">历史结果</h3>
                  {!history.length ? (
                    <div className="text-sm text-text-muted">还没跑过这个用例</div>
                  ) : (
                    <ul className="space-y-2">
                      {history.map((item) => (
                        <li
                          key={item.id}
                          className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 last:border-0"
                        >
                          <div className="text-sm">
                            <TestStatusBadge status={item.status} />
                            <span className="ml-2 text-text-muted">
                              {formatDateTime(item.created_at)}
                            </span>
                            {item.error_message ? (
                              <div className="mt-1 text-xs text-danger">
                                {friendlyApiError(item.error_message)}
                              </div>
                            ) : null}
                          </div>
                          <Link
                            to={`/validation/runs/${item.run_id}`}
                            className="text-sm text-primary hover:underline"
                          >
                            查看那次运行
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>
            ) : null}
          </div>
        )}
      </PageContainer>
    </>
  )
}
