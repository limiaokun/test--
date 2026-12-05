import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createAgentInstance,
  executeAgentInstance,
  fetchAgentInstances,
  fetchAgentTemplateDetail,
  fetchAgentTemplates,
  fetchMe,
  setAgentTemplateEnabled,
} from '../lib/platformApi'
import type {
  AgentInstance,
  AgentTemplate,
  AgentTemplateVersion,
  PlatformMe,
} from '../types/platform'

export function AgentsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [templates, setTemplates] = useState<AgentTemplate[]>([])
  const [instances, setInstances] = useState<AgentInstance[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [latestVersion, setLatestVersion] = useState<AgentTemplateVersion | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const selected = templates.find((t) => t.id === selectedId) ?? null

  const openTemplate = useCallback(async (templateId: string) => {
    setSelectedId(templateId)
    setBusy('加载模板…')
    setError(null)
    try {
      const detail = await fetchAgentTemplateDetail(templateId)
      setLatestVersion(detail.latest_version)
      const list = await fetchAgentInstances(templateId)
      setInstances(list)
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
        setTemplates([])
        setInstances([])
        setSelectedId(null)
        return
      }
      const list = await fetchAgentTemplates(true)
      setTemplates(list)
      const nextId =
        selectedId && list.some((t) => t.id === selectedId)
          ? selectedId
          : list[0]?.id ?? null
      if (nextId) await openTemplate(nextId)
      else {
        setSelectedId(null)
        setLatestVersion(null)
        setInstances([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openTemplate, selectedId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onToggle = async () => {
    if (!selected) return
    setBusy(selected.enabled ? '禁用中…' : '启用中…')
    setError(null)
    try {
      await setAgentTemplateEnabled(selected.id, !selected.enabled)
      await reload()
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onCreateInstance = async () => {
    if (!selected) return
    setBusy('创建 Instance…')
    setError(null)
    try {
      await createAgentInstance({
        template_id: selected.id,
        name: `${selected.name} #${instances.length + 1}`,
      })
      await openTemplate(selected.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onExecuteInstance = async (instanceId: string) => {
    setBusy('入队执行…')
    setError(null)
    try {
      await executeAgentInstance(instanceId)
      if (selected) await openTemplate(selected.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="Agents"
        subtitle="Agent Registry（模板 / 版本 / Instance）"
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
            <EmptyState title="需要登录" detail="登录后可管理 Agent 模板。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载 Agents…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
            <section className="rounded-lg border border-border bg-surface">
              <div className="border-b border-border px-4 py-3 text-sm font-medium">
                模板列表
              </div>
              {templates.length === 0 ? (
                <div className="p-4 text-sm text-text-muted">暂无模板</div>
              ) : (
                <ul className="divide-y divide-border">
                  {templates.map((t) => (
                    <li key={t.id}>
                      <button
                        type="button"
                        onClick={() => void openTemplate(t.id)}
                        className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                          selectedId === t.id ? 'bg-surface-hover' : ''
                        }`}
                      >
                        <span className="font-medium">
                          {t.name}
                          {t.builtin ? (
                            <span className="ml-2 text-xs text-text-muted">内置</span>
                          ) : null}
                        </span>
                        <span className="text-xs text-text-muted">
                          {t.role} · {t.enabled ? '启用' : '禁用'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              {!selected ? (
                <EmptyState title="选择一个模板" detail="左侧点选模板查看版本与 Instance。" />
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.name}</h2>
                      <p className="mt-1 text-sm text-text-muted">
                        {selected.slug} · {selected.role} · {selected.id}
                      </p>
                      {selected.description ? (
                        <p className="mt-2 text-sm text-text-muted">{selected.description}</p>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => void onToggle()}
                        disabled={!!busy}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        {selected.enabled ? '禁用' : '启用'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void onCreateInstance()}
                        disabled={!!busy || !selected.enabled}
                        className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                      >
                        创建 Instance
                      </button>
                    </div>
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">当前版本</div>
                    {!latestVersion ? (
                      <p className="text-sm text-text-muted">无 ACTIVE 版本</p>
                    ) : (
                      <div className="space-y-2 rounded-md border border-border bg-bg p-3 text-sm">
                        <div>
                          v{latestVersion.version_no} · {latestVersion.status}
                          {latestVersion.model ? ` · model=${latestVersion.model}` : ''}
                        </div>
                        <div className="text-xs text-text-muted">
                          caps: {latestVersion.capabilities.join(', ') || '—'}
                        </div>
                        <div className="text-xs text-text-muted">
                          tools: {latestVersion.tools.join(', ') || '—'}
                        </div>
                        {latestVersion.prompt ? (
                          <pre className="whitespace-pre-wrap text-xs text-text-muted">
                            {latestVersion.prompt}
                          </pre>
                        ) : null}
                      </div>
                    )}
                  </div>

                  <div>
                    <div className="mb-2 text-sm font-medium">Instances</div>
                    {instances.length === 0 ? (
                      <p className="text-sm text-text-muted">尚未创建 Instance</p>
                    ) : (
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {instances.map((inst) => (
                          <li
                            key={inst.id}
                            className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
                          >
                            <span>
                              {inst.name} · {inst.status}
                            </span>
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs text-text-muted">
                                {inst.template_version_id}
                              </span>
                              <button
                                type="button"
                                disabled={!!busy || inst.status === 'RUNNING'}
                                onClick={() => void onExecuteInstance(inst.id)}
                                className="rounded-md border border-border px-2 py-1 text-xs hover:bg-surface-hover disabled:opacity-50"
                              >
                                执行
                              </button>
                            </div>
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
