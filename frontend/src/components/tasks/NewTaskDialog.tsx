import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { fetchBoundRepos } from '../../lib/platformApi'
import { createSimpleTask, type SimpleTaskOutcome } from '../../lib/simpleTasks'
import { friendlyError } from '../../lib/errors'
import { TASK_MODES, type TaskMode } from '../../lib/taskCopy'
import type { BoundRepository } from '../../types/platform'
import { Icon } from '../common/Icon'
import { Modal } from '../common/Modal'
import {
  buttonClass,
  inputClass,
  labelClass,
  Notice,
  Skeleton,
  Spinner,
  textareaClass,
} from '../common/ui'

interface NewTaskDialogProps {
  open: boolean
  onClose: () => void
  prefill?: { repository?: string }
}

export function NewTaskDialog({ open, onClose, prefill }: NewTaskDialogProps) {
  const navigate = useNavigate()
  const [repositories, setRepositories] = useState<BoundRepository[]>([])
  const [repoLoading, setRepoLoading] = useState(false)
  const [repoError, setRepoError] = useState<string | null>(null)
  const [repository, setRepository] = useState('')
  const [mode, setMode] = useState<TaskMode>('fix')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [issueNumber, setIssueNumber] = useState('')
  const [priority, setPriority] = useState<'low' | 'medium' | 'high'>('medium')
  const [acceptance, setAcceptance] = useState('')
  const [paths, setPaths] = useState('')
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [outcome, setOutcome] = useState<SimpleTaskOutcome | null>(null)

  const loadRepositories = useCallback(async () => {
    setRepoLoading(true)
    setRepoError(null)
    try {
      const list = await fetchBoundRepos()
      setRepositories(list)
      setRepository((current) => {
        if (current && list.some((repo) => repo.full_name === current)) return current
        if (prefill?.repository && list.some((repo) => repo.full_name === prefill.repository)) {
          return prefill.repository
        }
        return (
          list.find((repo) => repo.enabled)?.full_name ||
          list[0]?.full_name ||
          ''
        )
      })
    } catch (err) {
      setRepoError(friendlyError(err))
      setRepositories([])
    } finally {
      setRepoLoading(false)
    }
  }, [prefill?.repository])

  useEffect(() => {
    if (!open) return
    setMode('fix')
    setTitle('')
    setDescription('')
    setIssueNumber('')
    setPriority('medium')
    setAcceptance('')
    setPaths('')
    setAdvancedOpen(false)
    setBusy(false)
    setError(null)
    setOutcome(null)
    void loadRepositories()
  }, [loadRepositories, open])

  const selectedRepo = useMemo(
    () => repositories.find((repo) => repo.full_name === repository) ?? null,
    [repositories, repository],
  )

  const canSubmit = Boolean(repository && title.trim() && description.trim() && !busy)

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (!canSubmit) return
    setBusy(true)
    setError(null)
    const parsedIssue = Number(issueNumber)
    try {
      const result = await createSimpleTask({
        repository,
        projectId: selectedRepo?.project_id ?? null,
        mode,
        title,
        description,
        priority,
        issueNumber:
          Number.isInteger(parsedIssue) && parsedIssue > 0 ? parsedIssue : null,
        acceptance,
        affectedPaths: paths
          .split(/[\n,，]+/)
          .map((path) => path.trim())
          .filter(Boolean),
      })
      if (result.kind === 'started') {
        const firstTaskId = result.taskIds[0]
        onClose()
        if (firstTaskId) {
          navigate(`/tasks/${encodeURIComponent(firstTaskId)}`)
        } else {
          navigate('/tasks', {
            state: { notice: '任务已启动，正在等待后台调度。' },
          })
        }
        return
      }
      setOutcome(result)
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setBusy(false)
    }
  }

  const footer = outcome ? (
    <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button type="button" className={buttonClass('secondary')} onClick={onClose}>
        关闭
      </button>
      {outcome.kind === 'approval' ? (
        <Link
          to="/decisions"
          onClick={onClose}
          className={buttonClass('primary')}
        >
          <Icon name="shield" className="h-4 w-4" />
          去确认任务
        </Link>
      ) : (
        <button
          type="button"
          className={buttonClass('primary')}
          onClick={() => {
            setOutcome(null)
            setError(null)
          }}
        >
          修改后再试
        </button>
      )}
    </div>
  ) : (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-xs leading-5 text-text-muted">
        AI 会在后台处理，关闭页面不会中断任务。
      </p>
      <div className="flex gap-2 sm:shrink-0">
        <button
          type="button"
          className={buttonClass('secondary', 'md', 'flex-1 sm:flex-none')}
          disabled={busy}
          onClick={onClose}
        >
          取消
        </button>
        <button
          type="submit"
          form="new-task-form"
          className={buttonClass('primary', 'md', 'flex-1 sm:flex-none')}
          disabled={!canSubmit}
        >
          {busy ? <Spinner /> : <Icon name="sparkles" className="h-4 w-4" />}
          {busy ? '正在创建…' : '开始处理'}
        </button>
      </div>
    </div>
  )

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={outcome ? '任务已提交' : '新建任务'}
      description={
        outcome
          ? undefined
          : '用日常语言描述你希望 AI 完成的事情，不需要配置智能体或工作流。'
      }
      footer={footer}
      closable={!busy}
    >
      {outcome ? (
        <OutcomeView outcome={outcome} />
      ) : (
        <form id="new-task-form" className="space-y-5" onSubmit={(event) => void handleSubmit(event)}>
          {repoLoading ? (
            <div className="space-y-3">
              <Skeleton className="h-5 w-28" />
              <Skeleton className="h-11 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
          ) : repoError ? (
            <Notice
              tone="danger"
              title="无法读取仓库"
              action={
                <button
                  type="button"
                  className={buttonClass('secondary', 'sm')}
                  onClick={() => void loadRepositories()}
                >
                  重试
                </button>
              }
            >
              {repoError}
            </Notice>
          ) : repositories.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border px-5 py-8 text-center">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
                <Icon name="repo" className="h-5 w-5" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-text">先连接一个仓库</h3>
              <p className="mx-auto mt-1 max-w-sm text-sm leading-6 text-text-muted">
                连接 GitHub 仓库后，AI 才能读取代码并开始处理任务。
              </p>
              <Link
                to="/repositories"
                onClick={onClose}
                className={buttonClass('primary', 'md', 'mt-4')}
              >
                去连接仓库
                <Icon name="arrow-right" className="h-4 w-4" />
              </Link>
            </div>
          ) : (
            <>
              <div>
                <span className={labelClass}>希望 AI 做什么？</span>
                <div className="grid gap-2 sm:grid-cols-3">
                  {TASK_MODES.map((option) => {
                    const active = mode === option.id
                    return (
                      <button
                        key={option.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setMode(option.id)}
                        className={`rounded-xl border p-3 text-left transition ${
                          active
                            ? 'border-primary bg-primary/5 ring-2 ring-primary/10'
                            : 'border-border bg-surface hover:border-primary/30 hover:bg-surface-hover/50'
                        }`}
                      >
                        <div
                          className={`flex h-8 w-8 items-center justify-center rounded-lg ${option.tone}`}
                        >
                          <Icon name={option.icon} className="h-4 w-4" />
                        </div>
                        <div className="mt-2 text-sm font-semibold text-text">
                          {option.label}
                        </div>
                        <div className="mt-1 text-xs leading-5 text-text-muted">
                          {option.description}
                        </div>
                      </button>
                    )
                  })}
                </div>
              </div>

              <div>
                <label htmlFor="new-task-repository" className={labelClass}>
                  选择仓库
                </label>
                <select
                  id="new-task-repository"
                  className={inputClass}
                  value={repository}
                  onChange={(event) => setRepository(event.target.value)}
                >
                  {repositories.map((repo) => (
                    <option key={repo.full_name} value={repo.full_name}>
                      {repo.full_name}
                      {repo.enabled ? '' : '（已暂停）'}
                    </option>
                  ))}
                </select>
                {selectedRepo && !selectedRepo.enabled ? (
                  <p className="mt-2 flex items-center gap-1.5 text-xs text-warning">
                    <Icon name="alert" className="h-3.5 w-3.5" />
                    这个仓库已暂停自动处理，任务可能不会开始，请先到仓库页启用。
                  </p>
                ) : null}
              </div>

              <div>
                <label htmlFor="new-task-title" className={labelClass}>
                  任务标题
                </label>
                <input
                  id="new-task-title"
                  className={inputClass}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="例如：修复登录后偶发跳回首页的问题"
                  autoFocus
                  required
                />
              </div>

              <div>
                <label htmlFor="new-task-description" className={labelClass}>
                  说明发生的情况
                </label>
                <textarea
                  id="new-task-description"
                  className={textareaClass}
                  rows={5}
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  placeholder="可以粘贴 Issue 内容、错误日志、复现步骤，或者描述希望怎样修改。信息越具体，结果越准确。"
                  required
                />
              </div>

              <details
                open={advancedOpen}
                onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}
                className="rounded-xl border border-border bg-bg/50"
              >
                <summary className="flex cursor-pointer items-center justify-between gap-3 px-4 py-3 text-sm font-medium text-text">
                  <span className="inline-flex items-center gap-2">
                    <Icon name="settings" className="h-4 w-4 text-text-muted" />
                    高级选项
                    <span className="font-normal text-text-muted">可选</span>
                  </span>
                  <Icon
                    name="chevron-down"
                    className={`h-4 w-4 text-text-muted transition ${advancedOpen ? 'rotate-180' : ''}`}
                  />
                </summary>
                <div className="space-y-4 border-t border-border px-4 py-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label htmlFor="new-task-issue" className={labelClass}>
                        {mode === 'review' ? 'PR 编号' : 'Issue 编号'}
                      </label>
                      <input
                        id="new-task-issue"
                        className={inputClass}
                        value={issueNumber}
                        onChange={(event) => setIssueNumber(event.target.value)}
                        placeholder="例如 128"
                        inputMode="numeric"
                      />
                    </div>
                    <div>
                      <label htmlFor="new-task-priority" className={labelClass}>
                        优先级
                      </label>
                      <select
                        id="new-task-priority"
                        className={inputClass}
                        value={priority}
                        onChange={(event) =>
                          setPriority(event.target.value as 'low' | 'medium' | 'high')
                        }
                      >
                        <option value="low">低</option>
                        <option value="medium">普通</option>
                        <option value="high">紧急</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label htmlFor="new-task-acceptance" className={labelClass}>
                      验收条件
                    </label>
                    <textarea
                      id="new-task-acceptance"
                      className={textareaClass}
                      rows={3}
                      value={acceptance}
                      onChange={(event) => setAcceptance(event.target.value)}
                      placeholder="例如：登录后保持在原页面，相关测试通过。留空会使用默认验收条件。"
                    />
                  </div>
                  <div>
                    <label htmlFor="new-task-paths" className={labelClass}>
                      相关文件或目录
                    </label>
                    <textarea
                      id="new-task-paths"
                      className={textareaClass}
                      rows={3}
                      value={paths}
                      onChange={(event) => setPaths(event.target.value)}
                      placeholder="每行一个路径，例如 src/auth/session.ts"
                    />
                  </div>
                </div>
              </details>
            </>
          )}

          {error ? (
            <Notice tone="danger" title="任务没有创建成功">
              {error}
            </Notice>
          ) : null}
        </form>
      )}
    </Modal>
  )
}

function OutcomeView({ outcome }: { outcome: SimpleTaskOutcome }) {
  if (outcome.kind === 'approval') {
    return (
      <div className="space-y-4">
        <div className="flex flex-col items-center rounded-2xl bg-amber-50 px-5 py-7 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
            <Icon name="shield" className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-lg font-semibold text-text">任务需要人工确认</h3>
          <p className="mt-2 max-w-md text-sm leading-6 text-text-muted">
            这类操作涉及较高风险，系统没有直接开始。确认后任务才会进入处理队列。
          </p>
        </div>
        {outcome.reason ? (
          <div className="rounded-xl border border-border px-4 py-3 text-sm">
            <div className="text-xs font-medium text-text-muted">系统判断</div>
            <div className="mt-1 leading-6 text-text">{outcome.reason}</div>
          </div>
        ) : null}
        <p className="text-xs text-text-muted">
          任务已保存，不需要重新填写。前往审批页确认后即可继续。
        </p>
      </div>
    )
  }

  if (outcome.kind === 'rejected') {
    return (
      <div className="space-y-4">
        <div className="flex flex-col items-center rounded-2xl bg-rose-50 px-5 py-7 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-rose-100 text-rose-700">
            <Icon name="x-circle" className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-lg font-semibold text-text">任务被安全策略阻止</h3>
          <p className="mt-2 max-w-md text-sm leading-6 text-text-muted">
            系统判断这次操作风险过高或不符合当前策略。可以缩小改动范围后重新提交。
          </p>
        </div>
        {outcome.reason ? (
          <div className="rounded-xl border border-border px-4 py-3 text-sm">
            <div className="text-xs font-medium text-text-muted">原因</div>
            <div className="mt-1 leading-6 text-text">{outcome.reason}</div>
          </div>
        ) : null}
      </div>
    )
  }

  if (outcome.kind === 'created') {
    return (
      <div className="space-y-4">
        <Notice tone="warning" title="任务已保存，但没有开始处理">
          {outcome.warning}
        </Notice>
        <p className="text-sm leading-6 text-text-muted">
          记录已经保存，不需要重复创建。可以到任务列表查看，或请管理员检查运行服务。
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col items-center rounded-2xl bg-emerald-50 px-5 py-7 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
          <Icon name="check-circle" className="h-6 w-6" />
        </div>
        <h3 className="mt-3 text-lg font-semibold text-text">任务已经开始处理</h3>
        <p className="mt-2 max-w-md text-sm leading-6 text-text-muted">
          任务已进入后台队列，可以在任务页查看进度和结果。
        </p>
      </div>
    </div>
  )
}
