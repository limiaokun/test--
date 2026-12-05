import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { formatDateTime } from '../lib/format'
import { fetchAuditLogs } from '../lib/platformApi'
import type { AuditLogEntry } from '../types/platform'

const ACTION_LABEL: Record<string, string> = {
  'auth.login': '登录',
  'auth.logout': '退出登录',
  'github.installation_linked': '关联 App 安装',
  'repository.bind': '绑定仓库',
  'repository.unbind': '解绑仓库',
  'repository.enable': '启用仓库',
  'repository.disable': '停用仓库',
  'settings.model.update': '更新模型配置',
  'task.cancel': '取消任务',
  'task.retry': '重试任务',
  'task.recover': '恢复任务',
  'task.recover_stale': '批量恢复卡住任务',
  'task.sync_artifacts': '同步产物',
  'agent.instance.execute': '执行 Agent',
  'skill.create': '创建 Skill',
  'skill.publish': '发布 Skill',
  'skill.grant': '授权 Skill',
  'orchestration.start': '启动编排',
  'workflow.create': '创建工作流',
}

export function AuditPage() {
  const [logs, setLogs] = useState<AuditLogEntry[]>([])
  const [action, setAction] = useState('all')
  const [q, setQ] = useState('')
  const [correlationId, setCorrelationId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setLogs(
        await fetchAuditLogs({
          action,
          q: q.trim() || undefined,
          correlation_id: correlationId.trim() || undefined,
          limit: 200,
        }),
      )
    } catch (err) {
      setLogs([])
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [action, q, correlationId])

  useEffect(() => {
    void load()
  }, [load])

  return (
    <>
      <Header
        title="审计"
        subtitle="操作审计与 Correlation / Trace 查询"
        onRefresh={() => void load()}
      />
      <PageContainer>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <div>
            <label className="mb-1 block text-sm text-text-muted" htmlFor="audit-action">
              动作
            </label>
            <select
              id="audit-action"
              className="h-9 rounded border border-border bg-surface px-3 text-sm"
              value={action}
              onChange={(e) => setAction(e.target.value)}
            >
              <option value="all">全部</option>
              {Object.entries(ACTION_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-sm text-text-muted" htmlFor="audit-corr">
              Correlation ID
            </label>
            <input
              id="audit-corr"
              className="h-9 w-56 rounded border border-border bg-surface px-3 font-mono text-sm"
              value={correlationId}
              onChange={(e) => setCorrelationId(e.target.value)}
              placeholder="corr_…"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm text-text-muted" htmlFor="audit-q">
              关键词
            </label>
            <input
              id="audit-q"
              className="h-9 w-48 rounded border border-border bg-surface px-3 text-sm"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="action / 资源 / 登录名"
            />
          </div>
          <button
            type="button"
            onClick={() => void load()}
            className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover"
          >
            查询
          </button>
        </div>

        {error ? (
          <div className="mb-4">
            <ErrorState title="审计日志拉取失败" detail={error} />
            {error.includes('登录') ? (
              <p className="mt-2 text-sm">
                <Link to="/login" className="text-primary hover:underline">
                  去登录
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}

        {loading && logs.length === 0 ? <LoadingState /> : null}

        {!loading && !error && logs.length === 0 ? (
          <EmptyState title="暂无审计记录" detail="执行登录、绑仓或任务操作后会出现在这里。" />
        ) : null}

        {logs.length > 0 ? (
          <section className="rounded-lg border border-border bg-surface p-4">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-text-muted">
                <tr>
                  <th className="py-2 font-medium">时间</th>
                  <th className="py-2 font-medium">操作者</th>
                  <th className="py-2 font-medium">动作</th>
                  <th className="py-2 font-medium">资源</th>
                  <th className="py-2 font-medium">Correlation</th>
                  <th className="py-2 font-medium">详情</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((row) => (
                  <tr key={row.id} className="border-t border-border align-top">
                    <td className="whitespace-nowrap py-3 text-text-muted">
                      {formatDateTime(row.created_at)}
                    </td>
                    <td className="py-3">{row.actor_login || '—'}</td>
                    <td className="py-3">{ACTION_LABEL[row.action] || row.action}</td>
                    <td className="py-3 font-mono text-xs">
                      {[row.resource_type, row.resource_id].filter(Boolean).join(' · ') ||
                        '—'}
                    </td>
                    <td className="py-3 font-mono text-xs text-text-muted">
                      {row.correlation_id ? (
                        <button
                          type="button"
                          className="hover:underline"
                          onClick={() => setCorrelationId(row.correlation_id || '')}
                          title="按此 Correlation 过滤"
                        >
                          {row.correlation_id.slice(0, 18)}…
                        </button>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td
                      className="max-w-xs truncate py-3 font-mono text-xs text-text-muted"
                      title={row.detail ? JSON.stringify(row.detail) : ''}
                    >
                      {row.detail ? JSON.stringify(row.detail) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ) : null}
      </PageContainer>
    </>
  )
}
