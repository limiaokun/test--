import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createPlan,
  fetchMe,
  fetchPlanDetail,
  fetchPlans,
  fetchProjects,
  fetchRequirements,
} from '../lib/platformApi'
import type {
  DevelopmentPlan,
  PlanTask,
  PlatformDecision,
  PlatformMe,
  PlatformProject,
  PlatformRequirement,
} from '../types/platform'

export function PlansPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [requirements, setRequirements] = useState<PlatformRequirement[]>([])
  const [plans, setPlans] = useState<DevelopmentPlan[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detailTasks, setDetailTasks] = useState<PlanTask[]>([])
  const [detailDecisions, setDetailDecisions] = useState<PlatformDecision[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const [projectId, setProjectId] = useState<number | ''>('')
  const [requirementId, setRequirementId] = useState('')
  const [title, setTitle] = useState('')
  const [goal, setGoal] = useState('')
  const [scope, setScope] = useState('')
  const [techApproach, setTechApproach] = useState('')
  const [taskTitle, setTaskTitle] = useState('')
  const [taskAcceptance, setTaskAcceptance] = useState('')
  const [taskPaths, setTaskPaths] = useState('')

  const projectNameById = useMemo(() => {
    const map = new Map<number, string>()
    for (const p of projects) map.set(p.id, p.name)
    return map
  }, [projects])

  const requirementsForProject = useMemo(() => {
    if (projectId === '') return requirements
    return requirements.filter((r) => r.project_id === projectId)
  }, [requirements, projectId])

  const selected = plans.find((p) => p.id === selectedId) ?? null

  const openPlan = useCallback(async (planId: string) => {
    setSelectedId(planId)
    setBusy('加载计划…')
    setError(null)
    try {
      const detail = await fetchPlanDetail(planId)
      setDetailTasks(detail.tasks)
      setDetailDecisions(detail.decisions)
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
        setProjects([])
        setRequirements([])
        setPlans([])
        return
      }
      const [projectList, reqList, planList] = await Promise.all([
        fetchProjects(),
        fetchRequirements(),
        fetchPlans(),
      ])
      setProjects(projectList)
      setRequirements(reqList)
      setPlans(planList)
      if (projectId === '' && projectList[0]) setProjectId(projectList[0].id)
      const nextId =
        selectedId && planList.some((p) => p.id === selectedId)
          ? selectedId
          : planList[0]?.id ?? null
      if (nextId) await openPlan(nextId)
      else {
        setSelectedId(null)
        setDetailTasks([])
        setDetailDecisions([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openPlan, projectId, selectedId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onCreate = async (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim() || projectId === '') return
    setBusy('创建计划…')
    setError(null)
    try {
      const tasks = taskTitle.trim()
        ? [
            {
              title: taskTitle.trim(),
              acceptance: taskAcceptance.trim() || undefined,
              affected_paths: taskPaths
                .split(/[\n,]/)
                .map((p) => p.trim())
                .filter(Boolean),
            },
          ]
        : []
      const created = await createPlan({
        project_id: projectId,
        title: title.trim(),
        goal: goal.trim() || undefined,
        scope: scope.trim() || undefined,
        tech_approach: techApproach.trim() || undefined,
        requirement_id: requirementId || undefined,
        tasks,
      })
      setTitle('')
      setGoal('')
      setScope('')
      setTechApproach('')
      setTaskTitle('')
      setTaskAcceptance('')
      setTaskPaths('')
      await reload()
      await openPlan(created.plan.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="计划"
        subtitle="Planning Engine（风险策略自动裁决）"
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
            <EmptyState title="需要登录" detail="登录后可创建开发计划。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载计划…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
            <section className="space-y-4">
              <form
                onSubmit={(e) => void onCreate(e)}
                className="space-y-3 rounded-lg border border-border bg-surface p-4"
              >
                <div className="text-sm font-medium">新建计划</div>
                <select
                  value={projectId === '' ? '' : String(projectId)}
                  onChange={(e) => {
                    setProjectId(e.target.value ? Number(e.target.value) : '')
                    setRequirementId('')
                  }}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <select
                  value={requirementId}
                  onChange={(e) => setRequirementId(e.target.value)}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  <option value="">不关联需求</option>
                  {requirementsForProject.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.title}
                    </option>
                  ))}
                </select>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="计划标题"
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  placeholder="目标"
                  rows={2}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={scope}
                  onChange={(e) => setScope(e.target.value)}
                  placeholder="范围"
                  rows={2}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={techApproach}
                  onChange={(e) => setTechApproach(e.target.value)}
                  placeholder="技术方案"
                  rows={2}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <div className="border-t border-border pt-3 text-xs font-medium text-text-muted">
                  首个任务（可选，影响风险判定）
                </div>
                <input
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  placeholder="任务标题"
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <input
                  value={taskAcceptance}
                  onChange={(e) => setTaskAcceptance(e.target.value)}
                  placeholder="验收标准"
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={taskPaths}
                  onChange={(e) => setTaskPaths(e.target.value)}
                  placeholder="影响路径（逗号或换行，如 auth/login.py）"
                  rows={2}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <button
                  type="submit"
                  disabled={!title.trim() || projectId === '' || !!busy}
                  className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                >
                  创建并评估风险
                </button>
              </form>

              <div className="rounded-lg border border-border bg-surface">
                <div className="border-b border-border px-4 py-3 text-sm font-medium">
                  计划列表
                </div>
                {plans.length === 0 ? (
                  <div className="p-4 text-sm text-text-muted">暂无计划</div>
                ) : (
                  <ul className="divide-y divide-border">
                    {plans.map((plan) => (
                      <li key={plan.id}>
                        <button
                          type="button"
                          onClick={() => void openPlan(plan.id)}
                          className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                            selectedId === plan.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <span className="font-medium">{plan.title}</span>
                          <span className="text-xs text-text-muted">
                            {plan.status} · {plan.risk_level} · {plan.policy_decision}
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
                <EmptyState title="选择一个计划" detail="左侧创建或点选计划查看详情。" />
              ) : (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold">{selected.title}</h2>
                    <p className="mt-1 text-sm text-text-muted">
                      {selected.id} · v{selected.version_no} ·{' '}
                      {projectNameById.get(selected.project_id) ||
                        `#${selected.project_id}`}
                    </p>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2 text-sm">
                    <div>
                      <div className="text-text-muted">状态</div>
                      <div className="mt-1">{selected.status}</div>
                    </div>
                    <div>
                      <div className="text-text-muted">风险 / 策略</div>
                      <div className="mt-1">
                        {selected.risk_level} → {selected.policy_decision}
                      </div>
                    </div>
                  </div>

                  {selected.risk_reason ? (
                    <p className="rounded-md border border-border bg-bg px-3 py-2 text-sm text-text-muted">
                      {selected.risk_reason}
                    </p>
                  ) : null}

                  {selected.goal ? (
                    <div>
                      <div className="mb-1 text-sm font-medium">目标</div>
                      <p className="text-sm text-text-muted whitespace-pre-wrap">
                        {selected.goal}
                      </p>
                    </div>
                  ) : null}

                  <div>
                    <div className="mb-2 flex items-center justify-between">
                      <h3 className="text-sm font-medium">任务拆分</h3>
                      <Link to="/decisions" className="text-xs text-accent underline">
                        去审批中心
                      </Link>
                    </div>
                    {detailTasks.length === 0 ? (
                      <p className="text-sm text-text-muted">无任务</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {detailTasks.map((task) => (
                          <li key={task.id} className="px-3 py-2 text-sm">
                            <div className="font-medium">{task.title}</div>
                            {task.acceptance ? (
                              <div className="mt-1 text-xs text-text-muted">
                                验收：{task.acceptance}
                              </div>
                            ) : null}
                            {task.affected_paths.length > 0 ? (
                              <div className="mt-1 font-mono text-xs text-text-muted">
                                {task.affected_paths.join(', ')}
                              </div>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">相关决策</div>
                    {detailDecisions.length === 0 ? (
                      <p className="text-sm text-text-muted">无审批记录</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {detailDecisions.map((d) => (
                          <li
                            key={d.id}
                            className="flex items-center justify-between px-3 py-2 text-sm"
                          >
                            <span>
                              {d.status} · {d.risk_level}
                            </span>
                            <span className="text-xs text-text-muted">{d.updated_at}</span>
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
