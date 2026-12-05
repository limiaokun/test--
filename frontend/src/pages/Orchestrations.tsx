import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createOrchestration,
  fetchMe,
  fetchOrchestrationDetail,
  fetchOrchestrations,
  fetchPlans,
  orchestrationAction,
} from '../lib/platformApi'
import type {
  AgentExecution,
  DevelopmentPlan,
  OrchestrationAssignment,
  OrchestrationEvent,
  OrchestrationRun,
  PlatformMe,
} from '../types/platform'

export function OrchestrationsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [plans, setPlans] = useState<DevelopmentPlan[]>([])
  const [runs, setRuns] = useState<OrchestrationRun[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [assignments, setAssignments] = useState<OrchestrationAssignment[]>([])
  const [events, setEvents] = useState<OrchestrationEvent[]>([])
  const [executions, setExecutions] = useState<AgentExecution[]>([])
  const [planId, setPlanId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const executablePlans = useMemo(
    () => plans.filter((p) => p.status === 'READY' || p.status === 'APPROVED'),
    [plans],
  )
  const selected = runs.find((r) => r.id === selectedId) ?? null

  const openRun = useCallback(async (runId: string) => {
    setSelectedId(runId)
    setBusy('加载编排…')
    setError(null)
    try {
      const detail = await fetchOrchestrationDetail(runId)
      setAssignments(detail.assignments)
      setEvents(detail.events)
      setExecutions(detail.executions)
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
        setPlans([])
        setRuns([])
        return
      }
      const [planList, runList] = await Promise.all([fetchPlans(), fetchOrchestrations()])
      setPlans(planList)
      setRuns(runList)
      if (!planId && planList.find((p) => p.status === 'READY' || p.status === 'APPROVED')) {
        const first = planList.find((p) => p.status === 'READY' || p.status === 'APPROVED')
        if (first) setPlanId(first.id)
      }
      const nextId =
        selectedId && runList.some((r) => r.id === selectedId)
          ? selectedId
          : runList[0]?.id ?? null
      if (nextId) await openRun(nextId)
      else {
        setSelectedId(null)
        setAssignments([])
        setEvents([])
        setExecutions([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openRun, planId, selectedId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onCreate = async () => {
    if (!planId) return
    setBusy('创建编排…')
    setError(null)
    try {
      const created = await createOrchestration({ plan_id: planId })
      await reload()
      await openRun(created.orchestration.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onAction = async (
    action: 'start' | 'pause' | 'resume' | 'cancel' | 'complete' | 'replan',
  ) => {
    if (!selected) return
    setBusy(`${action}…`)
    setError(null)
    try {
      await orchestrationAction(selected.id, action)
      await openRun(selected.id)
      const list = await fetchOrchestrations()
      setRuns(list)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="编排"
        subtitle="Orchestrator（Team Plan / 依赖 / 启停）"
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
          <div className="space-y-3">
            <EmptyState title="需要登录" detail="登录后可从已批准计划创建编排。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载编排…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
            <section className="space-y-4">
              <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
                <div className="text-sm font-medium">从计划创建编排</div>
                <select
                  value={planId}
                  onChange={(e) => setPlanId(e.target.value)}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  {executablePlans.length === 0 ? (
                    <option value="">无 READY/APPROVED 计划</option>
                  ) : (
                    executablePlans.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title} ({p.status}/{p.risk_level})
                      </option>
                    ))
                  )}
                </select>
                <button
                  type="button"
                  onClick={() => void onCreate()}
                  disabled={!planId || !!busy}
                  className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                >
                  生成 Team Plan
                </button>
                <p className="text-xs text-text-muted">
                  仅 READY / APPROVED 计划可编排；高风险需先在审批中心通过。
                </p>
              </div>

              <div className="rounded-lg border border-border bg-surface">
                <div className="border-b border-border px-4 py-3 text-sm font-medium">
                  编排列表
                </div>
                {runs.length === 0 ? (
                  <div className="p-4 text-sm text-text-muted">暂无编排</div>
                ) : (
                  <ul className="divide-y divide-border">
                    {runs.map((run) => (
                      <li key={run.id}>
                        <button
                          type="button"
                          onClick={() => void openRun(run.id)}
                          className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                            selectedId === run.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <span className="font-medium">{run.status}</span>
                          <span className="text-xs text-text-muted">
                            {run.trace_id} · replan {run.replan_count}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              {!selected ? (
                <EmptyState title="选择一次编排" detail="左侧创建或点选后查看团队与时间线。" />
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.status}</h2>
                      <p className="mt-1 text-sm text-text-muted">
                        {selected.id} · plan {selected.plan_id}
                      </p>
                      <p className="mt-1 font-mono text-xs text-text-muted">
                        trace={selected.trace_id}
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
                        onClick={() => void onAction('replan')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        重规划
                      </button>
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onAction('complete')}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        完成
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

                  <div className="grid gap-3 sm:grid-cols-3 text-sm">
                    <div>
                      <div className="text-text-muted">限制</div>
                      <div className="mt-1">
                        agents≤{selected.max_agents} · conc≤{selected.max_concurrency} ·
                        replan≤{selected.max_replans}
                      </div>
                    </div>
                    <div>
                      <div className="text-text-muted">开始</div>
                      <div className="mt-1">{selected.started_at || '—'}</div>
                    </div>
                    <div>
                      <div className="text-text-muted">结束</div>
                      <div className="mt-1">{selected.finished_at || '—'}</div>
                    </div>
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">Team Assignments</div>
                    {assignments.length === 0 ? (
                      <p className="text-sm text-text-muted">无分配</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {assignments.map((a) => {
                          const latest = executions.find((e) => e.assignment_id === a.id)
                          return (
                            <li key={a.id} className="px-3 py-2 text-sm">
                              <div className="font-medium">
                                g{a.parallel_group} · {a.role} · {a.status}
                              </div>
                              <div className="mt-1 font-mono text-xs text-text-muted">
                                instance={a.agent_instance_id || '—'} task=
                                {a.plan_task_id || '—'}
                              </div>
                              {latest ? (
                                <div className="mt-1 text-xs text-text-muted">
                                  执行 {latest.status}
                                  {latest.mode ? ` · ${latest.mode}` : ''}
                                  {latest.platform_task_id
                                    ? ` · task ${latest.platform_task_id.slice(0, 8)}…`
                                    : ''}
                                </div>
                              ) : null}
                            </li>
                          )
                        })}
                      </ul>
                    )}
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">Runtime Executions</div>
                    {executions.length === 0 ? (
                      <p className="text-sm text-text-muted">
                        启动编排后会经 Runtime Adapter 入队（需已绑定仓库）。
                      </p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {executions.map((ex) => (
                          <li key={ex.id} className="px-3 py-2 text-sm">
                            <div className="font-medium">
                              {ex.status} · {ex.mode || '—'} · {ex.adapter}
                            </div>
                            <div className="mt-1 font-mono text-xs text-text-muted">
                              {ex.repository || '—'} · {ex.id}
                            </div>
                            {ex.platform_task_id ? (
                              <div className="mt-1 text-xs text-text-muted">
                                platform_task={ex.platform_task_id}
                              </div>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">决策时间线</div>
                    {events.length === 0 ? (
                      <p className="text-sm text-text-muted">无事件</p>
                    ) : (
                      <ul className="space-y-2">
                        {events.map((e) => (
                          <li
                            key={e.id}
                            className="rounded-md border border-border bg-bg px-3 py-2 text-sm"
                          >
                            <div className="font-medium">{e.event_type}</div>
                            <div className="text-xs text-text-muted">{e.created_at}</div>
                            {e.message ? (
                              <div className="mt-1 text-text-muted">{e.message}</div>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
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
