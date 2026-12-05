import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createIntegration,
  fetchIntegrationDetail,
  fetchIntegrations,
  fetchMe,
  fetchOrchestrations,
  fetchSandboxes,
  integrationAction,
  publishDelivery,
  reclaimSandboxes,
  releaseSandbox,
} from '../lib/platformApi'
import type {
  DeliveryRecord,
  IntegrationPatch,
  IntegrationRun,
  OrchestrationRun,
  PlatformMe,
  QualityRun,
  SandboxInstance,
} from '../types/platform'

export function IntegrationsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [runs, setRuns] = useState<IntegrationRun[]>([])
  const [orchs, setOrchs] = useState<OrchestrationRun[]>([])
  const [sandboxes, setSandboxes] = useState<SandboxInstance[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [patches, setPatches] = useState<IntegrationPatch[]>([])
  const [deliveries, setDeliveries] = useState<DeliveryRecord[]>([])
  const [qualities, setQualities] = useState<QualityRun[]>([])
  const [orchId, setOrchId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const selected = runs.find((r) => r.id === selectedId) ?? null

  const openRun = useCallback(async (runId: string) => {
    setSelectedId(runId)
    setBusy('加载 Integration…')
    setError(null)
    try {
      const detail = await fetchIntegrationDetail(runId)
      setPatches(detail.patches)
      setDeliveries(detail.deliveries)
      setQualities(detail.qualities)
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
        setSandboxes([])
        return
      }
      const [list, orchList, sbx] = await Promise.all([
        fetchIntegrations(),
        fetchOrchestrations(),
        fetchSandboxes(),
      ])
      setRuns(list)
      setOrchs(orchList)
      setSandboxes(sbx)
      if (!orchId && orchList[0]) setOrchId(orchList[0].id)
      const nextId =
        selectedId && list.some((r) => r.id === selectedId)
          ? selectedId
          : list[0]?.id ?? null
      if (nextId) await openRun(nextId)
      else {
        setSelectedId(null)
        setPatches([])
        setDeliveries([])
        setQualities([])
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
    setBusy('创建 Integration…')
    setError(null)
    try {
      const created = await createIntegration({ orchestration_run_id: orchId })
      await reload()
      await openRun(created.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onAction = async (
    action: 'collect' | 'apply' | 'quality' | 'deliver' | 'start' | 'complete' | 'cancel',
  ) => {
    if (!selected) return
    setBusy(action === 'quality' ? '质量检查…' : `${action}…`)
    setError(null)
    try {
      const result = await integrationAction(selected.id, action)
      if (result.patches) setPatches(result.patches)
      if (result.delivery) setDeliveries((prev) => [result.delivery!, ...prev])
      if (result.quality) setQualities((prev) => [result.quality!, ...prev])
      const list = await fetchIntegrations()
      setRuns(list)
      await openRun(selected.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onPublish = async (deliveryId: string) => {
    setBusy('发布 Draft PR…')
    setError(null)
    try {
      const result = await publishDelivery(deliveryId)
      setDeliveries((prev) =>
        prev.map((item) => (item.id === result.delivery.id ? result.delivery : item)),
      )
      if (selectedId) await openRun(selectedId)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onReclaim = async () => {
    setBusy('回收沙箱…')
    setError(null)
    try {
      await reclaimSandboxes()
      setSandboxes(await fetchSandboxes())
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onRelease = async (sandboxId: string) => {
    setBusy('释放沙箱…')
    setError(null)
    try {
      await releaseSandbox(sandboxId)
      setSandboxes(await fetchSandboxes())
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="集成 / 沙箱"
        subtitle="Integration Run + Sandbox Instances（P7）"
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
            <EmptyState title="需要登录" detail="登录后可管理 Integration 与沙箱。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载 Integration…" />
        ) : (
          <div className="space-y-6">
            <section className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
              <div className="space-y-4">
                <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
                  <div className="text-sm font-medium">从编排创建 Integration</div>
                  <select
                    value={orchId}
                    onChange={(e) => setOrchId(e.target.value)}
                    className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                  >
                    {orchs.length === 0 ? (
                      <option value="">暂无编排</option>
                    ) : (
                      orchs.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.status} · {o.trace_id}
                        </option>
                      ))
                    )}
                  </select>
                  <button
                    type="button"
                    onClick={() => void onCreate()}
                    disabled={!orchId || !!busy}
                    className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50"
                  >
                    创建
                  </button>
                </div>

                <div className="rounded-lg border border-border bg-surface">
                  <div className="border-b border-border px-4 py-3 text-sm font-medium">
                    Integration 列表
                  </div>
                  {runs.length === 0 ? (
                    <div className="p-4 text-sm text-text-muted">暂无 Integration</div>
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
                              {run.repository || '—'} · {run.id}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              <div className="rounded-lg border border-border bg-surface p-5">
                {!selected ? (
                  <EmptyState
                    title="选择 Integration"
                    detail="从编排创建后，可收集 Patch 清单并推进状态。"
                  />
                ) : (
                  <div className="space-y-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h2 className="text-lg font-semibold">{selected.status}</h2>
                        <p className="mt-1 text-sm text-text-muted">
                          {selected.id}
                          {selected.orchestration_run_id
                            ? ` · orch ${selected.orchestration_run_id}`
                            : ''}
                        </p>
                        <p className="mt-1 text-xs text-text-muted">
                          {selected.repository || '未绑定仓库'}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onAction('collect')}
                          className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                        >
                          收集 Patch
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onAction('apply')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                        >
                          应用 Patch
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onAction('quality')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                        >
                          质量检查
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onAction('deliver')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                        >
                          生成 Delivery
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

                    <div>
                      <div className="mb-2 text-sm font-medium">Patch 清单</div>
                      {patches.length === 0 ? (
                        <p className="text-sm text-text-muted">
                          先点「收集 Patch」从编排执行记录生成清单。
                        </p>
                      ) : (
                        <ul className="divide-y divide-border rounded-md border border-border">
                          {patches.map((p) => (
                            <li key={p.id} className="px-3 py-2 text-sm">
                              <div className="font-medium">
                                {p.status} · {p.role || '—'}
                              </div>
                              <div className="mt-1 font-mono text-xs text-text-muted">
                                exec={p.agent_execution_id || '—'} task=
                                {p.platform_task_id || '—'}
                              </div>
                              {p.conflict_paths.length > 0 ? (
                                <div className="mt-1 text-xs text-red-600">
                                  冲突/禁止路径: {p.conflict_paths.join(', ')}
                                </div>
                              ) : null}
                              {p.notes ? (
                                <div className="mt-1 text-xs text-text-muted">{p.notes}</div>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div>
                      <div className="mb-2 text-sm font-medium">Quality</div>
                      {qualities.length === 0 ? (
                        <p className="text-sm text-text-muted">
                          应用 Patch 后可跑质量检查（读取仓库 `test_command`）。
                        </p>
                      ) : (
                        <ul className="divide-y divide-border rounded-md border border-border">
                          {qualities.map((q) => (
                            <li key={q.id} className="px-3 py-2 text-sm">
                              <div className="font-medium">
                                {q.status}
                                {q.command ? ` · ${q.command}` : ''}
                              </div>
                              <div className="mt-1 text-xs text-text-muted">
                                rc={q.returncode ?? '—'} · {q.finished_at || q.created_at}
                              </div>
                              {q.output ? (
                                <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap font-mono text-xs text-text-muted">
                                  {q.output.slice(0, 800)}
                                </pre>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div>
                      <div className="mb-2 text-sm font-medium">Delivery</div>
                      {deliveries.length === 0 ? (
                        <p className="text-sm text-text-muted">
                          应用 Patch 后可生成 Draft PR Delivery 记录；配置了 test_command 时发布前需质量检查通过。
                        </p>
                      ) : (
                        <ul className="divide-y divide-border rounded-md border border-border">
                          {deliveries.map((d) => (
                            <li key={d.id} className="px-3 py-2 text-sm">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="font-medium">
                                  {d.status} · {d.delivery_kind}
                                </div>
                                {d.status === 'DRAFT_READY' || d.status === 'FAILED' ? (
                                  <button
                                    type="button"
                                    disabled={!!busy}
                                    onClick={() => void onPublish(d.id)}
                                    className="rounded-md bg-accent px-2.5 py-1 text-xs text-white disabled:opacity-50"
                                  >
                                    发布 Draft PR
                                  </button>
                                ) : null}
                              </div>
                              <div className="mt-1 text-xs text-text-muted">
                                {d.branch || '—'} · {d.summary || d.id}
                              </div>
                              {d.pull_request_url ? (
                                <a
                                  href={d.pull_request_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="mt-1 inline-block text-xs text-accent hover:underline"
                                >
                                  {d.pull_request_url}
                                </a>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm font-medium">Sandbox Instances</div>
                <button
                  type="button"
                  disabled={!!busy}
                  onClick={() => void onReclaim()}
                  className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                >
                  回收过期
                </button>
              </div>
              {sandboxes.length === 0 ? (
                <p className="text-sm text-text-muted">
                  每次 Agent Execution 会分配独立工作区（及可选 Docker 容器）。
                </p>
              ) : (
                <ul className="divide-y divide-border rounded-md border border-border">
                  {sandboxes.map((s) => (
                    <li
                      key={s.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
                    >
                      <div>
                        <div className="font-medium">
                          {s.status} · {s.mode}
                          {s.repository ? ` · ${s.repository}` : ''}
                        </div>
                        <div className="mt-1 font-mono text-xs text-text-muted">
                          {s.id}
                          {s.lease_id ? ` · lease ${s.lease_id.slice(0, 8)}…` : ''}
                          {typeof s.hardening?.base_commit === 'string'
                            ? ` · base ${(s.hardening.base_commit as string).slice(0, 8)}…`
                            : ''}
                        </div>
                        {s.workspace_path ? (
                          <div className="mt-1 font-mono text-xs text-text-muted">
                            {s.workspace_path}
                          </div>
                        ) : null}
                        {typeof s.hardening?.artifact_dir === 'string' ? (
                          <div className="mt-1 font-mono text-xs text-text-muted">
                            artifacts: {s.hardening.artifact_dir as string}
                          </div>
                        ) : null}
                      </div>
                      {s.status === 'ALLOCATED' ||
                      s.status === 'READY' ||
                      s.status === 'PROVISIONING' ? (
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onRelease(s.id)}
                          className="rounded-md border border-border px-2 py-1 text-xs hover:bg-surface-hover disabled:opacity-50"
                        >
                          释放
                        </button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </PageContainer>
    </>
  )
}
