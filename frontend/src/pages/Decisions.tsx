import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import { fetchDecisions, fetchMe, resolveDecision } from '../lib/platformApi'
import type { PlatformDecision, PlatformMe } from '../types/platform'

export function DecisionsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [decisions, setDecisions] = useState<PlatformDecision[]>([])
  const [filter, setFilter] = useState<'PENDING' | 'all'>('PENDING')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const selected = decisions.find((d) => d.id === selectedId) ?? null

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (!profile.authenticated) {
        setDecisions([])
        setSelectedId(null)
        return
      }
      const list = await fetchDecisions(filter === 'all' ? undefined : filter)
      setDecisions(list)
      setSelectedId((prev) =>
        prev && list.some((d) => d.id === prev) ? prev : list[0]?.id ?? null,
      )
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [filter])

  useEffect(() => {
    void reload()
  }, [reload])

  const onResolve = async (outcome: string) => {
    if (!selected) return
    setBusy(`处理中（${outcome}）…`)
    setError(null)
    try {
      await resolveDecision(selected.id, {
        outcome,
        reason: reason.trim() || undefined,
      })
      setReason('')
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
        title="审批"
        subtitle="Decision Center（高风险计划人工裁决）"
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
            <EmptyState title="需要登录" detail="登录后可处理审批。" />
            <Link to="/login" className="inline-block text-sm text-accent underline">
              去登录
            </Link>
          </div>
        ) : loading ? (
          <LoadingState label="加载审批…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
            <section className="rounded-lg border border-border bg-surface">
              <div className="flex items-center gap-2 border-b border-border px-4 py-3">
                <span className="text-sm font-medium">决策列表</span>
                <select
                  value={filter}
                  onChange={(e) => setFilter(e.target.value as 'PENDING' | 'all')}
                  className="ml-auto rounded-md border border-border bg-bg px-2 py-1 text-xs"
                >
                  <option value="PENDING">待审批</option>
                  <option value="all">全部</option>
                </select>
              </div>
              {decisions.length === 0 ? (
                <div className="p-4 text-sm text-text-muted">暂无事项</div>
              ) : (
                <ul className="divide-y divide-border">
                  {decisions.map((d) => (
                    <li key={d.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(d.id)}
                        className={`flex w-full flex-col gap-1 px-4 py-3 text-left text-sm hover:bg-surface-hover ${
                          selectedId === d.id ? 'bg-surface-hover' : ''
                        }`}
                      >
                        <span className="font-medium">
                          {d.action_summary || d.id}
                        </span>
                        <span className="text-xs text-text-muted">
                          {d.status} · {d.risk_level}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-lg border border-border bg-surface p-5">
              {!selected ? (
                <EmptyState title="选择一条决策" detail="左侧点选待审批或历史记录。" />
              ) : (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold">
                      {selected.action_summary || selected.id}
                    </h2>
                    <p className="mt-1 text-sm text-text-muted">
                      {selected.id} · plan {selected.plan_id} · v
                      {selected.plan_version_no}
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
                        {selected.risk_level} / {selected.policy_decision}
                      </div>
                    </div>
                  </div>

                  {selected.rationale ? (
                    <p className="rounded-md border border-border bg-bg px-3 py-2 text-sm text-text-muted">
                      {selected.rationale}
                    </p>
                  ) : null}

                  {selected.decision_reason ? (
                    <div>
                      <div className="mb-1 text-sm font-medium">裁决理由</div>
                      <p className="text-sm text-text-muted">{selected.decision_reason}</p>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-3">
                    <Link to="/plans" className="text-sm text-accent underline">
                      查看计划页
                    </Link>
                  </div>

                  {selected.status === 'PENDING' ? (
                    <div className="space-y-3 border-t border-border pt-4">
                      <textarea
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="裁决备注（可选）"
                        rows={3}
                        className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm"
                      />
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onResolve('APPROVED')}
                          className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                        >
                          批准
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onResolve('CHANGES_REQUESTED')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                        >
                          要求修改
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onResolve('REJECTED')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                        >
                          拒绝
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => void onResolve('CANCELLED')}
                          className="rounded-md border border-border px-3 py-1.5 text-sm text-text-muted hover:bg-surface-hover disabled:opacity-50"
                        >
                          取消
                        </button>
                      </div>
                    </div>
                  ) : null}
                </div>
              )}
            </section>
          </div>
        )}
      </PageContainer>
    </>
  )
}
