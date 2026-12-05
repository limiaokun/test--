import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  confirmContextVersion,
  fetchBoundRepos,
  fetchContextDetail,
  fetchContexts,
  fetchMe,
  fetchProjects,
  scanContext,
  updateContextVersion,
} from '../lib/platformApi'
import type {
  BoundRepository,
  ContextPackage,
  ContextVersion,
  PlatformContext,
  PlatformMe,
  PlatformProject,
} from '../types/platform'

export function ContextPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [repos, setRepos] = useState<BoundRepository[]>([])
  const [contexts, setContexts] = useState<PlatformContext[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [currentVersion, setCurrentVersion] = useState<ContextVersion | null>(null)
  const [latestDraft, setLatestDraft] = useState<ContextVersion | null>(null)
  const [versions, setVersions] = useState<ContextVersion[]>([])
  const [packageText, setPackageText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const [scanProjectId, setScanProjectId] = useState<number | ''>('')
  const [scanRepository, setScanRepository] = useState('')

  const projectNameById = useMemo(() => {
    const map = new Map<number, string>()
    for (const p of projects) map.set(p.id, p.name)
    return map
  }, [projects])

  const reposForScan = useMemo(() => {
    if (scanProjectId === '') return repos
    return repos.filter((r) => r.project_id === scanProjectId)
  }, [repos, scanProjectId])

  const openContext = useCallback(async (contextId: string) => {
    setSelectedId(contextId)
    setBusy('加载上下文…')
    setError(null)
    try {
      const detail = await fetchContextDetail(contextId)
      setCurrentVersion(detail.current_version)
      setLatestDraft(detail.latest_draft)
      setVersions(detail.versions)
      const editable = detail.latest_draft || detail.current_version
      setPackageText(editable ? JSON.stringify(editable.package, null, 2) : '')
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
        setRepos([])
        setContexts([])
        setSelectedId(null)
        return
      }
      const [projectList, repoList, contextList] = await Promise.all([
        fetchProjects(),
        fetchBoundRepos(),
        fetchContexts(),
      ])
      setProjects(projectList)
      setRepos(repoList)
      setContexts(contextList)
      if (scanProjectId === '' && projectList[0]) {
        setScanProjectId(projectList[0].id)
      }
      const nextId =
        selectedId && contextList.some((c) => c.id === selectedId)
          ? selectedId
          : contextList[0]?.id ?? null
      if (nextId) {
        await openContext(nextId)
      } else {
        setSelectedId(null)
        setCurrentVersion(null)
        setLatestDraft(null)
        setVersions([])
        setPackageText('')
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openContext, scanProjectId, selectedId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onScan = async () => {
    if (scanProjectId === '') return
    setBusy('扫描中…')
    setError(null)
    try {
      const result = await scanContext({
        project_id: scanProjectId,
        repository: scanRepository || undefined,
      })
      await reload()
      await openContext(result.context.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onSaveDraft = async () => {
    if (!latestDraft) {
      setError('没有可编辑的草稿版本，请先扫描生成。')
      return
    }
    let parsed: ContextPackage
    try {
      parsed = JSON.parse(packageText) as ContextPackage
    } catch {
      setError('Context Package JSON 无效')
      return
    }
    setBusy('保存草稿…')
    setError(null)
    try {
      const updated = await updateContextVersion(latestDraft.context_id, latestDraft.id, {
        package: parsed,
      })
      setLatestDraft(updated)
      setPackageText(JSON.stringify(updated.package, null, 2))
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onConfirm = async () => {
    const target = latestDraft || currentVersion
    if (!target || !selectedId) return
    setBusy('确认上下文…')
    setError(null)
    try {
      await confirmContextVersion(selectedId, target.id)
      await openContext(selectedId)
      const list = await fetchContexts()
      setContexts(list)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const selected = contexts.find((c) => c.id === selectedId) ?? null

  return (
    <>
      <Header
        title="上下文"
        subtitle="Project Context（扫描 / 编辑 / 确认）"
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
            <EmptyState title="需要登录" detail="登录后可管理 Project Context。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载上下文…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
            <section className="space-y-4">
              <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
                <div className="text-sm font-medium">启动扫描</div>
                <p className="text-xs text-text-muted">
                  当前为元数据引导扫描（项目名 / 绑仓）。本地路径扫描可通过 API
                  scan_root 使用。
                </p>
                <select
                  value={scanProjectId === '' ? '' : String(scanProjectId)}
                  onChange={(e) =>
                    setScanProjectId(e.target.value ? Number(e.target.value) : '')
                  }
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <select
                  value={scanRepository}
                  onChange={(e) => setScanRepository(e.target.value)}
                  className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                >
                  <option value="">不绑定仓库</option>
                  {reposForScan.map((r) => (
                    <option key={r.full_name} value={r.full_name}>
                      {r.full_name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => void onScan()}
                  disabled={scanProjectId === '' || !!busy}
                  className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                >
                  生成草稿 Context
                </button>
              </div>

              <div className="rounded-lg border border-border bg-surface">
                <div className="border-b border-border px-4 py-3 text-sm font-medium">
                  Context 列表
                </div>
                {contexts.length === 0 ? (
                  <div className="p-4 text-sm text-text-muted">暂无上下文，先扫描一个项目。</div>
                ) : (
                  <ul className="divide-y divide-border">
                    {contexts.map((ctx) => (
                      <li key={ctx.id}>
                        <button
                          type="button"
                          onClick={() => void openContext(ctx.id)}
                          className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                            selectedId === ctx.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <span className="font-medium">
                            {projectNameById.get(ctx.project_id) || `项目 #${ctx.project_id}`}
                          </span>
                          <span className="text-xs text-text-muted">
                            {ctx.status}
                            {ctx.repository ? ` · ${ctx.repository}` : ''}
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
                <EmptyState title="选择一个 Context" detail="左侧扫描或点选后查看版本与 Package。" />
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">
                        {projectNameById.get(selected.project_id) ||
                          `项目 #${selected.project_id}`}
                      </h2>
                      <p className="mt-1 text-sm text-text-muted">
                        {selected.id} · {selected.status}
                        {selected.repository ? ` · ${selected.repository}` : ''}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => void onSaveDraft()}
                        disabled={!latestDraft || !!busy}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        保存草稿
                      </button>
                      <button
                        type="button"
                        onClick={() => void onConfirm()}
                        disabled={!(latestDraft || currentVersion) || !!busy}
                        className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                      >
                        确认版本
                      </button>
                    </div>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-3 text-sm">
                    <div>
                      <div className="text-text-muted">当前确认版</div>
                      <div className="mt-1">
                        {currentVersion
                          ? `v${currentVersion.version_no} (${currentVersion.status})`
                          : '—'}
                      </div>
                    </div>
                    <div>
                      <div className="text-text-muted">草稿</div>
                      <div className="mt-1">
                        {latestDraft ? `v${latestDraft.version_no}` : '—'}
                      </div>
                    </div>
                    <div>
                      <div className="text-text-muted">Commit</div>
                      <div className="mt-1 font-mono text-xs">
                        {(latestDraft || currentVersion)?.commit_sha || '—'}
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">Context Package</div>
                    <textarea
                      value={packageText}
                      onChange={(e) => setPackageText(e.target.value)}
                      rows={18}
                      className="w-full rounded-md border border-border bg-bg px-3 py-2 font-mono text-xs leading-5"
                      spellCheck={false}
                    />
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">版本历史</div>
                    {versions.length === 0 ? (
                      <p className="text-sm text-text-muted">暂无版本</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {versions.map((v) => (
                          <li
                            key={v.id}
                            className="flex items-center justify-between px-3 py-2 text-sm"
                          >
                            <span>
                              v{v.version_no} · {v.status}
                              {v.scanner_version ? ` · ${v.scanner_version}` : ''}
                            </span>
                            <span className="text-xs text-text-muted">{v.updated_at}</span>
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
