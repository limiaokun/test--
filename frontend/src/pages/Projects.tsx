import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createProject,
  fetchMe,
  fetchProjectDetail,
  fetchProjects,
  updateProject,
} from '../lib/platformApi'
import type { BoundRepository, PlatformMe, PlatformProject } from '../types/platform'

export function ProjectsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detailRepos, setDetailRepos] = useState<BoundRepository[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (!profile.authenticated) {
        setProjects([])
        setSelectedId(null)
        setDetailRepos([])
        return
      }
      const list = await fetchProjects()
      setProjects(list)
      const nextId = selectedId && list.some((p) => p.id === selectedId) ? selectedId : list[0]?.id ?? null
      setSelectedId(nextId)
      if (nextId != null) {
        const detail = await fetchProjectDetail(nextId)
        setDetailRepos(detail.repositories)
      } else {
        setDetailRepos([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [selectedId])

  useEffect(() => {
    void reload()
    // initial load only; selection changes handled below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const openProject = async (projectId: number) => {
    setSelectedId(projectId)
    setBusy('加载项目…')
    setError(null)
    try {
      const detail = await fetchProjectDetail(projectId)
      setDetailRepos(detail.repositories)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onCreate = async (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    setBusy('创建项目…')
    setError(null)
    try {
      const project = await createProject({
        name: name.trim(),
        description: description.trim() || undefined,
      })
      setName('')
      setDescription('')
      await reload()
      await openProject(project.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onArchive = async (project: PlatformProject) => {
    setBusy(project.archived ? '恢复中…' : '归档中…')
    setError(null)
    try {
      await updateProject(project.id, { archived: !project.archived })
      await reload()
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const selected = projects.find((p) => p.id === selectedId) ?? null

  return (
    <>
      <Header
        title="项目"
        subtitle="Workspace 下的 Project（仓库挂到项目）"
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
            <EmptyState title="需要登录" detail="登录后可管理 Project。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载项目…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
            <section className="space-y-4">
              <form
                onSubmit={(e) => void onCreate(e)}
                className="space-y-3 rounded-lg border border-border bg-surface p-4"
              >
                <div className="text-sm font-medium">新建项目</div>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="项目名称"
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="描述（可选）"
                  rows={2}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                />
                <button
                  type="submit"
                  className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                  disabled={!name.trim() || !!busy}
                >
                  创建
                </button>
              </form>

              <div className="rounded-lg border border-border bg-surface">
                <div className="border-b border-border px-4 py-3 text-sm font-medium">
                  项目列表
                </div>
                {projects.length === 0 ? (
                  <div className="p-4 text-sm text-text-muted">暂无项目</div>
                ) : (
                  <ul className="divide-y divide-border">
                    {projects.map((project) => (
                      <li key={project.id}>
                        <button
                          type="button"
                          onClick={() => void openProject(project.id)}
                          className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                            selectedId === project.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <span className="font-medium">{project.name}</span>
                          <span className="text-xs text-text-muted">{project.slug}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              {!selected ? (
                <EmptyState title="选择一个项目" detail="左侧创建或点选项目查看详情。" />
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.name}</h2>
                      <p className="mt-1 text-sm text-text-muted">
                        slug={selected.slug} · workspace #{selected.workspace_id}
                      </p>
                      {selected.description ? (
                        <p className="mt-2 text-sm text-text-muted">{selected.description}</p>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      onClick={() => void onArchive(selected)}
                      className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover"
                    >
                      {selected.archived ? '取消归档' : '归档'}
                    </button>
                  </div>

                  <div>
                    <div className="mb-2 flex items-center justify-between">
                      <h3 className="text-sm font-medium">绑定仓库</h3>
                      <Link to="/repositories" className="text-xs text-accent underline">
                        去仓库页绑定
                      </Link>
                    </div>
                    {detailRepos.length === 0 ? (
                      <p className="text-sm text-text-muted">此项目还没有仓库。</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {detailRepos.map((repo) => (
                          <li
                            key={repo.full_name}
                            className="flex items-center justify-between px-3 py-2 text-sm"
                          >
                            <span>{repo.full_name}</span>
                            <span className="text-xs text-text-muted">
                              {repo.enabled ? '已启用' : '已停用'}
                            </span>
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
