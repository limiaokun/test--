import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { LoadingState } from '../../components/common/LoadingState'
import { Header } from '../../components/layout/Header'
import { PageContainer } from '../../components/layout/PageContainer'
import { TestLogViewer } from '../../components/validation/TestLogViewer'
import { TestStatusBadge } from '../../components/validation/TestStatusBadge'
import { formatDateTime, shortId } from '../../lib/format'
import {
  cancelValidationRun,
  fetchValidationEvidence,
  fetchValidationRun,
  fetchValidationRunCases,
  fetchValidationRunLogs,
  fetchValidationRuns,
} from '../../lib/platformApi'
import {
  formatAssertionName,
  formatEvidenceType,
  formatRunType,
  friendlyApiError,
} from '../../lib/validationLabels'
import type {
  ValidationCaseRun,
  ValidationEvidence,
  ValidationLogEntry,
  ValidationRun,
} from '../../types/platform'

export function TestRunsPage() {
  const { runId } = useParams()
  const [runs, setRuns] = useState<ValidationRun[]>([])
  const [run, setRun] = useState<ValidationRun | null>(null)
  const [caseRuns, setCaseRuns] = useState<ValidationCaseRun[]>([])
  const [logs, setLogs] = useState<ValidationLogEntry[]>([])
  const [evidence, setEvidence] = useState<ValidationEvidence[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const lastLogId = useRef(0)

  const loadList = useCallback(async () => {
    const list = await fetchValidationRuns({ limit: 50 })
    setRuns(list)
    return list
  }, [])

  const loadDetail = useCallback(async (id: string, resetLogs = true) => {
    const [detail, withCases, ev] = await Promise.all([
      fetchValidationRun(id),
      fetchValidationRunCases(id),
      fetchValidationEvidence(id),
    ])
    setRun(detail.run)
    setCaseRuns(withCases.case_runs)
    setEvidence(ev)
    if (resetLogs) {
      lastLogId.current = 0
      const logRes = await fetchValidationRunLogs(id, 0)
      setLogs(logRes.logs)
      if (logRes.logs.length) {
        lastLogId.current = logRes.logs[logRes.logs.length - 1].id
      }
    }
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await loadList()
      const id = runId || list[0]?.id
      if (!id) {
        setRun(null)
        setCaseRuns([])
        setLogs([])
        setEvidence([])
        return
      }
      await loadDetail(id, true)
    } catch (err) {
      setError(friendlyApiError(err))
    } finally {
      setLoading(false)
    }
  }, [loadDetail, loadList, runId])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!run || !['QUEUED', 'RUNNING'].includes(String(run.status))) return
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const logRes = await fetchValidationRunLogs(run.id, lastLogId.current)
          if (logRes.logs.length) {
            setLogs((prev) => [...prev, ...logRes.logs])
            lastLogId.current = logRes.logs[logRes.logs.length - 1].id
          }
          const detail = await fetchValidationRunCases(run.id)
          setRun(detail.run)
          setCaseRuns(detail.case_runs)
          if (!['QUEUED', 'RUNNING'].includes(String(detail.run.status))) {
            const ev = await fetchValidationEvidence(run.id)
            setEvidence(ev)
            await loadList()
          }
        } catch {
          // ignore transient poll errors
        }
      })()
    }, 1200)
    return () => window.clearInterval(timer)
  }, [loadList, run])

  const onCancel = async () => {
    if (!run) return
    setBusy(true)
    try {
      const updated = await cancelValidationRun(run.id)
      setRun(updated)
      await loadDetail(run.id, false)
      await loadList()
    } catch (err) {
      setError(friendlyApiError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Header
        title="测试运行"
        subtitle="查看每次执行的进度、日志和证据"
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
        ) : !runs.length ? (
          <EmptyState
            title="还没有运行记录"
            detail="可以先去「测试套件」或「验证概览」点一下运行。"
          />
        ) : (
          <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
            <aside className="max-h-[70vh] space-y-1 overflow-auto">
              {runs.map((item) => (
                <Link
                  key={item.id}
                  to={`/validation/runs/${item.id}`}
                  className={`block rounded-md border px-3 py-2 text-sm ${
                    run?.id === item.id
                      ? 'border-primary bg-primary/10'
                      : 'border-border hover:bg-surface-hover'
                  }`}
                >
                  <div className="text-xs text-text-muted">{formatDateTime(item.created_at)}</div>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span>{formatRunType(item.run_type)}</span>
                    <TestStatusBadge status={item.status} />
                  </div>
                  <div className="mt-1 text-[11px] text-text-muted">编号 {shortId(item.id)}</div>
                </Link>
              ))}
            </aside>

            {run ? (
              <section className="space-y-4">
                <div className="rounded-lg border border-border bg-surface p-4">
                  <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="mt-1 flex flex-wrap items-center gap-2">
                        <TestStatusBadge status={run.status} />
                        <span className="text-sm text-text-muted">
                          {formatRunType(run.run_type)}
                        </span>
                      </div>
                      <div className="mt-2 text-sm text-text-muted">
                        开始 {run.started_at ? formatDateTime(run.started_at) : '—'}
                        {' · '}
                        结束 {run.finished_at ? formatDateTime(run.finished_at) : '—'}
                      </div>
                      <div className="mt-1 text-sm text-text-muted">
                        通过 {run.summary.passed ?? 0} · 失败 {run.summary.failed ?? 0} · 阻塞{' '}
                        {run.summary.blocked ?? 0} · 取消 {run.summary.cancelled ?? 0}
                      </div>
                      {run.commit_sha ? (
                        <div className="mt-1 text-xs text-text-muted">
                          代码版本 {shortId(run.commit_sha)}
                        </div>
                      ) : null}
                    </div>
                    {['QUEUED', 'RUNNING'].includes(String(run.status)) ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void onCancel()}
                        className="rounded-md border border-danger px-3 py-2 text-sm text-danger disabled:opacity-50"
                      >
                        {busy ? '取消中…' : '取消这次运行'}
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className="rounded-lg border border-border bg-surface p-4">
                  <h3 className="mb-3 text-sm font-semibold">用例进度</h3>
                  <ul className="space-y-2">
                    {caseRuns.map((cr) => (
                      <li
                        key={cr.id}
                        className="rounded-md border border-border px-3 py-2 text-sm"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-medium">{cr.case?.name || '未知用例'}</div>
                          <TestStatusBadge status={cr.status} />
                        </div>
                        {cr.error_message ? (
                          <div className="mt-1 text-xs text-danger">
                            {friendlyApiError(cr.error_message)}
                          </div>
                        ) : null}
                        {Array.isArray(cr.result?.assertions) && cr.result.assertions.length ? (
                          <ul className="mt-2 space-y-1 text-xs text-text-muted">
                            {cr.result.assertions.map((a, idx) => {
                              const item = a as { name?: string; passed?: boolean }
                              return (
                                <li key={idx}>
                                  {formatAssertionName(item.name)}：
                                  {item.passed ? '通过' : '未通过'}
                                </li>
                              )
                            })}
                          </ul>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-lg border border-border bg-surface p-4">
                  <h3 className="mb-3 text-sm font-semibold">运行日志</h3>
                  <TestLogViewer logs={logs} />
                </div>

                <div className="rounded-lg border border-border bg-surface p-4">
                  <h3 className="mb-3 text-sm font-semibold">测试证据</h3>
                  {!evidence.length ? (
                    <div className="text-sm text-text-muted">这次运行还没有保存证据</div>
                  ) : (
                    <ul className="space-y-2 text-sm">
                      {evidence.map((item) => (
                        <li key={item.id} className="rounded-md border border-border px-3 py-2">
                          <div className="font-medium">
                            {formatEvidenceType(item.evidence_type)}
                          </div>
                          <div className="mt-1 break-all text-xs text-text-muted">
                            {item.storage_path
                              ? `文件位置：${item.storage_path}`
                              : '无本地文件路径'}
                          </div>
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
