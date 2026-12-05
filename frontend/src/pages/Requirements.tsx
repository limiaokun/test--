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
  createRequirement,
  fetchMe,
  fetchProjects,
  fetchRequirements,
  updateRequirement,
} from '../lib/platformApi'
import type {
  PlatformMe,
  PlatformProject,
  PlatformRequirement,
  RequirementPriority,
  RequirementStatus,
  RequirementType,
} from '../types/platform'

const REQ_TYPES: RequirementType[] = ['Feature', 'Bug', 'Chore', 'Docs', 'Refactor', 'Other']
const PRIORITIES: RequirementPriority[] = ['low', 'medium', 'high', 'critical']
const STATUSES: RequirementStatus[] = [
  'NEW',
  'TRIAGED',
  'PLANNED',
  'IN_PROGRESS',
  'DONE',
  'CANCELLED',
]

export function RequirementsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [requirements, setRequirements] = useState<PlatformRequirement[]>([])
  const [filterProjectId, setFilterProjectId] = useState<number | 'all'>('all')
  const [filterStatus, setFilterStatus] = useState<string>('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [projectId, setProjectId] = useState<number | ''>('')
  const [reqType, setReqType] = useState<RequirementType>('Feature')
  const [priority, setPriority] = useState<RequirementPriority>('medium')

  const projectNameById = useMemo(() => {
    const map = new Map<number, string>()
    for (const p of projects) map.set(p.id, p.name)
    return map
  }, [projects])

  const selected = requirements.find((r) => r.id === selectedId) ?? null

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (!profile.authenticated) {
        setProjects([])
        setRequirements([])
        setSelectedId(null)
        return
      }
      const projectList = await fetchProjects()
      setProjects(projectList)
      if (projectId === '' && projectList[0]) {
        setProjectId(projectList[0].id)
      }
      const list = await fetchRequirements({
        project_id: filterProjectId === 'all' ? undefined : filterProjectId,
        status: filterStatus === 'all' ? undefined : filterStatus,
      })
      setRequirements(list)
      setSelectedId((prev) => (prev && list.some((r) => r.id === prev) ? prev : list[0]?.id ?? null))
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [filterProjectId, filterStatus, projectId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filterProjectId, filterStatus])

  const onCreate = async (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim() || projectId === '') return
    setBusy('创建需求…')
    setError(null)
    try {
      const created = await createRequirement({
        title: title.trim(),
        project_id: projectId,
        description: description.trim() || undefined,
        req_type: reqType,
        priority,
      })
      setTitle('')
      setDescription('')
      await reload()
      setSelectedId(created.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onStatusChange = async (status: RequirementStatus) => {
    if (!selected) return
    setBusy('更新状态…')
    setError(null)
    try {
      await updateRequirement(selected.id, { status })
      await reload()
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="需求"
        subtitle="Requirement Center（项目下的需求条目）"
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
            <EmptyState title="需要登录" detail="登录后可管理需求。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载需求…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
            <section className="space-y-4">
              <form
                onSubmit={(e) => void onCreate(e)}
                className="space-y-3 rounded-lg border border-border bg-surface p-4"
              >
                <div className="text-sm font-medium">新建需求</div>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="需求标题"
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="描述（可选）"
                  rows={3}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <select
                  value={projectId === '' ? '' : String(projectId)}
                  onChange={(e) =>
                    setProjectId(e.target.value ? Number(e.target.value) : '')
                  }
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  {projects.length === 0 ? (
                    <option value="">暂无项目</option>
                  ) : (
                    projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))
                  )}
                </select>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={reqType}
                    onChange={(e) => setReqType(e.target.value as RequirementType)}
                    className="rounded-md border border-border bg-bg px-3 py-2 text-sm"
                  >
                    {REQ_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as RequirementPriority)}
                    className="rounded-md border border-border bg-bg px-3 py-2 text-sm"
                  >
                    {PRIORITIES.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                  disabled={!title.trim() || projectId === '' || !!busy}
                >
                  创建
                </button>
              </form>

              <div className="rounded-lg border border-border bg-surface">
                <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
                  <span className="text-sm font-medium">需求列表</span>
                  <select
                    value={filterProjectId === 'all' ? 'all' : String(filterProjectId)}
                    onChange={(e) =>
                      setFilterProjectId(
                        e.target.value === 'all' ? 'all' : Number(e.target.value),
                      )
                    }
                    className="ml-auto rounded-md border border-border bg-bg px-2 py-1 text-xs"
                  >
                    <option value="all">全部项目</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={filterStatus}
                    onChange={(e) => setFilterStatus(e.target.value)}
                    className="rounded-md border border-border bg-bg px-2 py-1 text-xs"
                  >
                    <option value="all">全部状态</option>
                    {STATUSES.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </div>
                {requirements.length === 0 ? (
                  <div className="p-4 text-sm text-text-muted">暂无需求</div>
                ) : (
                  <ul className="divide-y divide-border">
                    {requirements.map((req) => (
                      <li key={req.id}>
                        <button
                          type="button"
                          onClick={() => setSelectedId(req.id)}
                          className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                            selectedId === req.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <span className="font-medium">{req.title}</span>
                          <span className="text-xs text-text-muted">
                            {req.status} · {req.priority} ·{' '}
                            {projectNameById.get(req.project_id) || `#${req.project_id}`}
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
                <EmptyState title="选择一条需求" detail="左侧创建或点选需求查看详情。" />
              ) : (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold">{selected.title}</h2>
                    <p className="mt-1 text-sm text-text-muted">
                      {selected.id} · {selected.req_type} · {selected.source_type}
                    </p>
                    {selected.description ? (
                      <p className="mt-3 whitespace-pre-wrap text-sm text-text-muted">
                        {selected.description}
                      </p>
                    ) : (
                      <p className="mt-3 text-sm text-text-muted">无描述</p>
                    )}
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="text-sm">
                      <div className="text-text-muted">项目</div>
                      <div className="mt-1">
                        {projectNameById.get(selected.project_id) || `#${selected.project_id}`}
                      </div>
                    </div>
                    <div className="text-sm">
                      <div className="text-text-muted">优先级</div>
                      <div className="mt-1">{selected.priority}</div>
                    </div>
                    <div className="text-sm">
                      <div className="text-text-muted">仓库</div>
                      <div className="mt-1">{selected.repository || '—'}</div>
                    </div>
                    <div className="text-sm">
                      <div className="text-text-muted">更新时间</div>
                      <div className="mt-1">{selected.updated_at}</div>
                    </div>
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">状态</div>
                    <div className="flex flex-wrap gap-2">
                      {STATUSES.map((s) => (
                        <button
                          key={s}
                          type="button"
                          onClick={() => void onStatusChange(s)}
                          disabled={!!busy || selected.status === s}
                          className={`rounded-md border px-2.5 py-1 text-xs ${
                            selected.status === s
                              ? 'border-accent bg-accent/10 text-accent'
                              : 'border-border hover:bg-surface-hover'
                          } disabled:opacity-50`}
                        >
                          {s}
                        </button>
                      ))}
                    </div>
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
