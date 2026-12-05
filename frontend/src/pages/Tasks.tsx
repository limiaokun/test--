import { useCallback, useEffect, useState } from 'react'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { StatusBadge } from '../components/common/StatusBadge'
import { TaskDrawer } from '../components/tasks/TaskDrawer'
import { formatDateTime, formatMode, shortId } from '../lib/format'
import { listTasks } from '../lib/platformApi'
import type { PlatformTask } from '../types/platform'

const TABS = [
  { id: 'all', label: '全部' },
  { id: 'pending', label: '排队中' },
  { id: 'running', label: '进行中' },
  { id: 'succeeded', label: '已成功' },
  { id: 'failed', label: '已失败' },
  { id: 'dead', label: '已放弃' },
  { id: 'cancelled', label: '已取消' },
] as const

export function TasksPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]['id']>('all')
  const [q, setQ] = useState('')
  const [tasks, setTasks] = useState<PlatformTask[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await listTasks({
        status: tab,
        q: q.trim() || undefined,
        limit: 200,
      })
      setTasks(list)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setTasks([])
    } finally {
      setLoading(false)
    }
  }, [q, tab])

  useEffect(() => {
    void refresh()
  }, [refresh])

  return (
    <>
      <Header
        title="任务"
        subtitle="自动修复 / 说明 / 评审任务"
        onRefresh={() => void refresh()}
        actions={
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索仓库、Issue、模式…"
            className="h-9 w-56 rounded border border-border bg-bg px-3 text-sm outline-none focus:border-primary"
          />
        }
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="任务拉取失败" detail={error} />
          </div>
        ) : null}
        <div className="mb-4 flex flex-wrap gap-2">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`h-9 rounded border px-3 text-sm ${
                tab === t.id
                  ? 'border-primary bg-primary/15 text-text'
                  : 'border-border text-text-muted hover:bg-surface-hover'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {loading && tasks.length === 0 ? (
          <LoadingState />
        ) : tasks.length === 0 ? (
          <EmptyState
            title="暂无平台任务"
            detail="任务来自平台持久化记录；绑定仓库并触发调度后会出现在此。"
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-border bg-surface">
            <table className="w-full min-w-[960px] text-left text-sm">
              <thead className="border-b border-border text-xs text-text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">任务</th>
                  <th className="px-4 py-3 font-medium">仓库</th>
                  <th className="px-4 py-3 font-medium">Issue</th>
                  <th className="px-4 py-3 font-medium">模式</th>
                  <th className="px-4 py-3 font-medium">状态</th>
                  <th className="px-4 py-3 font-medium">重试</th>
                  <th className="px-4 py-3 font-medium">创建</th>
                  <th className="px-4 py-3 font-medium">更新</th>
                  <th className="px-4 py-3 font-medium">操作</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((task) => (
                  <tr key={task.id} className="border-t border-border hover:bg-surface-hover/40">
                    <td className="px-4 py-3 font-mono text-xs">{shortId(task.id)}</td>
                    <td className="px-4 py-3">{task.repository}</td>
                    <td className="px-4 py-3">
                      {task.issue_number != null ? `#${task.issue_number}` : '—'}
                      {task.issue_title ? (
                        <span className="ml-2 text-text-muted">{task.issue_title}</span>
                      ) : null}
                    </td>
                    <td className="px-4 py-3">{formatMode(task.mode)}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={task.status} />
                        {task.recovery?.recoverable ? (
                          <span className="text-xs text-warning">可恢复</span>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      {task.attempts}/{task.max_attempts}
                    </td>
                    <td className="px-4 py-3 text-text-muted">{formatDateTime(task.created_at)}</td>
                    <td className="px-4 py-3 text-text-muted">{formatDateTime(task.updated_at)}</td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        className="h-9 rounded border border-border px-3 text-xs hover:bg-surface-hover"
                        onClick={() => setSelectedId(task.id)}
                      >
                        详情
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </PageContainer>
      <TaskDrawer
        taskId={selectedId}
        onClose={() => setSelectedId(null)}
        onChanged={() => void refresh()}
      />
    </>
  )
}
