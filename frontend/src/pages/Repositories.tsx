import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  bindRepository,
  fetchAvailableRepos,
  fetchBoundRepos,
  fetchMe,
  fetchProjects,
  setRepositoryEnabled,
  unbindRepository,
} from '../lib/platformApi'
import type {
  AvailableRepository,
  BoundRepository,
  PlatformMe,
  PlatformProject,
} from '../types/platform'

export function RepositoriesPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [bound, setBound] = useState<BoundRepository[]>([])
  const [available, setAvailable] = useState<AvailableRepository[]>([])
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [bindProjectId, setBindProjectId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const projectNameById = useMemo(() => {
    const map = new Map<number, string>()
    for (const p of projects) map.set(p.id, p.name)
    return map
  }, [projects])

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (profile.authenticated) {
        const [boundRepos, availableRepos, projectList] = await Promise.all([
          fetchBoundRepos(),
          fetchAvailableRepos().catch(() => [] as AvailableRepository[]),
          fetchProjects().catch(() => [] as PlatformProject[]),
        ])
        setBound(boundRepos)
        setAvailable(availableRepos.filter((item) => item.full_name && item.installation_id))
        setProjects(projectList)
        setBindProjectId((prev) => {
          if (prev != null && projectList.some((p) => p.id === prev)) return prev
          return projectList[0]?.id ?? null
        })
      } else {
        setBound([])
        setAvailable([])
        setProjects([])
        setBindProjectId(null)
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void reload()
  }, [reload])

  const fleetRepos = data?.fleet?.repositories ?? []

  return (
    <>
      <Header
        title="仓库"
        subtitle="绑定 GitHub App 仓库到 Project / Fleet 只读概况"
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
          <EmptyState title="尚未登录平台" detail="登录并完成引导后可在此绑定仓库。" />
        ) : null}
        {!me?.authenticated ? (
          <Link to="/login" className="mt-3 inline-block text-sm text-primary hover:underline">
            去登录
          </Link>
        ) : null}

        {loading ? <LoadingState /> : null}

        {me?.authenticated ? (
          <>
            <section className="mb-8 rounded-lg border border-border bg-surface p-4">
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className="font-semibold">已绑定仓库</h2>
                <Link to="/projects" className="text-sm text-primary hover:underline">
                  管理项目
                </Link>
              </div>
              {bound.length === 0 ? (
                <EmptyState title="还没有绑定仓库" detail="从下方可用列表绑定，或打开引导页。" />
              ) : (
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-text-muted">
                    <tr>
                      <th className="py-2 font-medium">仓库</th>
                      <th className="py-2 font-medium">项目</th>
                      <th className="py-2 font-medium">可见性</th>
                      <th className="py-2 font-medium">状态</th>
                      <th className="py-2 font-medium">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bound.map((repo) => (
                      <tr key={repo.full_name} className="border-t border-border">
                        <td className="py-3">{repo.full_name}</td>
                        <td className="py-3 text-text-muted">
                          {repo.project_id != null
                            ? projectNameById.get(repo.project_id) || `#${repo.project_id}`
                            : '—'}
                        </td>
                        <td className="py-3">{repo.private ? '私有' : '公开'}</td>
                        <td className={`py-3 ${repo.enabled ? 'text-success' : 'text-danger'}`}>
                          {repo.enabled ? '已启用' : '已停用'}
                        </td>
                        <td className="py-3">
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              className="h-8 rounded border border-border px-2 text-xs"
                              onClick={() => {
                                setBusy('更新中…')
                                void setRepositoryEnabled(repo.full_name, !repo.enabled)
                                  .then(reload)
                                  .catch((err) => setError(String(err)))
                                  .finally(() => setBusy(null))
                              }}
                            >
                              {repo.enabled ? '停用' : '启用'}
                            </button>
                            <button
                              type="button"
                              className="h-8 rounded border border-border px-2 text-xs text-danger"
                              onClick={() => {
                                setBusy('解绑中…')
                                void unbindRepository(repo.full_name)
                                  .then(reload)
                                  .catch((err) => setError(String(err)))
                                  .finally(() => setBusy(null))
                              }}
                            >
                              解绑
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            <section className="mb-8 rounded-lg border border-border bg-surface p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <h2 className="font-semibold">可绑定仓库（来自 Installation）</h2>
                <label className="flex items-center gap-2 text-sm text-text-muted">
                  绑定到项目
                  <select
                    className="rounded-md border border-border bg-bg px-2 py-1.5 text-sm text-text"
                    value={bindProjectId ?? ''}
                    onChange={(e) =>
                      setBindProjectId(e.target.value ? Number(e.target.value) : null)
                    }
                  >
                    {projects.length === 0 ? <option value="">无项目</option> : null}
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {available.length === 0 ? (
                <EmptyState
                  title="暂无可用仓库"
                  detail="请先安装 GitHub App，并配置 ISSUE_FIX_BOT_APP_ID / PRIVATE_KEY。"
                />
              ) : (
                <ul className="space-y-2 text-sm">
                  {available.map((item) => {
                    const already = bound.some((b) => b.full_name === item.full_name)
                    return (
                      <li
                        key={`${item.installation_id}-${item.full_name}`}
                        className="flex items-center justify-between gap-3 rounded border border-border px-3 py-2"
                      >
                        <div>
                          <div className="font-medium">{item.full_name}</div>
                          <div className="text-xs text-text-muted">
                            {item.private ? '私有' : '公开'} · installation {item.installation_id}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={already || bindProjectId == null}
                          className="h-8 rounded border border-border px-2 text-xs disabled:opacity-40"
                          onClick={() => {
                            setBusy('绑定中…')
                            void bindRepository({
                              full_name: item.full_name!,
                              installation_id: item.installation_id!,
                              private: item.private,
                              default_branch: item.default_branch,
                              project_id: bindProjectId,
                            })
                              .then(reload)
                              .catch((err) => setError(String(err)))
                              .finally(() => setBusy(null))
                          }}
                        >
                          {already ? '已绑定' : '绑定'}
                        </button>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>
          </>
        ) : null}

        <section className="rounded-lg border border-dashed border-border bg-surface/50 p-4">
          <h2 className="mb-2 font-semibold">Fleet 只读概况</h2>
          <p className="mb-3 text-sm text-text-muted">
            来自 /api/status 的 App installation 成本快照，不代替绑仓。
          </p>
          {data?.fleet_error ? <ErrorState title="Fleet 不可用" detail={data.fleet_error} /> : null}
          {!data?.fleet_error && fleetRepos.length === 0 ? (
            <EmptyState title="无 Fleet 仓库行" />
          ) : null}
          {fleetRepos.length > 0 ? (
            <ul className="space-y-1 text-sm text-text-muted">
              {fleetRepos.map((row) => (
                <li key={row.repository}>
                  {row.repository} · {row.enabled ? '启用' : '停用'}
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      </PageContainer>
    </>
  )
}
