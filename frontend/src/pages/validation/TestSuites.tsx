import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { LoadingState } from '../../components/common/LoadingState'
import { Header } from '../../components/layout/Header'
import { PageContainer } from '../../components/layout/PageContainer'
import {
  fetchValidationSuite,
  fetchValidationSuites,
  runValidationSuite,
} from '../../lib/platformApi'
import { formatCategory, friendlyApiError } from '../../lib/validationLabels'
import type { ValidationCase, ValidationSuite } from '../../types/platform'

export function TestSuitesPage() {
  const { suiteId } = useParams()
  const navigate = useNavigate()
  const [suites, setSuites] = useState<ValidationSuite[]>([])
  const [selected, setSelected] = useState<ValidationSuite | null>(null)
  const [cases, setCases] = useState<ValidationCase[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await fetchValidationSuites()
      setSuites(list)
      const id = suiteId || list[0]?.id
      if (!id) {
        setSelected(null)
        setCases([])
        return
      }
      const detail = await fetchValidationSuite(id)
      setSelected(detail.suite)
      setCases(detail.cases)
    } catch (err) {
      setError(friendlyApiError(err))
    } finally {
      setLoading(false)
    }
  }, [suiteId])

  useEffect(() => {
    void load()
  }, [load])

  const runSuite = async () => {
    if (!selected) return
    setBusy(true)
    try {
      const run = await runValidationSuite(selected.id, { sync: false })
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
        title="测试套件"
        subtitle="按模块分组的测试集合，可整组运行"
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
        ) : !suites.length ? (
          <EmptyState title="还没有测试套件" detail="登录后会自动准备好基础冒烟测试。" />
        ) : (
          <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
            <aside className="space-y-2">
              {suites.map((suite) => (
                <Link
                  key={suite.id}
                  to={`/validation/suites/${suite.id}`}
                  className={`block rounded-md border px-3 py-2 text-sm ${
                    selected?.id === suite.id
                      ? 'border-primary bg-primary/10'
                      : 'border-border hover:bg-surface-hover'
                  }`}
                >
                  <div className="font-medium">{suite.name}</div>
                  <div className="text-xs text-text-muted">{formatCategory(suite.category)}</div>
                </Link>
              ))}
            </aside>
            <section className="rounded-lg border border-border bg-surface p-4">
              {selected ? (
                <>
                  <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.name}</h2>
                      <p className="mt-1 text-sm text-text-muted">
                        {selected.description || '暂无说明'}
                      </p>
                      <div className="mt-2 text-xs text-text-muted">
                        {formatCategory(selected.category)} · 共 {cases.length} 个用例
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void runSuite()}
                      className="rounded-md bg-primary px-3 py-2 text-sm text-white disabled:opacity-50"
                    >
                      {busy ? '正在运行…' : '运行本套件'}
                    </button>
                  </div>
                  <ul className="space-y-2">
                    {cases.map((item) => (
                      <li
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border px-3 py-2"
                      >
                        <div>
                          <div className="text-sm font-medium">{item.name}</div>
                          <div className="text-xs text-text-muted">
                            {item.description || '暂无说明'}
                          </div>
                        </div>
                        <Link
                          to={`/validation/cases/${item.id}`}
                          className="shrink-0 text-sm text-primary hover:underline"
                        >
                          查看说明
                        </Link>
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
            </section>
          </div>
        )}
      </PageContainer>
    </>
  )
}
