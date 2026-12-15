import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ConfirmDialog } from '../components/common/ConfirmDialog'
import { Icon } from '../components/common/Icon'
import { Modal } from '../components/common/Modal'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { useWorkspace } from '../components/shell/WorkspaceContext'
import {
  buttonClass,
  inputClass,
  labelClass,
  Notice,
  Skeleton,
  Spinner,
  Toggle,
} from '../components/common/ui'
import { useAuth } from '../lib/auth'
import { isTaskActiveStatus } from '../lib/taskCopy'
import { friendlyError } from '../lib/errors'
import {
  bindRepository,
  fetchAvailableRepos,
  fetchBoundRepos,
  fetchProjects,
  setRepositoryEnabled,
  unbindRepository,
} from '../lib/platformApi'
import type {
  AvailableRepository,
  BoundRepository,
  PlatformProject,
} from '../types/platform'

type BindableRepository = AvailableRepository & {
  full_name: string
  installation_id: number
}

export function SimpleRepositoriesPage() {
  const { me, refresh } = useAuth()
  const { tasks } = useWorkspace()
  const [repositories, setRepositories] = useState<BoundRepository[]>([])
  const [projects, setProjects] = useState<PlatformProject[]>([])
  const [loading, setLoading] = useState(true)
  const [pageError, setPageError] = useState<string | null>(null)
  const [busyKey, setBusyKey] = useState<string | null>(null)

  const [addOpen, setAddOpen] = useState(false)
  const [available, setAvailable] = useState<AvailableRepository[]>([])
  const [availableLoading, setAvailableLoading] = useState(false)
  const [modalError, setModalError] = useState<string | null>(null)
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null)

  const [unbindTarget, setUnbindTarget] = useState<BoundRepository | null>(null)
  const [unbindBusy, setUnbindBusy] = useState(false)

  const projectNameById = useMemo(
    () => new Map(projects.map((project) => [project.id, project.name])),
    [projects],
  )

  const loadRepositories = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    try {
      const [repos, projectList] = await Promise.all([
        fetchBoundRepos(),
        fetchProjects().catch(() => [] as PlatformProject[]),
      ])
      setRepositories(repos)
      setProjects(projectList)
      setPageError(null)
      setSelectedProjectId((current) => {
        if (current != null && projectList.some((project) => project.id === current)) {
          return current
        }
        return projectList[0]?.id ?? null
      })
    } catch (error) {
      setPageError(friendlyError(error))
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  const loadAvailable = useCallback(async () => {
    setAvailableLoading(true)
    setModalError(null)
    try {
      setAvailable(await fetchAvailableRepos())
    } catch (error) {
      setAvailable([])
      setModalError(friendlyError(error))
    } finally {
      setAvailableLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadRepositories()
  }, [loadRepositories])

  useEffect(() => {
    if (!addOpen) return
    void loadAvailable()
  }, [addOpen, loadAvailable])

  const bindableRepositories = useMemo(
    () =>
      available.filter(
        (item): item is BindableRepository =>
          Boolean(item.full_name && item.installation_id) &&
          !repositories.some((repo) => repo.full_name === item.full_name),
      ),
    [available, repositories],
  )

  const enabledCount = repositories.filter((repo) => repo.enabled).length

  async function handleToggle(repository: BoundRepository) {
    const key = `toggle:${repository.full_name}`
    setBusyKey(key)
    setPageError(null)
    try {
      await setRepositoryEnabled(repository.full_name, !repository.enabled)
      setRepositories((current) =>
        current.map((repo) =>
          repo.full_name === repository.full_name
            ? { ...repo, enabled: !repo.enabled }
            : repo,
        ),
      )
      await refresh()
    } catch (error) {
      setPageError(friendlyError(error))
    } finally {
      setBusyKey(null)
    }
  }

  async function handleBind(repository: BindableRepository) {
    const key = `bind:${repository.full_name}`
    setBusyKey(key)
    setModalError(null)
    try {
      await bindRepository({
        full_name: repository.full_name,
        installation_id: repository.installation_id,
        private: repository.private,
        default_branch: repository.default_branch,
        project_id: selectedProjectId,
      })
      await Promise.all([loadRepositories(true), loadAvailable()])
      await refresh()
    } catch (error) {
      setModalError(friendlyError(error))
    } finally {
      setBusyKey(null)
    }
  }

  async function handleUnbind() {
    if (!unbindTarget) return
    setUnbindBusy(true)
    setPageError(null)
    try {
      await unbindRepository(unbindTarget.full_name)
      setRepositories((current) =>
        current.filter((repo) => repo.full_name !== unbindTarget.full_name),
      )
      setUnbindTarget(null)
      await refresh()
    } catch (error) {
      setPageError(friendlyError(error))
      setUnbindTarget(null)
    } finally {
      setUnbindBusy(false)
    }
  }

  const taskCountFor = (name: string) => {
    const repo = repositories.find((item) => item.full_name === name)
    return (
      repo?.task_count ??
      tasks.filter((task) => task.repository === name).length
    )
  }
  const activeCountFor = (name: string) => {
    const repo = repositories.find((item) => item.full_name === name)
    return (
      repo?.active_task_count ??
      tasks.filter(
        (task) =>
          task.repository === name && isTaskActiveStatus(task.status),
      ).length
    )
  }

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf="仓库"
        actions={
          <>
            <HeaderButton title="刷新" onClick={() => void loadRepositories(true)}>
              <Icon name="refresh" className="h-3.5 w-3.5" />
            </HeaderButton>
            <button
              type="button"
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-text px-3 text-[12px] font-medium text-white transition hover:bg-text/90"
              onClick={() => setAddOpen(true)}
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              添加仓库
            </button>
          </>
        }
      />
      <div className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 lg:px-8">
        <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-text">
          仓库
        </h1>
        <p className="mt-1 text-[12px] text-text-muted">
          连接 GitHub 仓库后，AI 才能读取代码并处理你提交的任务。
        </p>

        <div className="mt-4 grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          {[
            { label: '已连接', value: repositories.length, hint: 'GitHub 仓库' },
            { label: '已启用', value: enabledCount, hint: '自动处理开启' },
            {
              label: '私有仓库',
              value: repositories.filter((repo) => repo.private).length,
              hint: '仅授权成员可见',
            },
            { label: '关联任务', value: tasks.length, hint: '全部修复与审查' },
          ].map((item) => (
            <div
              key={item.label}
              className="rounded-xl border border-border bg-surface p-3.5"
            >
              <div className="text-[11px] font-medium text-text-muted">
                {item.label}
              </div>
              <div className="mt-2 text-[22px] font-semibold leading-none tracking-tight text-text">
                {item.value}
              </div>
              <div className="mt-1.5 truncate text-[10px] text-text-faint">
                {item.hint}
              </div>
            </div>
          ))}
        </div>

        {pageError ? (
          <Notice
            tone="danger"
            title="仓库操作没有完成"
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
            {pageError}
          </Notice>
        ) : null}

        <section className="mt-4 space-y-3">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-[12px] font-semibold text-text">已连接</h2>
            {!loading && repositories.length > 0 ? (
              <span className="text-xs text-text-muted">
                {enabledCount} / {repositories.length} 个正在自动处理
              </span>
            ) : null}
          </div>

          {loading ? (
            <div className="grid gap-3 lg:grid-cols-2">
              <Skeleton className="h-40 w-full rounded-2xl" />
              <Skeleton className="h-40 w-full rounded-2xl" />
            </div>
          ) : repositories.length === 0 ? (
            <div className="rounded-xl border border-border bg-surface px-6 py-12 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                <Icon name="repo" className="h-6 w-6" />
              </div>
              <h3 className="mt-4 text-base font-semibold text-text">还没有连接仓库</h3>
              <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-text-muted">
                添加一个 GitHub 仓库后，就可以在首页直接描述问题或需求，让 AI
                开始处理。
              </p>
              <button
                type="button"
                className={buttonClass('primary', 'md', 'mt-5')}
                onClick={() => setAddOpen(true)}
              >
                <Icon name="plus" className="h-4 w-4" />
                添加第一个仓库
              </button>
            </div>
          ) : (
            <div className="grid gap-3 lg:grid-cols-2">
              {repositories.map((repository) => {
                const toggleKey = `toggle:${repository.full_name}`
                const projectName =
                  repository.project_id != null
                    ? projectNameById.get(repository.project_id) ||
                      `工作区 #${repository.project_id}`
                    : '默认工作区'
                return (
                  <article key={repository.full_name} className="rounded-xl border border-border bg-surface p-4">
                    <div className="flex items-start gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                        <Icon name="repo" className="h-5 w-5" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="break-all text-sm font-semibold text-text">
                            {repository.full_name}
                          </h3>
                          <span className="rounded-full bg-surface-hover px-2 py-0.5 text-[11px] text-text-muted">
                            {repository.private ? '私有' : '公开'}
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-muted">
                          <span className="inline-flex items-center gap-1">
                            <Icon name="layers" className="h-3.5 w-3.5" />
                            {projectName}
                          </span>
                          {repository.default_branch ? (
                            <span className="inline-flex items-center gap-1">
                              <Icon name="branch" className="h-3.5 w-3.5" />
                              {repository.default_branch}
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <Toggle
                        checked={repository.enabled}
                        disabled={busyKey !== null}
                        onChange={() => void handleToggle(repository)}
                        label={`${repository.enabled ? '暂停' : '启用'} ${repository.full_name}`}
                      />
                    </div>
                    <div className="mt-3 flex items-center gap-3 border-t border-border pt-2 text-[10px] text-text-faint">
                      <span>{taskCountFor(repository.full_name)} 个任务</span>
                      <span>{activeCountFor(repository.full_name)} 进行中</span>
                      <span className="ml-auto">
                        {repository.private ? '私有' : '公开'}
                      </span>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
                      <span
                        className={`inline-flex items-center gap-1.5 text-xs ${
                          repository.enabled ? 'text-success' : 'text-text-muted'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            repository.enabled ? 'bg-success' : 'bg-text-muted/40'
                          }`}
                        />
                        {busyKey === toggleKey
                          ? '正在更新…'
                          : repository.enabled
                            ? '自动处理已开启'
                            : '已暂停，不会接收新任务'}
                      </span>
                      <button
                        type="button"
                        className={buttonClass('ghost', 'sm', 'text-danger hover:text-danger')}
                        disabled={busyKey !== null || unbindBusy}
                        onClick={() => setUnbindTarget(repository)}
                      >
                        解绑
                      </button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </section>

        <Notice tone="info" title="启用和暂停">
          暂停仓库只会阻止新的自动任务，不会删除已有记录。你可以随时重新启用。
        </Notice>
      </div>

      <Modal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="添加仓库"
        description="选择 GitHub 上已经授权给本应用的仓库。"
        size="md"
        footer={
          <div className="flex justify-end">
            <button
              type="button"
              className={buttonClass('secondary')}
              onClick={() => setAddOpen(false)}
            >
              完成
            </button>
          </div>
        }
      >
        <div className="space-y-5">
          <div>
            <label htmlFor="bind-project" className={labelClass}>
              放入哪个工作区
            </label>
            <select
              id="bind-project"
              className={inputClass}
              value={selectedProjectId ?? ''}
              onChange={(event) =>
                setSelectedProjectId(
                  event.target.value ? Number(event.target.value) : null,
                )
              }
            >
              <option value="">默认工作区</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
            <p className="mt-1.5 text-xs text-text-muted">
              不确定时保持默认即可，之后可以在高级工具中调整。
            </p>
          </div>

          {modalError ? (
            <Notice
              tone="danger"
              title="仓库列表没有加载成功"
              action={
                <button
                  type="button"
                  className={buttonClass('secondary', 'sm')}
                  onClick={() => void loadAvailable()}
                >
                  重试
                </button>
              }
            >
              {modalError}
            </Notice>
          ) : null}

          {availableLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-16 w-full rounded-xl" />
              <Skeleton className="h-16 w-full rounded-xl" />
            </div>
          ) : bindableRepositories.length === 0 && !modalError ? (
            <div className="rounded-2xl border border-dashed border-border px-5 py-8 text-center">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
                <Icon name="repo" className="h-5 w-5" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-text">
                没有可添加的仓库
              </h3>
              <p className="mx-auto mt-1 max-w-sm text-sm leading-6 text-text-muted">
                所有可用仓库都已连接，或者还没有在 GitHub 上授权仓库访问。
              </p>
              {me?.github.app_install_url ? (
                <a
                  href={me.github.app_install_url}
                  target="_blank"
                  rel="noreferrer"
                  className={buttonClass('primary', 'md', 'mt-4')}
                >
                  <Icon name="external" className="h-4 w-4" />
                  去 GitHub 授权仓库
                </a>
              ) : null}
            </div>
          ) : (
            <div className="space-y-2">
              {bindableRepositories.map((repository) => {
                const key = `bind:${repository.full_name}`
                return (
                  <div
                    key={`${repository.installation_id}:${repository.full_name}`}
                    className="flex flex-col gap-3 rounded-xl border border-border bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <div className="break-all text-sm font-medium text-text">
                        {repository.full_name}
                      </div>
                      <div className="mt-1 text-xs text-text-muted">
                        {repository.private ? '私有仓库' : '公开仓库'}
                        {repository.default_branch
                          ? ` · 默认分支 ${repository.default_branch}`
                          : ''}
                      </div>
                    </div>
                    <button
                      type="button"
                      className={buttonClass('secondary', 'sm')}
                      disabled={busyKey !== null}
                      onClick={() => void handleBind(repository)}
                    >
                      {busyKey === key ? <Spinner /> : <Icon name="plus" className="h-4 w-4" />}
                      {busyKey === key ? '连接中…' : '连接'}
                    </button>
                  </div>
                )
              })}
            </div>
          )}

          {me?.github.installations.length ? (
            <p className="text-xs leading-5 text-text-muted">
              当前 GitHub 账户已授权 {me.github.installations.length} 个授权入口。
              仓库列表为空时，请先在 GitHub 中勾选需要使用的仓库。
            </p>
          ) : (
            <Notice tone="warning" title="还没有授权 GitHub 仓库">
              请先授权 GitHub 访问仓库，再回到这里添加。
              {me?.github.app_install_url ? (
                <>
                  {' '}
                  <a
                    href={me.github.app_install_url}
                    target="_blank"
                    rel="noreferrer"
                    className="font-medium text-primary hover:underline"
                  >
                    打开 GitHub 授权
                  </a>
                </>
              ) : (
                <>
                  {' '}
                  也可以前往
                  <Link to="/onboarding" className="font-medium text-primary hover:underline">
                    重新引导
                  </Link>
                  完成设置。
                </>
              )}
            </Notice>
          )}
        </div>
      </Modal>

      <ConfirmDialog
        open={unbindTarget !== null}
        title="解绑仓库"
        confirmLabel="确认解绑"
        cancelLabel="保留仓库"
        busy={unbindBusy}
        onCancel={() => {
          if (!unbindBusy) setUnbindTarget(null)
        }}
        onConfirm={() => void handleUnbind()}
      >
        解绑 <span className="font-medium text-text">{unbindTarget?.full_name}</span>{' '}
        后，这个仓库将不再接收新任务。已有的任务记录不会被删除。
      </ConfirmDialog>
    </div>
  )
}
