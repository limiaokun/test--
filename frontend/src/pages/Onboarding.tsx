import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  Skeleton,
  Spinner,
} from '../components/common/ui'
import { ModelSettingsForm } from '../components/settings/ModelSettingsForm'
import { friendlyError } from '../lib/errors'
import {
  bindRepository,
  fetchAvailableRepos,
  fetchMe,
  loginUrl,
} from '../lib/platformApi'
import type { AvailableRepository, PlatformMe } from '../types/platform'

type Step = 'welcome' | 'connect' | 'repos' | 'ai'

const STEPS: Array<{ id: Step; label: string }> = [
  { id: 'welcome', label: '欢迎' },
  { id: 'connect', label: '连接 GitHub' },
  { id: 'repos', label: '选择仓库' },
  { id: 'ai', label: '配置 AI' },
]

const VALUE_POINTS = [
  {
    icon: 'repo' as const,
    title: 'AI 可以读取项目代码',
    description: '授权后，AI 能在正确仓库里分析问题和准备修改。',
  },
  {
    icon: 'sparkles' as const,
    title: '用日常语言提交任务',
    description: '不需要理解智能体、编排或工作流，系统会自动完成调度。',
  },
  {
    icon: 'shield' as const,
    title: '高风险操作会先询问你',
    description: '涉及较大范围改动时，会暂停并等待人工确认。',
  },
]

export function OnboardingPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [step, setStep] = useState<Step>('welcome')
  const [available, setAvailable] = useState<AvailableRepository[]>([])
  const [profileLoading, setProfileLoading] = useState(true)
  const [loadingAvailable, setLoadingAvailable] = useState(false)
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    const next = await fetchMe()
    setMe(next)
    return next
  }, [])

  useEffect(() => {
    let active = true
    setProfileLoading(true)
    setError(null)

    const forced = params.get('step')
    const forcedStep: Step | null =
      forced === 'welcome' || forced === 'connect' || forced === 'repos' || forced === 'ai'
        ? forced
        : forced === 'app'
          ? 'connect'
          : forced === 'model'
            ? 'ai'
            : null

    void refresh()
      .then((next) => {
        if (!active || !next.authenticated) return
        if (forcedStep) {
          setStep(forcedStep)
          return
        }
        if (next.onboarding.needs_app) setStep('connect')
        else if (next.onboarding.needs_repo) setStep('repos')
        else if (next.onboarding.complete) setStep('ai')
        else setStep('welcome')
      })
      .catch((err: unknown) => {
        if (active) setError(friendlyError(err))
      })
      .finally(() => {
        if (active) setProfileLoading(false)
      })

    return () => {
      active = false
    }
  }, [params, refresh])

  useEffect(() => {
    if (step !== 'repos' || !me?.authenticated) return
    let active = true
    setLoadingAvailable(true)
    setError(null)
    void fetchAvailableRepos()
      .then((repositories) => {
        if (active) setAvailable(repositories)
      })
      .catch((err: unknown) => {
        if (active) {
          setAvailable([])
          setError(friendlyError(err))
        }
      })
      .finally(() => {
        if (active) setLoadingAvailable(false)
      })
    return () => {
      active = false
    }
  }, [me?.authenticated, step])

  async function handleBind(repository: AvailableRepository) {
    if (!repository.full_name || !repository.installation_id) return
    const key = `${repository.full_name}:${repository.installation_id}`
    setBusyKey(key)
    setError(null)
    try {
      await bindRepository({
        full_name: repository.full_name,
        installation_id: repository.installation_id,
        private: repository.private,
        default_branch: repository.default_branch,
      })
      await refresh()
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setBusyKey(null)
    }
  }

  async function continueFromConnect() {
    setBusyKey('connect')
    setError(null)
    try {
      await refresh()
      setStep('repos')
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setBusyKey(null)
    }
  }

  if (profileLoading && !me) {
    return (
      <div className="flex min-h-screen items-center justify-center px-5">
        <div className="w-full max-w-md space-y-4 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary text-white shadow-lg shadow-primary/20">
            <Icon name="sparkles" className="h-6 w-6" />
          </div>
          <div>
            <div className="text-sm font-semibold text-text">正在准备你的工作台</div>
            <div className="mt-2 flex items-center justify-center gap-2 text-xs text-text-muted">
              <Spinner className="h-3.5 w-3.5" />
              检查账户和仓库连接…
            </div>
          </div>
          <div className="space-y-2 pt-2">
            <Skeleton className="mx-auto h-3 w-48" />
            <Skeleton className="mx-auto h-3 w-32" />
          </div>
        </div>
      </div>
    )
  }

  if (!profileLoading && me && !me.authenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4 py-8">
        <div className={`${cardClass} w-full max-w-md p-7 text-center`}>
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary text-white shadow-lg shadow-primary/20">
            <Icon name="sparkles" className="h-6 w-6" />
          </div>
          <h1 className="mt-5 text-xl font-semibold text-text">先登录再开始</h1>
          <p className="mt-2 text-sm leading-6 text-text-muted">
            使用 GitHub 账户登录后，即可连接仓库并配置 AI。
          </p>
          <a
            href={loginUrl('/onboarding')}
            className={buttonClass('primary', 'lg', 'mt-6 w-full')}
          >
            <Icon name="external" className="h-4 w-4" />
            使用 GitHub 登录
          </a>
          <Link
            to="/"
            className="mt-4 inline-flex items-center gap-1 text-sm text-text-muted hover:text-text"
          >
            <Icon name="arrow-left" className="h-4 w-4" />
            返回首页
          </Link>
        </div>
      </div>
    )
  }

  if (!profileLoading && !me) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4 py-8">
        <div className={`${cardClass} w-full max-w-md p-7 text-center`}>
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-danger/10 text-danger">
            <Icon name="alert" className="h-5 w-5" />
          </div>
          <h1 className="mt-4 text-lg font-semibold text-text">暂时无法打开设置</h1>
          <p className="mt-2 text-sm leading-6 text-text-muted">
            {error || '无法连接服务，请稍后再试。'}
          </p>
          <button
            type="button"
            className={buttonClass('primary', 'md', 'mt-5')}
            onClick={() => void refresh().catch((err: unknown) => setError(friendlyError(err)))}
          >
            <Icon name="refresh" className="h-4 w-4" />
            重试
          </button>
        </div>
      </div>
    )
  }

  const boundNames = new Set(me?.repositories.map((repository) => repository.full_name) || [])
  const repositoryRows = available.filter(
    (repository) => repository.full_name && repository.installation_id,
  )
  const unboundRows = repositoryRows.filter(
    (repository) => !boundNames.has(repository.full_name || ''),
  )

  return (
    <div className="min-h-screen px-4 py-8 text-text sm:px-6 sm:py-10">
      <div className="mx-auto max-w-4xl">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link to="/" className="inline-flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-white shadow-sm">
              <Icon name="sparkles" className="h-4 w-4" />
            </span>
            <span>
              <span className="block text-sm font-semibold text-text">issue-fix-bot</span>
              <span className="block text-[11px] text-text-muted">工作台设置</span>
            </span>
          </Link>
          <Link
            to="/"
            className="inline-flex items-center gap-1 text-sm text-text-muted hover:text-text"
          >
            稍后继续
            <Icon name="arrow-right" className="h-4 w-4" />
          </Link>
        </div>

        <div className="mt-8">
          <h1 className="text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            开始使用
          </h1>
          <p className="mt-2 text-sm leading-6 text-text-muted">
            连接仓库、配置 AI，然后就可以在首页提交第一个任务。
          </p>
        </div>

        <div className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {STEPS.map((item, index) => {
            const active = step === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setStep(item.id)}
                className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-sm transition ${
                  active
                    ? 'border-primary bg-primary/5 font-medium text-text ring-2 ring-primary/10'
                    : 'border-border bg-surface text-text-muted hover:bg-surface-hover'
                }`}
              >
                <span
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                    active ? 'bg-primary text-white' : 'bg-surface-hover text-text-muted'
                  }`}
                >
                  {index + 1}
                </span>
                <span className="truncate">{item.label}</span>
              </button>
            )
          })}
        </div>

        {error ? (
          <div className="mt-5">
            <Notice tone="danger" title="这一步没有完成">
              {error}
            </Notice>
          </div>
        ) : null}

        <div className={`${cardClass} mt-5 p-5 sm:p-7`}>
          {step === 'welcome' ? (
            <div>
              <h2 className="text-lg font-semibold text-text">
                你好{me?.user ? `，${me.user.login}` : ''}
              </h2>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-text-muted">
                这个设置只需要完成一次。之后你只需要在首页描述想做的事情，专业流程会自动运行。
              </p>
              <div className="mt-6 grid gap-3 md:grid-cols-3">
                {VALUE_POINTS.map((item) => (
                  <div key={item.title} className="rounded-xl border border-border p-4">
                    <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                      <Icon name={item.icon} className="h-4 w-4" />
                    </div>
                    <h3 className="mt-3 text-sm font-semibold text-text">{item.title}</h3>
                    <p className="mt-1 text-xs leading-5 text-text-muted">
                      {item.description}
                    </p>
                  </div>
                ))}
              </div>
              <button
                type="button"
                className={buttonClass('primary', 'lg', 'mt-6')}
                onClick={() => setStep('connect')}
              >
                开始设置
                <Icon name="arrow-right" className="h-4 w-4" />
              </button>
            </div>
          ) : null}

          {step === 'connect' ? (
            <div>
              <h2 className="text-lg font-semibold text-text">连接 GitHub</h2>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-text-muted">
                授权 GitHub 后，AI 才能读取你选择的仓库。平台不会自动访问没有授权的仓库。
              </p>

              {me?.github.connected ? (
                <div className="mt-5">
                  <Notice tone="success" title="GitHub 已连接">
                    现在可以继续选择要让 AI 处理的仓库。
                  </Notice>
                </div>
              ) : me?.github.app_install_url ? (
                <div className="mt-5 rounded-xl border border-border bg-bg/50 p-5">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-text text-white">
                    <Icon name="repo" className="h-5 w-5" />
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-text">
                    在 GitHub 中授权仓库
                  </h3>
                  <p className="mt-1 text-sm leading-6 text-text-muted">
                    选择你希望 AI 使用的仓库。完成后回到这里继续。
                  </p>
                  <a
                    href={me.github.app_install_url}
                    target="_blank"
                    rel="noreferrer"
                    className={buttonClass('primary', 'md', 'mt-4')}
                  >
                    <Icon name="external" className="h-4 w-4" />
                    打开 GitHub 授权
                  </a>
                </div>
              ) : (
                <div className="mt-5">
                  <Notice tone="warning" title="GitHub 授权入口暂不可用">
                    GitHub 应用还没有配置完整，请联系管理员完成基础配置后重试。
                  </Notice>
                </div>
              )}

              <div className="mt-6 flex flex-wrap gap-2">
                <button
                  type="button"
                  className={buttonClass('primary', 'md')}
                  disabled={busyKey === 'connect'}
                  onClick={() => void continueFromConnect()}
                >
                  {busyKey === 'connect' ? <Spinner /> : null}
                  {busyKey === 'connect' ? '正在检查…' : '已完成，下一步'}
                </button>
                <button
                  type="button"
                  className={buttonClass('secondary', 'md')}
                  onClick={() => setStep('welcome')}
                >
                  返回
                </button>
              </div>
            </div>
          ) : null}

          {step === 'repos' ? (
            <div>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-text">选择仓库</h2>
                  <p className="mt-2 text-sm leading-6 text-text-muted">
                    打开 AI 自动处理。之后也可以在「仓库」页随时暂停或添加。
                  </p>
                </div>
                {(me?.repositories.length || 0) > 0 ? (
                  <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
                    已连接 {me?.repositories.length} 个
                  </span>
                ) : null}
              </div>

              {loadingAvailable ? (
                <div className="mt-5 space-y-2">
                  <Skeleton className="h-16 w-full rounded-xl" />
                  <Skeleton className="h-16 w-full rounded-xl" />
                </div>
              ) : unboundRows.length === 0 ? (
                <div className="mt-5 rounded-xl border border-dashed border-border px-5 py-8 text-center">
                  <Icon name="repo" className="mx-auto h-6 w-6 text-text-muted" />
                  <h3 className="mt-3 text-sm font-semibold text-text">
                    {repositoryRows.length > 0 ? '所有可用仓库都已连接' : '暂未发现可用仓库'}
                  </h3>
                  <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-text-muted">
                    如果列表为空，请先在 GitHub 中授权仓库，或返回上一步重新检查连接。
                  </p>
                  {me?.github.app_install_url ? (
                    <a
                      href={me.github.app_install_url}
                      target="_blank"
                      rel="noreferrer"
                      className={buttonClass('secondary', 'md', 'mt-4')}
                    >
                      <Icon name="external" className="h-4 w-4" />
                      管理 GitHub 仓库授权
                    </a>
                  ) : null}
                </div>
              ) : (
                <div className="mt-5 space-y-2">
                  {unboundRows.map((repository) => {
                    const key = `${repository.full_name}:${repository.installation_id}`
                    return (
                      <div
                        key={key}
                        className="flex flex-col gap-3 rounded-xl border border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0">
                          <div className="break-all text-sm font-medium text-text">
                            {repository.full_name}
                          </div>
                          <div className="mt-1 text-xs text-text-muted">
                            {repository.private ? '私有仓库' : '公开仓库'}
                          </div>
                        </div>
                        <button
                          type="button"
                          className={buttonClass('secondary', 'sm')}
                          disabled={busyKey !== null}
                          onClick={() => void handleBind(repository)}
                        >
                          {busyKey === key ? <Spinner /> : <Icon name="plus" className="h-4 w-4" />}
                          {busyKey === key ? '连接中…' : '连接仓库'}
                        </button>
                      </div>
                    )
                  })}
                </div>
              )}

              {(me?.repositories.length || 0) === 0 ? (
                <div className="mt-4">
                  <Notice tone="warning" title="还没有连接仓库">
                    可以先去配置 AI，但创建任务前仍需要至少连接一个仓库。
                  </Notice>
                </div>
              ) : null}

              <div className="mt-6 flex flex-wrap gap-2">
                <button
                  type="button"
                  className={buttonClass('primary', 'md')}
                  onClick={() => setStep('ai')}
                >
                  下一步：配置 AI
                  <Icon name="arrow-right" className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  className={buttonClass('secondary', 'md')}
                  onClick={() => setStep('connect')}
                >
                  返回
                </button>
              </div>
            </div>
          ) : null}

          {step === 'ai' ? (
            <div>
              <h2 className="text-lg font-semibold text-text">配置 AI</h2>
              <p className="mt-2 mb-5 max-w-2xl text-sm leading-6 text-text-muted">
                选择执行方式。使用 API 模型时填写服务商密钥；使用本机工具时无需填写。保存后即可提交第一个任务，之后也可以随时在设置中修改。
              </p>
              <ModelSettingsForm
                submitLabel="保存并开始使用"
                onSaved={() => navigate('/', { replace: true })}
              />
              <button
                type="button"
                className="mt-4 inline-flex h-9 items-center gap-1 text-sm text-text-muted hover:text-text"
                onClick={() => navigate('/', { replace: true })}
              >
                稍后再配置
                <Icon name="arrow-right" className="h-4 w-4" />
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
