import { useState } from 'react'
import { ConfirmDialog } from '../components/common/ConfirmDialog'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatCard } from '../components/common/StatCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import { drainPendingJobs, runWorkerOnce } from '../lib/api'
import { formatDateTime, formatMode, shortId } from '../lib/format'

type OpPhase =
  | 'idle'
  | 'confirming'
  | 'submitting'
  | 'succeeded'
  | 'empty'
  | 'failed'
  | 'unknown'
  | 'confirming-drain'
  | 'draining'
  | 'drain-done'
  | 'drain-failed'

function workerLabel(status?: string | null, alive?: boolean): string {
  if (!status) return '未知'
  if (alive || status === 'alive') return '在线'
  if (status === 'stale') return '心跳过期'
  if (status === 'missing') return '无心跳'
  if (status === 'invalid') return '心跳损坏'
  return status
}

export function QueuePage() {
  const { data, error, loading, stale, refresh } = useStatus()
  const [phase, setPhase] = useState<OpPhase>('idle')
  const [resultText, setResultText] = useState<string>('')
  const q = data?.queue
  const worker = data?.worker

  const openConfirm = () => setPhase('confirming')
  const openDrainConfirm = () => setPhase('confirming-drain')
  const cancelConfirm = () => {
    if (phase === 'submitting' || phase === 'draining') return
    setPhase('idle')
  }

  const submit = async () => {
    setPhase('submitting')
    const res = await runWorkerOnce()
    await refresh()
    if (res.error === 'TIMEOUT') {
      setPhase('unknown')
      setResultText('暂时无法确认执行结果（请求超时）。不会自动重试，请手动刷新后再查队列。')
      return
    }
    if (!res.ok) {
      setPhase('failed')
      setResultText(res.error || '执行失败')
      return
    }
    if ((res.processed ?? 0) <= 0) {
      setPhase('empty')
      setResultText('没有可消费的排队任务（空队列结束，不是系统错误）。')
      return
    }
    setPhase('succeeded')
    setResultText(`已处理 ${res.processed} 条任务${res.operator ? ` · 操作者 ${res.operator}` : ''}`)
  }

  const submitDrain = async () => {
    setPhase('draining')
    const res = await drainPendingJobs({ include_failed: true })
    await refresh()
    if (!res.ok) {
      setPhase('drain-failed')
      setResultText(res.error || '清空失败')
      return
    }
    setPhase('drain-done')
    setResultText(
      `已放弃 ${res.drained} 条排队/失败任务${res.operator ? ` · 操作者 ${res.operator}` : ''}`,
    )
  }

  return (
    <>
      <Header
        title="队列"
        subtitle="观察队列、Worker 心跳，并安全地手动推进或清空"
        generatedAt={data?.generated_at}
        operator={data?.operator}
        stale={stale}
        onRefresh={() => void refresh()}
      />
      <PageContainer>
        {error ? <div className="mb-4"><ErrorState title="状态拉取失败" detail={error} /></div> : null}
        {loading && !data ? <LoadingState /> : null}

        {q ? (
          <>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-5">
              <StatCard label="排队中" value={q.pending} tone="primary" />
              <StatCard label="进行中" value={q.running} tone="warning" />
              <StatCard label="已成功" value={q.succeeded} tone="success" />
              <StatCard label="已失败" value={q.failed} tone="danger" />
              <StatCard label="已放弃" value={q.dead} tone={q.dead > 0 ? 'danger' : 'default'} />
            </div>

            <div className="mt-6 grid gap-4 xl:grid-cols-2">
              <section className="rounded-lg border border-border bg-surface p-4 text-sm">
                <h2 className="mb-3 font-semibold">Worker / 后端</h2>
                <dl className="grid grid-cols-[7rem_1fr] gap-y-2">
                  <dt className="text-text-muted">后端</dt>
                  <dd>{q.backend}</dd>
                  <dt className="text-text-muted">最大并发</dt>
                  <dd>
                    {q.running} / {q.max_inflight}
                  </dd>
                  <dt className="text-text-muted">Worker</dt>
                  <dd className={worker?.alive ? 'text-success' : 'text-warning'}>
                    {workerLabel(worker?.status, worker?.alive)}
                  </dd>
                  <dt className="text-text-muted">最近心跳</dt>
                  <dd>{formatDateTime(worker?.updated_at)}</dd>
                  <dt className="text-text-muted">来源 / PID</dt>
                  <dd className="font-mono text-xs">
                    {(worker?.source || '—') + (worker?.pid != null ? ` · ${worker.pid}` : '')}
                  </dd>
                </dl>
              </section>
              <section className="rounded-lg border border-border bg-surface p-4 text-sm">
                <h2 className="mb-3 font-semibold">队列配置（只读）</h2>
                <dl className="grid grid-cols-[7rem_1fr] gap-y-2">
                  <dt className="text-text-muted">启用</dt>
                  <dd>{q.enabled ? '是' : '否'}</dd>
                  <dt className="text-text-muted">最大重试</dt>
                  <dd>{q.max_attempts}</dd>
                  <dt className="text-text-muted">退避秒数</dt>
                  <dd>{q.retry_backoff_seconds}</dd>
                  <dt className="text-text-muted">心跳阈值</dt>
                  <dd>{worker?.stale_after_seconds ?? 90}s</dd>
                  <dt className="text-text-muted">位置</dt>
                  <dd className="truncate font-mono text-xs">{q.location}</dd>
                </dl>
              </section>
            </div>

            <section className="mt-6 rounded-lg border border-border bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="font-semibold">操作</h2>
                  <p className="mt-1 text-sm text-text-muted">
                    推进一次最多处理一条；清空会把排队/失败任务标为放弃。
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="h-10 rounded border border-border px-4 text-sm font-medium hover:bg-surface-hover disabled:opacity-50"
                    onClick={openDrainConfirm}
                    disabled={
                      phase === 'submitting' ||
                      phase === 'confirming' ||
                      phase === 'draining' ||
                      phase === 'confirming-drain' ||
                      (q.pending + q.failed) === 0
                    }
                  >
                    清空排队
                  </button>
                  <button
                    type="button"
                    className="h-10 rounded bg-primary px-4 text-sm font-medium text-white hover:bg-primary/90 disabled:opacity-50"
                    onClick={openConfirm}
                    disabled={
                      phase === 'submitting' ||
                      phase === 'confirming' ||
                      phase === 'draining' ||
                      phase === 'confirming-drain'
                    }
                  >
                    推进一次
                  </button>
                </div>
              </div>
              {phase !== 'idle' &&
              phase !== 'confirming' &&
              phase !== 'submitting' &&
              phase !== 'confirming-drain' &&
              phase !== 'draining' ? (
                <div
                  className={`mt-4 rounded border px-3 py-3 text-sm ${
                    phase === 'failed' || phase === 'drain-failed'
                      ? 'border-danger/40 bg-danger/10 text-danger'
                      : phase === 'unknown'
                        ? 'border-warning/40 bg-warning/10 text-warning'
                        : 'border-success/30 bg-success/10 text-success'
                  }`}
                >
                  {resultText}
                </div>
              ) : null}
            </section>

            <section className="mt-6 rounded-lg border border-border bg-surface p-4">
              <h2 className="mb-3 font-semibold">队列任务</h2>
              {(data?.jobs ?? []).length === 0 ? (
                <EmptyState title="暂无队列任务" />
              ) : (
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-text-muted">
                    <tr>
                      <th className="py-2 font-medium">任务</th>
                      <th className="py-2 font-medium">仓库</th>
                      <th className="py-2 font-medium">模式</th>
                      <th className="py-2 font-medium">状态</th>
                      <th className="py-2 font-medium">失败原因</th>
                      <th className="py-2 font-medium">更新</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(data?.jobs ?? []).map((job) => (
                      <tr key={job.id} className="border-t border-border">
                        <td className="py-3 font-mono text-xs">{shortId(job.id)}</td>
                        <td className="py-3">{job.repository}</td>
                        <td className="py-3">{formatMode(job.mode)}</td>
                        <td className="py-3">
                          <StatusBadge status={job.status} />
                        </td>
                        <td className="max-w-[16rem] truncate py-3 text-xs text-danger" title={job.last_error || job.reason || ''}>
                          {job.status === 'failed' || job.status === 'dead'
                            ? job.last_error || job.reason || '—'
                            : '—'}
                        </td>
                        <td className="py-3 text-text-muted">{formatDateTime(job.updated_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </>
        ) : null}
      </PageContainer>

      <ConfirmDialog
        open={phase === 'confirming' || phase === 'submitting'}
        title="确认推进一次？"
        busy={phase === 'submitting'}
        confirmLabel="确认推进"
        onCancel={cancelConfirm}
        onConfirm={() => void submit()}
      >
        <ul className="list-disc space-y-2 pl-5">
          <li>操作类型：Worker Once（推进一次）</li>
          <li>队列后端：{q?.backend ?? '—'}</li>
          <li>当前排队：{q?.pending ?? '—'}</li>
          <li>最多处理一条任务；不会启动持续运行的 Worker。</li>
          <li>可能调用模型并产生费用；也可能产生 GitHub 评论或 Draft PR。</li>
          <li>不会自动合并 PR。</li>
        </ul>
      </ConfirmDialog>

      <ConfirmDialog
        open={phase === 'confirming-drain' || phase === 'draining'}
        title="确认清空排队？"
        busy={phase === 'draining'}
        confirmLabel="确认清空"
        onCancel={cancelConfirm}
        onConfirm={() => void submitDrain()}
      >
        <ul className="list-disc space-y-2 pl-5">
          <li>会把状态为「排队中 / 已失败」的任务标为「已放弃」。</li>
          <li>当前排队：{q?.pending ?? '—'}，失败：{q?.failed ?? '—'}</li>
          <li>不会取消正在运行的任务。</li>
          <li>平台 tasks 会同步为 dead / 对应状态。</li>
          <li>此操作不可撤销。</li>
        </ul>
      </ConfirmDialog>
    </>
  )
}
