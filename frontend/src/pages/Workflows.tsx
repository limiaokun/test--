import { useCallback, useEffect, useState } from 'react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createWorkflowFromOrchestration,
  fetchMe,
  fetchOrchestrations,
  fetchWorkflowDetail,
  fetchWorkflows,
  workflowAction,
} from '../lib/platformApi'
import type {
  OrchestrationRun,
  PlatformMe,
  WorkflowRun,
  WorkflowStep,
} from '../types/platform'

export function WorkflowsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [runs, setRuns] = useState<WorkflowRun[]>([])
  const [orchs, setOrchs] = useState<OrchestrationRun[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [steps, setSteps] = useState<WorkflowStep[]>([])
  const [orchId, setOrchId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const selected = runs.find((r) => r.id === selectedId) ?? null

  const openRun = useCallback(async (runId: string) => {
    setSelectedId(runId)
    setBusy('加载工作流…')
    setError(null)
    try {
      const detail = await fetchWorkflowDetail(runId)
      setSteps(detail.steps)
      setRuns((prev) =>
        prev.map((item) => (item.id === detail.workflow.id ? detail.workflow : item)),
      )
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }, [])

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (!profile.authenticated) {
        setRuns([])
        setOrchs([])
        return
      }
      const [list, orchList] = await Promise.all([fetchWorkflows(), fetchOrchestrations()])
      setRuns(list)
      setOrchs(orchList)
      if (!orchId && orchList[0]) setOrchId(orchList[0].id)
      const nextId =
        selectedId && list.some((r) => r.id === selectedId)
          ? selectedId
          : list[0]?.id ?? null
      if (nextId) await openRun(nextId)
      else {
        setSelectedId(null)
        setSteps([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openRun, orchId, selectedId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onCreate = async () => {
    if (!orchId) return
    setBusy('从编排生成工作流…')
    setError(null)
    try {
      const created = await createWorkflowFromOrchestration({
        orchestration_run_id: orchId,
      })
      setRuns((prev) => [created.workflow, ...prev])
      await openRun(created.workflow.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onAction = async (
    action: 'start' | 'pause' | 'resume' | 'cancel' | 'advance',
  ) => {
    if (!selected) return
    setBusy(`${action}…`)
    setError(null)
    try {
      const result = await workflowAction(selected.id, action)
      setRuns((prev) =>
        prev.map((item) => (item.id === result.workflow.id ? result.workflow : item)),
      )
      setSteps(result.steps)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="工作流"
        subtitle="从编排生成可持久化 Workflow，支持启动 / 暂停 / 推进步骤"
        generatedAt={data?.generated_at}
        operator={data?.operator}
        stale={stale}
        onRefresh={() => {
          void refresh()
          void reload()
        }}
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="加载失败" detail={error} />
          </div>
        ) : null}
        {busy ? <p className="mb-3 text-sm text-text-muted">{busy}</p> : null}
        {!me?.authenticated ? (
          <EmptyState title="需要登录" detail="登录后可管理 Workflow。" />
        ) : loading ? (
          <LoadingState label="加载工作流…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
            <section className="rounded-lg border border-border bg-surface p-4">
              <div className="mb-3 text-sm font-medium">从编排生成</div>
              <select
                className="mb-2 w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                value={orchId}
                onChange={(e) => setOrchId(e.target.value)}
              >
                <option value="">选择 Orchestration…</option>
                {orchs.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.status} · {o.id}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!!busy || !orchId}
                onClick={() => void onCreate()}
                className="mb-4 w-full rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
              >
                生成 Workflow
              </button>
              <div className="mb-2 text-sm font-medium">运行列表</div>
              {runs.length === 0 ? (
                <p className="text-sm text-text-muted">还没有 Workflow。</p>
              ) : (
                <ul className="divide-y divide-border rounded-md border border-border">
                  {runs.map((r) => (
                    <li key={r.id}>
                      <button
                        type="button"
                        onClick={() => void openRun(r.id)}
                        className={`block w-full px-3 py-2 text-left text-sm hover:bg-surface-hover ${
                          selectedId === r.id ? 'bg-surface-hover' : ''
                        }`}
                      >
                        <div className="font-medium">{r.status}</div>
                        <div className="mt-0.5 font-mono text-xs text-text-muted">
                          {r.id}
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              {!selected ? (
                <EmptyState title="选择一个 Workflow" detail="查看步骤并控制执行。" />
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.status}</h2>
                      <p className="mt-1 text-sm text-text-muted">{selected.id}</p>
                      <p className="mt-1 text-xs text-text-muted">
                        orch={selected.orchestration_run_id || '—'}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('start')}
                        className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                      >
                        启动
                      </button>
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('advance')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        推进一步
                      </button>
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('pause')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        暂停
                      </button>
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('resume')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        恢复
                      </button>
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('cancel')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm text-text-muted hover:bg-surface-hover disabled:opacity-50"
                      >
                        取消
                      </button>
                    </div>
                  </div>
                  {busy ? <p className="text-sm text-text-muted">{busy}</p> : null}
                  <div>
                    <div className="mb-2 text-sm font-medium">Steps</div>
                    <ul className="divide-y divide-border rounded-md border border-border">
                      {steps.map((s) => (
                        <li key={s.id} className="px-3 py-2 text-sm">
                          <div className="font-medium">
                            {s.sort_order + 1}. {s.status} · {s.kind} · {s.node_id}
                          </div>
                          <div className="mt-1 font-mono text-xs text-text-muted">
                            {s.assignment_id || s.agent_instance_id || s.id}
                          </div>
                          {s.error ? (
                            <div className="mt-1 text-xs text-red-600">{s.error}</div>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </section>
          </div>
        )}
      </PageContainer>
    </>
  )
}
